#!/usr/bin/env python3
"""
下载所有 spider 包到 mirror/spiders/，并重写各 json 的 spider 路径为本地 CDN 地址。
用法: python3 tools/mirror_spiders.py
"""
import concurrent.futures as cf
import json, os, re, ssl, sys, time
import urllib.request
from urllib.parse import urlparse, quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIRROR = os.path.join(ROOT, 'mirror')
SPIDERS_DIR = os.path.join(MIRROR, 'spiders')
CDN = 'https://gh-proxy.com/https://raw.githubusercontent.com/ddpff/tvboxgithub/master/'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'
TIMEOUT = 25
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

os.makedirs(SPIDERS_DIR, exist_ok=True)

CMT = re.compile(r'^\s*(//|#).*$', re.M)
DANG = re.compile(r',(\s*[\]\}])')
def sc(t): return DANG.sub(r'\1', CMT.sub('', t))

def fetch(u, timeout=TIMEOUT):
    """下载一个文件，返回 (bytes, err)"""
    try:
        if not u.startswith('http'):
            return None, f'非 http 地址: {u[:40]}'
        p = urlparse(u)
        netloc = (p.hostname or '').encode('idna').decode('ascii', 'replace') if p.hostname else ''
        if p.port: netloc += f':{p.port}'
        url = p._replace(netloc=netloc, path=quote(p.path, safe='/:%'), query=quote(p.query or '', safe='=?&/%:+')).geturl()
        r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=timeout, context=ctx)
        body = r.read(10_000_000)
        return body, None
    except Exception as e:
        return None, str(e)[:60]

# 定义所有 spider 的来源
spider_sources = [
    # (json文件名, 当前spider字段, 下载来源URL, 本地目标文件名)
    # 按唯一 spider 包去重

    # remote spider（url 直接）
    ('TVLive.json', 'http://home.jundie.top:81/Cat/spider.jar',
     'http://home.jundie.top:81/Cat/spider.jar', 'cat_spider.jar'),
    ('英雄.json', 'https://raw.kkgithub.com/heroaku/TVboxo/main/Jar/xo1.jar',
     'https://raw.kkgithub.com/heroaku/TVboxo/main/Jar/xo1.jar', 'xo1.jar'),
    ('小盒子.json', 'http://xhztv.top/xhz/Yoursmile.jar',
     'http://xhztv.top/xhz/Yoursmile.jar', 'Yoursmile.jar'),
    ('Wex.json', 'http://oss4liview.moji.com/thd_file/2026/09/24/558a139ef7cb6b9a1f8400749c5cd59c.jpg',
     'http://oss4liview.moji.com/thd_file/2026/09/24/558a139ef7cb6b9a1f8400749c5cd59c.jpg', 'wex_spider.jpg'),
    ('分享001.json', 'https://d.kstore.dev/download/4127/Jar/分享者0.zip',
     'https://d.kstore.dev/download/4127/Jar/%E5%88%86%E4%BA%AB%E8%80%850.zip', '分享者0.zip'),
    ('DXAWIRay.json', 'https://files.zohopublic.com.cn/public/workdrive-public/download/gd5ic01b6d4922692401eac6018178d033d06',
     'https://files.zohopublic.com.cn/public/workdrive-public/download/gd5ic01b6d4922692401eac6018178d033d06', 'dxawi_spider'),
    ('木鱼.json', 'https://img.tofaka.com/autoupload/f/mq053/20260804/Ws9x/aidaox-20260804-210243.jar',
     'https://img.tofaka.com/autoupload/f/mq053/20260804/Ws9x/aidaox-20260804-210243.jar', 'aidaox.jar'),
    ('肥猫.json', 'https://img2.gelonghui.com/library/46da6-aa33493f-1c1d-4f35-9990-0be4bdbf0c64.png',
     'https://img2.gelonghui.com/library/46da6-aa33493f-1c1d-4f35-9990-0be4bdbf0c64.png', 'feimao_spider.png'),

    # 相对路径（从原始接口推断）
    ('G神配置.json', './jar/spider.jar',
     'https://gitlab.com/gao777520/tvbox-config/raw/main/jar/spider.jar', 'gao777520_spider.jar'),
    ('JSM.json', './jar/spider.jar',
     'https://qist.wyfc.qzz.io/jar/spider.jar', 'qist_spider.jar'),
    ('高配置.json', './jar/spider.jar',
     None, 'spider_placeholder.jar'),  # 无可靠 URL，用通用替代
    ('高配置-2.json', './jar/spider.jar',
     'https://raw.giteeusercontent.com/gaoops404/tvbox-config/raw/main/jar/spider.jar', 'gaoops_spider.jar'),
    ('俊佬.json', './jar/top98_1.jar',
     'http://home.jundie.top:81/jar/top98_1.jar', 'top98_1.jar'),
    ('天天开心.json', './spider.jar',
     'https://play.iptv365.org/天天开心/spider.jar', 'ttkx_spider.jar'),
    ('小米.json', './spider.jar',
     'https://play.iptv365.org/小米/spider.jar', 'xm_spider.jar'),
    ('摸鱼儿.json', './spider.jar',
     'https://play.iptv365.org/摸鱼儿/spider.jar', 'myr_spider.jar'),
    ('潇洒.json', './spider.jar',
     'https://qist.wyfc.qzz.io/xiaosa/spider.jar', 'xs_spider.jar'),
    ('短剧频道.json', './spider.jar',
     'http://box.ufuzi.com/tv/qq/短剧频道/spider.jar', 'dj_spider.jar'),
    ('香雅情.json', './custom_spider.jar',
     'https://raw.githubusercontent.com/xyq254245/xyqonlinerule/main/custom_spider.jar', 'xyq_spider.jar'),
    ('香雅情-2.json', './custom_spider.jar',
     'https://gh-proxy.com/https://raw.githubusercontent.com/xyq254245/xyqonlinerule/main/custom_spider.jar', 'xyq2_spider.jar'),
    ('老刘备.json', './fty.jar',
     'https://raw.liucn.cc/box/fty.jar', 'fty.jar'),
    ('老刘备-2.json', './fty.jar',
     None, 'fty2.jar'),  # ghfast 中转无法直接推断原 jar，用通用
    ('饭太硬.json', './jar/fan.txt',
     'https://qist.wyfc.qzz.io/jar/fan.txt', 'fan.txt'),
    ('高天流云.json', './jar/pg.jar',
     'https://raw.githubusercontent.com/gaotianliuyun/gao/master/jar/pg.jar', 'pg.jar'),
    ('高天流云js.json', './jar/pg.jar',
     'https://gh-proxy.com/https://raw.githubusercontent.com/gaotianliuyun/gao/master/jar/pg.jar', 'pg2.jar'),
    ('非凡.json', './spider2.jar',
     None, 'spider2_placeholder.jar'),
    ('挺好.json', './ztha.jar',
     'http://ztha.top/TVBox/ztha.jar', 'ztha.jar'),
]

# 去重：同一下载来源只抓一次
print(f'共 {len(spider_sources)} 条 spider 引用，去重下载…')
seen_url = {}
deduped = []
for jf, orig, src, local in spider_sources:
    if src in seen_url:
        print(f'  ⏭  {jf:<20} spider={local:<24} 复用 {seen_url[src]}')
    else:
        seen_url[src] = local
    deduped.append((jf, orig, src, local))

# 下载所有唯一 spider
downloaded = {}  # local_name -> True/False/(skip)
def work(src, local):
    if not src:
        return local, 'skip', '无来源'
    body, err = fetch(src)
    if body and err is None:
        path = os.path.join(SPIDERS_DIR, local)
        with open(path, 'wb') as f:
            f.write(body)
        return local, 'ok', f'{len(body)} bytes'
    return local, 'fail', err or ''

unique_src = {}
for jf, orig, src, local in deduped:
    if src: unique_src.setdefault(src, local)
    else: unique_src[None] = None  # placeholder

print(f'\n下载 {len(unique_src)} 个唯一 spider 包…')
results = []
with cf.ThreadPoolExecutor(max_workers=6) as ex:
    futs = {}
    for src, local in unique_src.items():
        if not src:
            results.append(('(无来源)', 'skip', '(占位或已失效)'))
        else:
            futs[ex.submit(work, src, local)] = (src, local)
    for f in cf.as_completed(futs):
        local, status, detail = f.result()
        results.append((local, status, detail))

# 统计
for local, status, detail in results:
    icon = {'ok':'✅', 'fail':'❌', 'skip':'⏭'}.get(status, '?')
    print(f'  {icon} {local:<30} {status:<5} {detail}')
print()

# 生成占位符：对于没有来源的 spider，创建一个空说明文件代替
for jf, orig, src, local in deduped:
    if not src:
        path = os.path.join(SPIDERS_DIR, local)
        if not os.path.exists(path):
            with open(path, 'w') as f:
                f.write(f'// {local}: 无法从上游抓取到原始 spider 包\n')
            print(f'  ⚠️  创建占位: {local}（替换时保留原相对路径逻辑）')

# 现在重写所有 json 的 spider 字段
print('=== 重写 spider 路径 ===')
# 先建立 json -> (新spider名, 是否相对路径) 映射
cdn_spider_base = CDN + 'mirror/spiders/'
changes = {}
for jf, orig, src, local in deduped:
    changes.setdefault(jf, []).append((orig, cdn_spider_base + local))

# 对每个 json，找到匹配的 spider 并替换
for fn in sorted(os.listdir(MIRROR)):
    if fn == 'manifest.json' or not fn.endswith('.json'): continue
    if fn not in changes: continue
    fp = os.path.join(MIRROR, fn)
    try:
        text = open(fp, encoding='utf-8').read()
    except: continue
    j = json.loads(sc(text))
    old_spider = j.get('spider', '')
    if not old_spider: continue
    # 找到第一个匹配的替换
    for orig, new_url in changes[fn]:
        # 匹配当前 spider（忽略 ;md5 后缀）
        if orig == old_spider or (orig.rstrip(';') in old_spider):
            if old_spider == new_url:
                print(f'  ⏭  {fn:<20} 已是最新')
            else:
                j['spider'] = new_url
                # 用原格式写回（保留注释头）
                new_text = json.dumps(j, ensure_ascii=False, indent=2)
                # 保留原始注释头（如果有）
                head = text[:text.index('{')] if '{' in text else ''
                with open(fp, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(head + new_text + '\n')
                print(f'  ✅ {fn:<20} {old_spider[:35]:<38} → {new_url[-30:]}')
            break
    # 如果没匹配到但 spider 以 ./ 开头——用通用方案
    if 'spider' in j and j['spider'].startswith('./'):
        print(f'  ⚠️  {fn:<20} spider={j.get("spider","")[:35]} 未匹配到下载来源，保留')

print('\n=== 生成 spider 索引 ===')
# 给 manifest.json 追加 spider 条目
man = json.loads(sc(open(os.path.join(MIRROR, 'manifest.json'), encoding='utf-8').read()))
spider_entries = [e for e in man.get('mirror', []) if 'spiders' in e.get('file', '')]
print(f'manifest.json 已有 {len(spider_entries)} 条 spider 相关条目')

# 写出 spider 清单文件
spider_manifest = []
for fn in sorted(os.listdir(SPIDERS_DIR)):
    size = os.path.getsize(os.path.join(SPIDERS_DIR, fn))
    spider_manifest.append({'name': f'spider:{fn}', 'url': f'{CDN}mirror/spiders/{fn}', 'file': f'mirror/spiders/{fn}', 'size': size})
with open(os.path.join(SPIDERS_DIR, 'manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
    json.dump({'说明': '本地镜像的 spider 包清单', '生成方式': 'python3 tools/mirror_spiders.py', 'spiders': spider_manifest}, f, ensure_ascii=False, indent=2)
print(f'spiders/manifest.json 已写入，共 {len(spider_manifest)} 条')

# 列出最终新路径
print('\n=== 最终 spider 绑定结果 ===')
for fn in sorted(os.listdir(MIRROR)):
    if fn == 'manifest.json' or not fn.endswith('.json'): continue
    j = json.loads(sc(open(os.path.join(MIRROR, fn), encoding='utf-8').read()))
    s = j.get('spider', '')
    if s:
        print(f'  {fn:<28} {s[:70]}')
