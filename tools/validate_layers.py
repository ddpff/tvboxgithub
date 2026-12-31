#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TVBox 三层结构校验

TVBox 订阅是严格的三层结构，层与层之间不能混用:

    仓库索引层  {"storeHouse":[{sourceName, sourceUrl}]}   D.json
        └─ sourceUrl 必须指向 仓库层
    仓库层      {"urls":[{name, url}]}                     sources/*
        └─ url 必须指向 接口层
    接口层      {"sites":[...], "spider":...}              mirror/* 或远端

本脚本校验仓库内所有本地引用是否符合上述规则。

用法:
    python3 tools/validate_layers.py
    python3 tools/validate_layers.py --json
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CDN_PREFIX = 'https://gh-proxy.com/https://raw.githubusercontent.com/ddpff/tvboxgithub/master/'


def strip_comments(t):
    """剥离 // 与 # 行注释，并清理注释掉元素后残留的悬空逗号"""
    c = re.sub(r'^\s*//.*$', '', t, flags=re.M)
    c = re.sub(r'^\s*#.*$', '', c, flags=re.M)
    return re.sub(r',(\s*[\]\}])', r'\1', c)


def load(p):
    with open(p, encoding='utf-8', errors='replace') as f:
        return json.loads(strip_comments(f.read()))


def layer_of(obj):
    """判定 dict 属于哪一层"""
    if not isinstance(obj, dict):
        return 'unknown'
    if 'storeHouse' in obj:
        return 'index'
    if 'urls' in obj:
        return 'repo'
    if 'sites' in obj or 'spider' in obj:
        return 'api'
    if 'lives' in obj:
        return 'lives'
    return 'unknown'


LAYER_CN = {'index': '仓库索引层', 'repo': '仓库层', 'api': '接口层',
            'lives': '直播合集层', 'unknown': '未知'}


def local_path(url):
    """CDN 绝对地址 -> 仓库内相对路径；本地相对路径原样返回；其他返回 None"""
    if url.startswith(CDN_PREFIX):
        return url[len(CDN_PREFIX):]
    if url.startswith('clan://'):
        return None
    if url.startswith(('http://', 'https://')):
        return None
    return url


def main():
    ap = argparse.ArgumentParser(description='校验 TVBox 三层结构')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    problems = []
    checked = 0

    # 1) D.json 必须是仓库索引层，且每条 sourceUrl 指向仓库层
    dpath = os.path.join(ROOT, 'D.json')
    d = load(dpath)
    if layer_of(d) != 'index':
        problems.append({'sev': 'ERROR', 'msg': f'D.json 不是仓库索引层 (storeHouse)',
                         'where': 'D.json'})
    print('=== 第 1 层：D.json (仓库索引) ===')
    names = {}
    for s in d.get('storeHouse', []):
        u = s.get('sourceUrl', '')
        nm = s.get('sourceName', '?')
        rel = local_path(u)
        if rel is None:
            print(f'  ⏭  {nm:<20} 外部/本地协议，跳过')
            continue
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            problems.append({'sev': 'ERROR', 'msg': f'{nm}: 文件不存在', 'where': rel})
            print(f'  ❌ {nm:<20} 文件不存在: {rel}')
            continue
        checked += 1
        lay = layer_of(load(p))
        if lay != 'repo':
            problems.append({'sev': 'ERROR',
                             'msg': f'{nm}: D.json 应指向仓库层(urls)，实际是 {LAYER_CN[lay]}',
                             'where': rel})
            print(f'  ❌ {nm:<20} {LAYER_CN[lay]:<12} ← 应为仓库层  {rel}')
        else:
            print(f'  ✅ {nm:<20} {LAYER_CN[lay]:<12} {rel}')
        if nm in names:
            problems.append({'sev': 'WARN', 'msg': f'D.json 中 sourceName 重名: {nm}',
                             'where': 'D.json'})
        names[nm] = rel

    # 2) sources/* 仓库层，每条 url 指向接口层（或外部）
    print('\n=== 第 2 层：sources/* (仓库) ===')
    sdir = os.path.join(ROOT, 'sources')
    for fn in sorted(os.listdir(sdir)):
        p = os.path.join(sdir, fn)
        if not os.path.isfile(p):
            continue
        rel = 'sources/' + fn
        try:
            j = load(p)
        except Exception as e:
            problems.append({'sev': 'ERROR', 'msg': f'解析失败: {e}', 'where': rel})
            print(f'  ❌ {rel:<28} 解析失败')
            continue
        lay = layer_of(j)
        if lay != 'repo':
            # duo.txt 是仓库索引层，属已知例外
            if lay == 'index' and fn == 'duo.txt':
                print(f'  ⏭  {rel:<28} 仓库索引层（备用索引，豁免）')
                continue
            # 电视.json 是直播频道合集（lives 顶层），非仓库层，属已知例外
            if lay == 'lives':
                print(f'  ⏭  {rel:<28} 直播合集层（build_lives.py 生成，豁免）')
                continue
            problems.append({'sev': 'ERROR',
                             'msg': f'sources/ 下应为仓库层(urls)，实际是 {LAYER_CN[lay]}',
                             'where': rel})
            print(f'  ❌ {rel:<28} {LAYER_CN[lay]} ← 应放 mirror/ 或改格式')
            continue
        subnames = {}
        bad = 0
        for it in j['urls']:
            u = it.get('url', '')
            nm = it.get('name', '?')
            if nm in subnames:
                problems.append({'sev': 'WARN', 'msg': f'线路重名: {nm}', 'where': rel})
            subnames[nm] = u
            r2 = local_path(u)
            if r2 is None:
                continue
            p2 = os.path.join(ROOT, r2)
            if not os.path.exists(p2):
                problems.append({'sev': 'ERROR', 'msg': f'{nm}: 文件不存在', 'where': r2})
                bad += 1
                continue
            checked += 1
            lay2 = layer_of(load(p2))
            if lay2 != 'api':
                problems.append({'sev': 'ERROR',
                                 'msg': f'{nm}: 仓库层应指向接口层(sites)，实际是 {LAYER_CN[lay2]}',
                                 'where': r2})
                print(f'  ❌ {rel:<28} {nm} -> {LAYER_CN[lay2]} ← 应为接口层')
                bad += 1
        print(f'  ✅ {rel:<28} {len(j["urls"])} 条接口' + (f'（{bad} 条层级错误）' if bad else ''))

    # 3) mirror/* 应全部是接口层
    print('\n=== 第 3 层：mirror/* (接口) ===')
    mdir = os.path.join(ROOT, 'mirror')
    for fn in sorted(os.listdir(mdir)):
        if fn == 'manifest.json':
            continue
        p = os.path.join(mdir, fn)
        if not os.path.isfile(p):
            continue
        rel = 'mirror/' + fn
        try:
            lay = layer_of(load(p))
        except Exception as e:
            problems.append({'sev': 'ERROR', 'msg': f'解析失败: {e}', 'where': rel})
            print(f'  ❌ {rel:<28} 解析失败')
            continue
        checked += 1
        if lay != 'api':
            problems.append({'sev': 'ERROR',
                             'msg': f'mirror/ 下应为接口层(sites)，实际是 {LAYER_CN[lay]}',
                             'where': rel})
            print(f'  ❌ {rel:<28} {LAYER_CN[lay]} ← 应移到 sources/')
        else:
            print(f'  ✅ {rel:<28} {LAYER_CN[lay]}')

    # 汇总
    errs = [p for p in problems if p['sev'] == 'ERROR']
    warns = [p for p in problems if p['sev'] == 'WARN']
    print(f'\n校验 {checked} 个本地引用：{len(errs)} 个错误，{len(warns)} 个警告')
    for p in errs:
        print(f"  ❌ [{p['where']}] {p['msg']}")
    for p in warns:
        print(f"  ⚠️  [{p['where']}] {p['msg']}")

    if args.json:
        print(json.dumps({'checked': checked, 'problems': problems},
                         ensure_ascii=False, indent=1))

    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main())
