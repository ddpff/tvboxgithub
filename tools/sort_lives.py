#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
重排 + 去重直播源：
  1) 按 url 去重（同一地址只保留首次出现的条目）
  2) 连测 3 轮判定存活（≥1 次 OK 即算有效）
  3) 排序：综合直播最前 → 有效源按原名序 → 失效源全部沉到最后

同时重写 sources/电视.json 与 mirror/TVLive.json。
用法: python3 tools/sort_lives.py
"""
import json
import os
import re
import sys
import time
import concurrent.futures as cf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_sources import classify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_URL = 'https://7337.kstore.vip/xw/lib/综合直播.txt'
SPIDER = ('https://cdn09022024.gitlink.org.cn/api/v1/repos/ddppff/'
          'tvbox/raw/master/mirror/spiders/ttkx_spider.jar')

CMT = re.compile(r'^\s*(//|#).*$', re.M)
DANG = re.compile(r',(\s*[\]\}])')


def sc(t):
    return DANG.sub(r'\1', CMT.sub('', t))


def robust(url, rounds=3):
    """连测 N 轮，返回 (ok次数, 最后一次结果)"""
    oks, last = 0, None
    for _ in range(rounds):
        r = classify(url)
        last = r
        if r['status'] in ('OK', 'SKIP'):
            oks += 1
        time.sleep(0.4)
    return oks, last


def main():
    p = os.path.join(ROOT, 'sources', '电视.json')
    lives = json.loads(sc(open(p, encoding='utf-8').read()))['lives']

    # 1) 按 url 去重
    seen, uniq = {}, []
    for e in lives:
        u = e.get('url', '')
        if u in seen:
            continue
        seen[u] = e['name']
        uniq.append(e)
    print(f'去重: {len(lives)} → {len(uniq)} 条')

    # 2) 存活判定
    print(f'连测 3 轮判定存活（{len(uniq)} 条，并发 10）…')
    verdict = {}
    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(robust, e['url']): e['name'] for e in uniq}
        for f in cf.as_completed(futs):
            nm = futs[f]
            oks, last = f.result()
            verdict[nm] = (oks >= 1, oks, last)

    alive = [e for e in uniq if verdict[e['name']][0]]
    dead = [e for e in uniq if not verdict[e['name']][0]]
    print(f'有效 {len(alive)} 条，失效 {len(dead)} 条')

    # 3) 排序：远程综合直播最前 → 综合直播-本地 → 有效（原名序）→ 失效
    def is_main(e):
        return e['name'] == '综合直播' and e['url'] == MAIN_URL

    def is_local(e):
        return 'mirror/lives/' in e.get('url', '')

    top = [e for e in alive if is_main(e)]
    backup = [e for e in alive if is_local(e)]
    rest = sorted([e for e in alive if not is_main(e) and not is_local(e)],
                  key=lambda x: x['name'])
    tail = sorted(dead, key=lambda x: x['name'])
    final = top + backup + rest + tail

    # 4) 命名去重：同名不同源加 -2/-3 序号，源一条不删
    used = set()
    for e in final:
        base = e['name']
        if base not in used:
            used.add(base)
            continue
        i = 2
        while f'{base}-{i}' in used:
            i += 1
        e['name'] = f'{base}-{i}'
        used.add(e['name'])
    dup = len(final) - len(used)
    print(f'命名去重完成：{len(final)} 条，全部唯一')

    out = os.path.join(ROOT, 'sources', '电视.json')
    open(out, 'w', encoding='utf-8', newline='\n').write(
        '// TVBox 标准直播格式。排序：综合直播优先，失效源沉底。\n'
        '// 重新生成: python3 tools/build_lives.py && python3 tools/sort_lives.py\n'
        + json.dumps({'lives': final}, ensure_ascii=False, indent=2) + '\n')
    print(f'已写入 {out}')

    api = os.path.join(ROOT, 'mirror', 'TVLive.json')
    open(api, 'w', encoding='utf-8', newline='\n').write(
        json.dumps({'sites': [], 'lives': final, 'spider': SPIDER},
                   ensure_ascii=False, indent=2) + '\n')
    print(f'已写入 {api}')

    print(f'\n顺序（前 6 / 后 8）:')
    for e in final[:6]:
        print(f'   {e["name"]}')
    print(f'   …（共 {len(final)} 条）…')
    for e in final[-8:]:
        ok, oks, last = verdict[e['name']]
        detail = last['detail'][:24] if last else ''
        print(f'   {e["name"]:<24} {"有效" if ok else "失效"} {detail}')


if __name__ == '__main__':
    main()
