#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
镜像直播列表（频道表）到本地 mirror/lives/，并在 电视.json / TVLive.json 中
【新增】一条本地备份条目——**原远程条目原样保留**，这样上游更新仍能生效，
上游挂掉时则用本地副本兜底。

命名规则：本地副本名 = 原名 + "-本地"（确保不与任何现有名字重复）。

用法:
    python3 tools/mirror_lives.py                 # 镜像配置清单里的直播列表
    python3 tools/mirror_lives.py --url <地址>     # 只镜像一个地址

重复运行是幂等的。
"""
import argparse
import json
import os
import re
import ssl
import urllib.request
from urllib.parse import quote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVES_DIR = os.path.join(ROOT, 'mirror', 'lives')
CDN = ('https://cdn09022024.gitlink.org.cn/api/v1/repos/ddppff/'
       'tvbox/raw/master/')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      'Chrome/120.0.0.0 Safari/537.36')
TIMEOUT = 30
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

CMT = re.compile(r'^\s*(//|#).*$', re.M)
DANG = re.compile(r',(\s*[\]\}])')


def sc(t):
    return DANG.sub(r'\1', CMT.sub('', t))


def enc(u):
    p = urlsplit(u)
    try:
        host = (p.hostname or '').encode('idna').decode('ascii')
    except Exception:
        host = p.hostname or ''
    netloc = host + (':' + str(p.port) if p.port else '')
    return p._replace(netloc=netloc, path=quote(p.path, safe='/:%'),
                      query=quote(p.query or '', safe='=?&/%:+')).geturl()


def slug(u):
    """url -> 安全的本地文件名"""
    p = urlsplit(u)
    base = (p.hostname or 'live').replace('.', '_')
    tail = p.path.strip('/').replace('/', '_') or 'index'
    s = re.sub(r'[^0-9A-Za-z_\u4e00-\u9fff-]', '', f'{base}_{tail}')[:60]
    return s or 'live'


# 需要本地镜像的直播列表：显示名 -> 地址
# 综合直播（ds65.tv1288.xyz）是用户指定的首选源，必须本地备份
TARGETS = {
    '综合直播': 'https://ds65.tv1288.xyz',
}


def mirror_one(name, url):
    """下载并保存，返回本地相对路径"""
    os.makedirs(LIVES_DIR, exist_ok=True)
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            enc(url), headers={'User-Agent': UA}), timeout=TIMEOUT, context=ctx)
        body = r.read(20_000_000)
    except Exception as e:
        return None, f'{type(e).__name__}: {str(e)[:50]}'
    fn = f'{slug(url)}.txt'
    with open(os.path.join(LIVES_DIR, fn), 'wb') as f:
        f.write(body)
    return fn, f'{len(body):,} bytes'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', help='只镜像单个地址')
    args = ap.parse_args()

    if args.url:
        fn, info = mirror_one('custom', args.url)
        print(f'{"✅" if fn else "❌"} {args.url[:60]} -> {fn or info}')
        return

    print(f'镜像 {len(TARGETS)} 个直播列表到 mirror/lives/ …\n')
    local = {}   # 原 url -> 本地文件名
    for name, url in TARGETS.items():
        fn, info = mirror_one(name, url)
        if fn:
            local[url] = fn
            print(f'  ✅ {name:<10} {info:<16} -> mirror/lives/{fn}')
        else:
            print(f'  ❌ {name:<10} 失败: {info}')

    # 在 电视.json / TVLive.json 中新增本地备份条目（原远程条目保留）
    for jf in ['sources/电视.json', 'mirror/TVLive.json']:
        p = os.path.join(ROOT, jf)
        if not os.path.exists(p):
            continue
        t = open(p, encoding='utf-8').read()
        j = json.loads(sc(t))
        lives = j.get('lives', [])
        existing_names = {e.get('name', '') for e in lives}
        added = 0
        for name, url in TARGETS.items():
            if url not in local:
                continue
            local_url = CDN + 'mirror/lives/' + local[url]
            # 已经加过本地副本？跳过
            if any(e.get('url') == local_url for e in lives):
                continue
            # 找到一个引用原远程地址的模板条目
            tmpl = next((e for e in lives if e.get('url') == url), None)
            if tmpl is None:
                print(f'  ⚠️  {jf}: 未找到引用 {url} 的原条目，跳过')
                continue
            # 生成不重复的本地副本名
            base = f'{name}-本地'
            new_name = base
            i = 2
            while new_name in existing_names:
                new_name = f'{base}{i}'
                i += 1
            existing_names.add(new_name)
            entry = dict(tmpl)
            entry['name'] = new_name
            entry['url'] = local_url
            # 插到原条目之后
            idx = lives.index(tmpl)
            lives.insert(idx + 1, entry)
            added += 1
            print(f'  {jf}: 新增「{new_name}」→ mirror/lives/{local[url]}'
                  f'（原「{tmpl.get("name")}」保留远程地址）')
        if added:
            head = t[:t.index('{')] if '{' in t else ''
            open(p, 'w', encoding='utf-8', newline='\n').write(
                head + json.dumps(j, ensure_ascii=False, indent=2) + '\n')

    # 写出清单
    man = [{'name': n, 'url': u, 'file': f'mirror/lives/{local[u]}'}
           for n, u in TARGETS.items() if u in local]
    open(os.path.join(LIVES_DIR, 'manifest.json'), 'w',
         encoding='utf-8', newline='\n').write(json.dumps(
        {'说明': '本地镜像的直播频道表（txt/m3u）',
         '生成方式': 'python3 tools/mirror_lives.py',
         'lives': man}, ensure_ascii=False, indent=2) + '\n')
    print(f'\n清单已写入 mirror/lives/manifest.json（{len(man)} 条）')


if __name__ == '__main__':
    main()
