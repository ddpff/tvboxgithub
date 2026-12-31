#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TVBox 源可用性检测工具

用法:
    python3 tools/check_sources.py                 # 检测清单中所有线路
    python3 tools/check_sources.py --repos         # 只检测 D.json 中的仓库地址
    python3 tools/check_sources.py --file a.txt    # 只检测指定清单文件
    python3 tools/check_sources.py --url <url>     # 检测单个地址
    python3 tools/check_sources.py --json          # 输出 JSON 结果

判定口径:
    OK      HTTP 200 且能解析出 TVBox 字段(sites/spider/lives/urls/parses)
    WARN    HTTP 200 但内容非 TVBox 配置(多为 HTML 页面)
    FAIL    超时 / 非200 / SSL 失败 / 内容损坏
    SKIP    指向本仓库自身的地址(推送后才生效)、clan:// 等本地协议
            —— 这类不做网络检测，避免误判为失效
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
TIMEOUT = 18
WORKERS = 14

# TVBox 配置特征字段
TVBOX_KEYS = ('sites', 'spider', 'lives', 'parses', 'urls', 'storeHouse', 'wallpaper')

# 本仓库 CDN 前缀。指向本仓库自身的地址不做存在性检测
# （本地改了要推送后远端才有，检测它只会误报失效）。
CDN_PREFIX = 'https://gh-proxy.com/https://raw.githubusercontent.com/ddpff/tvboxgithub/master/'


def is_own_repo_url(url):
    """是否指向本仓库自身"""
    return url.startswith(CDN_PREFIX)

_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


def enc_url(u):
    """规范化 URL: punycode 主机 + 百分号编码路径/查询"""
    p = urlsplit(u)
    try:
        host = (p.hostname or '').encode('idna').decode('ascii')
    except Exception:
        host = p.hostname or ''
    netloc = host + (':' + str(p.port) if p.port else '')
    return urllib.parse.urlunsplit((
        p.scheme, netloc,
        urllib.parse.quote(p.path, safe='/:%'),
        urllib.parse.quote(p.query, safe='=?&/%:+'), ''))


def strip_comments(t):
    """剥离 // 与 # 行注释，并清理因注释掉元素而残留的悬空逗号。

    TVBox 配置常见写法：数组中间用 // 或 ## 注释掉某个元素，
    此时前一个元素末尾的逗号会变成悬空逗号，需一并清理。
    """
    c = re.sub(r'^\s*//.*$', '', t, flags=re.M)
    c = re.sub(r'^\s*#.*$', '', c, flags=re.M)
    return re.sub(r',(\s*[\]\}])', r'\1', c)


def classify(url, timeout=TIMEOUT):
    """返回 dict: {status, http, size, kind, detail}

    status: OK / WARN / FAIL / SKIP
    """
    out = {'url': url, 'status': 'FAIL', 'http': 0, 'size': 0, 'kind': '', 'detail': ''}
    if not url.startswith(('http://', 'https://')):
        out.update(kind='non-http', detail='非 http(s) 协议（本地/私有协议）', status='SKIP')
        return out
    if is_own_repo_url(url):
        out.update(kind='self', detail='指向本仓库，推送后生效', status='SKIP')
        return out
    try:
        req = urllib.request.Request(enc_url(url), headers={'User-Agent': UA, 'Accept': '*/*'})
        r = urllib.request.urlopen(req, timeout=timeout, context=_ctx)
        body = r.read(600000)
    except urllib.error.HTTPError as e:
        out.update(http=e.code, kind='http_err', detail=f'HTTP {e.code}')
        return out
    except Exception as e:
        name = type(e).__name__
        if 'timed out' in str(e).lower() or name == 'TimeoutError':
            out.update(kind='timeout', detail='连接超时')
        elif 'SSL' in str(e) or 'ssl' in str(e).lower():
            out.update(kind='ssl_err', detail='SSL 握手失败')
        else:
            out.update(kind='net_err', detail=f'{name}: {str(e)[:50]}')
        return out

    out['http'] = r.status
    out['size'] = len(body)
    txt = body.decode('utf-8', 'replace')

    # 域名停放页 / 反代跳转页
    head = txt.strip()[:200].lower()
    if 'window.location' in head or '<title>welcome' in head:
        out.update(kind='parked', detail='域名停放/跳转页', status='FAIL')
        return out
    if head.startswith('<!doctype html') or head.startswith('<html'):
        out.update(kind='html', detail='返回 HTML 页面', status='WARN')
        return out

    # 直播列表（m3u / txt 频道表）：JSON 解析必然失败，先行识别
    if '#EXTM3U' in txt[:300] or re.search(r'^[\u4e00-\u9fff\w].*,(rtmp|rtsp|http|https|udp)://',
                                            txt[:2000], re.M):
        nch = txt.count('#EXTINF') or len(re.findall(r',\s*(?:https?|rtmp|udp)://', txt))
        if nch:
            out.update(kind='live', detail=f'直播列表 channels={nch}', status='OK')
            return out

    try:
        j = json.loads(txt)
    except Exception:
        try:
            j = json.loads(strip_comments(txt))
        except Exception as e:
            out.update(kind='broken', detail=f'JSON 解析失败: {str(e)[:40]}', status='FAIL')
            return out

    if not isinstance(j, dict):
        out.update(kind='json_list', detail='顶层为数组', status='WARN')
        return out

    for k in ('storeHouse', 'urls'):
        if k in j and isinstance(j[k], list):
            out.update(kind='multi', detail=f'{k}={len(j[k])}', status='OK')
            return out
    hits = [k for k in ('sites', 'spider', 'lives', 'parses') if k in j]
    if hits:
        n = len(j.get('sites', [])) if isinstance(j.get('sites'), list) else 0
        out.update(kind='tvbox', detail=f'sites={n}' if n else ','.join(hits), status='OK')
        return out
    out.update(kind='json_other', detail='keys:' + ','.join(list(j)[:4]), status='WARN')
    return out


def load_manifest(path):
    """读取清单文件, 返回 [(name, url)]"""
    with open(path, encoding='utf-8', errors='replace') as f:
        txt = f.read()
    j = json.loads(strip_comments(txt))
    items = []
    if isinstance(j, dict):
        if 'urls' in j:
            for it in j['urls']:
                items.append((it.get('name', '?'), it.get('url', '')))
        elif 'storeHouse' in j:
            for it in j['storeHouse']:
                items.append((it.get('sourceName', '?'), it.get('sourceUrl', '')))
        elif 'lives' in j:
            # 直播合集：每个频道的每条播放源展开为 (频道名, 地址)
            for it in j['lives']:
                nm = it.get('name', '?')
                us = it.get('urls') or ([it['url']] if it.get('url') else [])
                for u in us:
                    items.append((nm, u))
    return items


def main():
    ap = argparse.ArgumentParser(description='TVBox 源可用性检测')
    ap.add_argument('--repos', action='store_true', help='只检测 D.json 仓库地址')
    ap.add_argument('--file', help='只检测指定清单文件')
    ap.add_argument('--url', help='检测单个地址')
    ap.add_argument('--json', action='store_true', help='JSON 输出')
    args = ap.parse_args()

    tasks = []  # (来源, 名称, url)
    if args.url:
        tasks = [('cli', args.url, args.url)]
    elif args.file:
        tasks = [(os.path.basename(args.file), n, u) for n, u in load_manifest(args.file)]
    elif args.repos:
        tasks = [('D.json', s['sourceName'], s['sourceUrl'])
                 for s in json.load(open(os.path.join(ROOT, 'D.json'), encoding='utf-8'))['storeHouse']]
    else:
        # 全部清单文件
        sdir = os.path.join(ROOT, 'sources')
        for fn in sorted(os.listdir(sdir)):
            p = os.path.join(sdir, fn)
            if os.path.isfile(p):
                try:
                    tasks += [(fn, n, u) for n, u in load_manifest(p)]
                except Exception as e:
                    print(f'# 跳过 {fn}: {e}', file=sys.stderr)

    results = []
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        fm = {ex.submit(classify, t[2]): t for t in tasks}
        for f in cf.as_completed(fm):
            src, name, url = fm[f]
            r = f.result()
            r.update(src=src, name=name)
            results.append(r)

    results.sort(key=lambda x: (x['src'], x['name']))

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return

    ok = [r for r in results if r['status'] == 'OK']
    warn = [r for r in results if r['status'] == 'WARN']
    fail = [r for r in results if r['status'] == 'FAIL']
    skip = [r for r in results if r['status'] == 'SKIP']
    print(f'检测 {len(results)} 条:  有效 {len(ok)}  可疑 {len(warn)}  失效 {len(fail)}  跳过 {len(skip)}')
    if skip:
        print(f'（跳过 {len(skip)} 条：指向本仓库自身或非 http 协议，推送后生效）')
    print()
    mark = {'OK': '✅', 'WARN': '⚠️', 'FAIL': '❌', 'SKIP': '⏭'}
    for r in results:
        print(f"{mark[r['status']]} [{r['status']:<4}] {r['src']:<12} {r['name'][:26]:<28} "
              f"{r['kind']:<9} {r['detail'][:26]:<28} {r['url'][:60]}")


if __name__ == '__main__':
    main()
