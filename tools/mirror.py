#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将可用的 TVBox 接口内容抓取到本地 mirror/ 做快照。

用法:
    python3 tools/mirror.py            # 镜像 manifest.json 中的全部条目
    python3 tools/mirror.py --dry-run  # 只预览不写入

作用:
    上游接口随时可能失效。把内容快照进仓库后，即使源站挂掉，
    本地 mirror/ 里的副本仍可被 TVBox 通过相对路径引用。
"""
import argparse
import concurrent.futures as cf
import json
import os
import ssl
import sys
import urllib.parse
import urllib.request
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIRROR = os.path.join(ROOT, 'mirror')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
TIMEOUT = 25

_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


def enc_url(u):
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


def slug(name):
    """线路名 -> 安全文件名"""
    s = ''.join(ch for ch in name if ch.isalnum() or ch in ('-', '_'))
    return s[:40] or 'unnamed'


def fetch(item):
    """item: {name, url, file}"""
    name, url, fn = item['name'], item['url'], item['file']
    try:
        req = urllib.request.Request(enc_url(url), headers={'User-Agent': UA, 'Accept': '*/*'})
        r = urllib.request.urlopen(req, timeout=TIMEOUT, context=_ctx)
        body = r.read(4_000_000)
    except Exception as e:
        return {'file': fn, 'name': name, 'url': url, 'ok': False, 'err': f'{type(e).__name__}: {str(e)[:60]}'}
    return {'file': fn, 'name': name, 'url': url, 'ok': True, 'size': len(body), 'body': body}


def main():
    ap = argparse.ArgumentParser(description='抓取 TVBox 接口内容到 mirror/')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    mpath = os.path.join(MIRROR, 'manifest.json')
    if not os.path.exists(mpath):
        print(f'缺少 {mpath}', file=sys.stderr)
        return 1
    man = json.load(open(mpath, encoding='utf-8'))

    results = []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for r in ex.map(fetch, man['mirror']):
            results.append(r)

    if not args.dry_run:
        os.makedirs(MIRROR, exist_ok=True)

    okc = 0
    for r in results:
        if not r['ok']:
            print(f"❌ {r['name']:<16} {r['err'][:50]}")
            continue
        okc += 1
        # file 为相对仓库根的路径（mirror/ 或 sources/）
        dest = os.path.join(ROOT, r['file'])
        if not args.dry_run:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, 'wb') as f:
                f.write(r['body'])
        print(f"✅ {r['name']:<16} {r['size']//1024:>5}KB  -> {r['file']}   {r['url'][:52]}")

    print(f'\n镜像 {okc}/{len(results)} 条' + ('（预览，未写入）' if args.dry_run else ''))
    return 0 if okc else 1


if __name__ == '__main__':
    sys.exit(main())
