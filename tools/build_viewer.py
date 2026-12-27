# -*- coding: utf-8 -*-
r"""把 kb-data.json 注入页面模板，生成可用的前端产物。

重建命令：
    python E:\Fredman\Study\知识库\可视化\kb_extract.py
    python E:\Fredman\Study\知识库\可视化\build_viewer.py

输出目录约定（--out 是「站点目录」，其下直接放 index.html 与 kb-data.json）：
    <out>/kb-viewer.html   —— 数据内嵌的单文件版，双击即开，离线可用
    <out>/index.html       —— 站点版，运行时 fetch 同目录的 kb-data.json
    <out>/kb-data.json     —— 数据文件，供站点版与 CI 部署使用
    <out>/README.md        —— 部署说明

站点版是 GitHub Pages 的部署目标：页面不内嵌数据，运行时读 kb-data.json，
所以只要仓库里的 kb-data.json 更新（由 CI 在 push 后重新生成），线上就同步。

参数：
    --data PATH      输入的 kb-data.json（默认：脚本同目录）
    --template PATH  页面模板（默认：脚本同目录的 viewer_template.html）
    --out DIR        输出目录（默认：脚本同目录）
    --mode MODE      both / single / site（默认 both）
"""

import argparse
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

SITE_README = r"""# 知识库卡片 · 站点版

本目录是 GitHub Pages 的部署目标。

- `index.html` —— 页面本体，**不内嵌数据**，运行时 `fetch('kb-data.json')`
- `kb-data.json` —— 由 `kb_extract.py` 从知识库与题库 Markdown 解析而来

因此「改完 md 就能同步」的链路是：

    改 md  →  kb_extract.py  →  kb-data.json  →  git push  →  CI 重新生成并部署  →  线上页面读到新数据

本地预览（需要起一个静态服务，因为页面用 fetch 读数据）：

    python -m http.server 8000
    # 打开 http://localhost:8000/

若只想双击打开而不启动服务，用同级的 `kb-viewer.html`（数据内嵌单文件版）。
"""


def build_html(tpl, payload):
    if '__KB_DATA__' not in tpl:
        raise SystemExit('template missing __KB_DATA__ placeholder')
    return tpl.replace('__KB_DATA__', payload)


def main(argv=None):
    ap = argparse.ArgumentParser(description='生成知识库前端产物')
    ap.add_argument('--data', default=None)
    ap.add_argument('--template', default=None)
    ap.add_argument('--out', default=None)
    ap.add_argument('--mode', choices=['both', 'single', 'site'], default='both')
    args = ap.parse_args(argv)

    tpl_path = Path(args.template).resolve() if args.template else HERE / 'viewer_template.html'
    data_path = Path(args.data).resolve() if args.data else HERE / 'kb-data.json'
    out_root = Path(args.out).resolve() if args.out else HERE

    tpl = tpl_path.read_text(encoding='utf-8')
    data = json.loads(data_path.read_text(encoding='utf-8'))

    if args.mode in ('both', 'single'):
        payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
        payload = payload.replace('</', '<\\/')
        out = out_root / 'kb-viewer.html'
        out.write_text(build_html(tpl, payload), encoding='utf-8')
        print('single-file html bytes:', out.stat().st_size)
        print('written:', out)

    if args.mode in ('both', 'site'):
        # --out 语义有两种：显式给出时它就是站点目录；未给出时默认写到脚本同级的 site\
        out_root = Path(args.out).resolve() if args.out else HERE / 'site'
        out_root.mkdir(parents=True, exist_ok=True)
        (out_root / 'index.html').write_text(build_html(tpl, ''), encoding='utf-8')
        dst_data = out_root / 'kb-data.json'
        if data_path.resolve() != dst_data.resolve():
            shutil.copyfile(data_path, dst_data)
        # 工作空间规范：Markdown 一律 UTF-8 无 BOM + LF（obsidian_sync verify 会查 CRLF）
        (out_root / 'README.md').write_text(SITE_README, encoding='utf-8', newline='\n')
        print('site index.html bytes:', (out_root / 'index.html').stat().st_size)
        print('site kb-data.json bytes:', (out_root / 'kb-data.json').stat().st_size)
        print('written:', out_root)

    n = sum(len(c['blocks']) for f in data['files'] for c in f['chapters'])
    print('cards(chapters*blocks):', n)
    print('files:', len(data['files']))
    print('questions:', len(data.get('questions', {})))


if __name__ == '__main__':
    main()
