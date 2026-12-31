#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
审计：sources/* 各仓 urls 里每条 url 的真实层级。
仓库层(urls)的 urls 数组里，每一项都应指向接口层(sites/spider/lives)。
若某项实际是仓库层(urls)或索引层(storeHouse)，即为"套错层"，TVBox 加载会失败。

用法: python3 tools/audit_layer_depth.py [--json out.json]
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import ssl
import sys
import urllib.request
from urllib.parse import quote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'
TIMEOUT = 25
WORKERS = 12
CDN_PREFIX = 'https://gh-proxy.com/https://raw.githubusercontent.com/ddpff/tvboxgithub/master/'

_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE

CMT = re.compile(r'^\s*(//|#).*$', re.M)
DANG = re.compile(r',(\s*[\]\}])')


def sc(t):
    return DANG.sub(r'\1', CMT.sub('', t))


def enc_url(u):
    p = urlsplit(u)
    try:
        host = (p.hostname or '').encode('idna').decode('ascii')
    except Exception:
        host = p.hostname or ''
    netloc = host + (':' + str(p.port) if p.port else '')
    return p._replace(netloc=netloc, path=quote(p.path, safe='/:%'),
                      query=quote(p.query, safe='=?&/%:+')).geturl()


def layer_of(obj):
    if not isinstance(obj, dict):
        return 'unknown'
    if 'storeHouse' in obj:
        return 'index'
    if 'urls' in obj:
        return 'repo'
    if 'sites' in obj or 'spider' in obj or 'lives' in obj:
        return 'api'
    return 'unknown'


def probe(u):
    """抓取 url 并判定层级，返回 (layer, detail)"""
    if not u.startswith('http'):
        return 'skip', '非 http'
    if u.startswith(CDN_PREFIX):
        return 'skip', '本仓库'
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            enc_url(u), headers={'User-Agent': UA, 'Accept': '*/*'}),
            timeout=TIMEOUT, context=_ctx)
        t = r.read(2_000_000).decode('utf-8', 'replace')
    except Exception as e:
        return 'fail', f'{type(e).__name__}: {str(e)[:40]}'
    try:
        j = json.loads(sc(t))
    except Exception:
        # 非 json：可能是 m3u/txt 直播列表（接口内容），也可能是坏页
        if '#EXTM3U' in t[:300] or re.search(r',\s*(?:https?|rtmp|udp)://', t[:2000]):
            return 'api', '直播列表(m3u/txt)'
        return 'fail', '非 JSON 且非直播列表'
    return layer_of(j), f'keys={",".join(list(j)[:4])}'


REPOS = ['主仓.txt', 'DL主仓.json', '其他主仓.json', '备份仓.json']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', help='写出 JSON 结果')
    args = ap.parse_args()

    tasks = []
    for rf in REPOS:
        p = os.path.join(ROOT, 'sources', rf)
        if not os.path.exists(p):
            continue
        try:
            j = json.loads(sc(open(p, encoding='utf-8').read()))
        except Exception:
            continue
        for it in j.get('urls', []):
            tasks.append((rf, it.get('name', '?'), it.get('url', '')))

    print(f'扫描 {len(tasks)} 条（来自 {len(REPOS)} 个仓）…\n')
    res = []
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(probe, t[2]): t for t in tasks}
        for f in cf.as_completed(futs):
            rf, nm, u = futs[f]
            lay, det = f.result()
            res.append({'repo': rf, 'name': nm, 'url': u, 'layer': lay, 'detail': det})

    res.sort(key=lambda x: (x['repo'], x['name']))
    bad = [r for r in res if r['layer'] in ('repo', 'index')]
    fail = [r for r in res if r['layer'] == 'fail']
    skip = [r for r in res if r['layer'] == 'skip']
    ok = [r for r in res if r['layer'] == 'api']

    print(f'总计 {len(res)} 条:  接口层(正确) {len(ok)}  '
          f'套错层(需修) {len(bad)}  抓取失败 {len(fail)}  跳过 {len(skip)}')

    if bad:
        print(f'\n=== ❌ 套错层（仓库层/索引层被放进 urls 数组）共 {len(bad)} 条 ===')
        for r in bad:
            print(f"  [{r['repo']}] {r['name']:<22} {r['layer']:<6} {r['url'][:66]}")

    if fail:
        print(f'\n=== ⚠️ 抓取失败 {len(fail)} 条 ===')
        for r in fail:
            print(f"  [{r['repo']}] {r['name']:<22} {r['detail'][:30]}  {r['url'][:56]}")

    if args.json:
        json.dump(res, open(args.json, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        print(f'\n明细已写入 {args.json}')


if __name__ == '__main__':
    main()
