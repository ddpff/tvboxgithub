#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从所有接口（本地 mirror/ 快照 + sources/ 各仓引用的在线源）中提取直播频道，
输出标准 TVBox 直播格式: {"lives": [{"name":"频道","type":0,"url":"播放地址","playerType":1}, ...]}
用法: python3 tools/build_lives.py
"""
import argparse
import concurrent.futures as cf
import json, os, re, ssl, sys, urllib.request
from collections import OrderedDict
from urllib.parse import urlparse, quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120'
TIMEOUT = 20; WORKERS = 12
CDN_PREFIX = 'https://gh-proxy.com/https://raw.githubusercontent.com/ddpff/tvboxgithub/master/'
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
CMT = re.compile(r'^\s*(//|#).*$', re.M)
DANG = re.compile(r',(\s*[\]\}])')

def sc(t): return DANG.sub(r'\1', CMT.sub('', t))
def enc(u):
    p = urlparse(u)
    h = (p.hostname or '').encode('idna').decode('ascii', 'replace')
    if p.port: h += f':{p.port}'
    return p._replace(netloc=h, path=quote(p.path, safe='/:%'), query=quote(p.query or '', safe='=?&/%:+')).geturl()
def fetch(u):
    if not u.startswith('http') or u.startswith(CDN_PREFIX): return None
    try:
        r = urllib.request.urlopen(urllib.request.Request(enc(u), headers={'User-Agent': UA}), timeout=TIMEOUT, context=ctx)
        return r.read(2_000_000).decode('utf-8', 'replace')
    except: return None

def extract(obj):
    """提取 lives，返回标准格式列表: [{name, url, type, playerType, group, logo, epg}]"""
    results = []
    for entry in obj.get('lives', []):
        if not isinstance(entry, dict): continue
        name = (entry.get('name') or '').strip()
        group = (entry.get('group') or '').strip()
        logo = (entry.get('logo') or '').strip()
        epg = (entry.get('epg') or '').strip()
        # 标准格式: url 字符串
        raw_url = entry.get('url')
        if isinstance(raw_url, str) and raw_url.strip().startswith('http') and '127.0.0.1' not in raw_url:
            results.append({'name': name, 'type': 0, 'url': raw_url.strip(),
                            'playerType': entry.get('playerType', 1),
                            'group': group, 'logo': logo, 'epg': epg})
        # channels 格式
        for ch in (entry.get('channels') or []):
            if not isinstance(ch, dict): continue
            ch_name = (ch.get('name') or name or '').strip()
            for u in (ch.get('urls') or []):
                if isinstance(u, str) and u.strip().startswith('http'):
                    results.append({'name': ch_name, 'type': 0, 'url': u.strip(), 'playerType': 1,
                                    'group': ch.get('group', group), 'logo': logo, 'epg': epg})
    return results

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--offline', action='store_true')
    args = ap.parse_args()
    raw = []
    # 本地 mirror 快照
    for fn in sorted(os.listdir(os.path.join(ROOT, 'mirror'))):
        if fn in ('manifest.json', 'TVLive.json') or not fn.endswith('.json'): continue
        try: obj = json.loads(sc(open(os.path.join(ROOT, 'mirror', fn), encoding='utf-8').read()))
        except: continue
        raw.extend(extract(obj))
    print(f'本地快照: {len(raw)} 条')
    # 在线源
    if not args.offline:
        for rf in ['主仓.txt','备份仓.json','DL主仓.json','其他主仓.json','镜像仓.txt']:
            p = os.path.join(ROOT, 'sources', rf)
            if not os.path.exists(p): continue
            try: j = json.loads(sc(open(p, encoding='utf-8').read()))
            except: continue
            for it in j.get('urls', []):
                u = it.get('url', '')
                if not u.startswith('http') or u.startswith(CDN_PREFIX): continue
                txt = fetch(u)
                if not txt: continue
                try: obj = json.loads(sc(txt))
                except: continue
                added = extract(obj)
                if added: raw.extend(added)
        print(f'在线追加后: {len(raw)} 条')
    # 去重（同频道同地址只留一条）
    seen = set()
    final = []
    for e in raw:
        k = (e['name'], e['url'])
        if k not in seen: seen.add(k); final.append(e)
    print(f'去重后: {len(final)} 条')
    # 写 sources/电视.json（纯 lives，供直播地址栏）
    open(os.path.join(ROOT, 'sources', '电视.json'), 'w', encoding='utf-8', newline='\n').write(
        '// TVBox 标准直播格式：每条 live 带单 url。由 build_lives.py 生成。\n'
        + json.dumps({'lives': final}, ensure_ascii=False, indent=2) + '\n')
    # 写 mirror/TVLive.json（带 sites+spider，供 DL主仓引用）
    open(os.path.join(ROOT, 'mirror', 'TVLive.json'), 'w', encoding='utf-8', newline='\n').write(
        json.dumps({'sites': [], 'lives': final, 'spider': ''}, ensure_ascii=False, indent=2) + '\n')
    print('写入完成')
    # 看看多路的
    from collections import Counter
    c = Counter(e['name'] for e in final)
    for n, cnt in c.most_common(8):
        if cnt > 1: print(f'  {n}: {cnt} 路')

if __name__ == '__main__':
    main()
