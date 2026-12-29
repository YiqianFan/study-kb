# -*- coding: utf-8 -*-
r"""知识库 Markdown -> 结构化 JSON（只读源文件，不修改知识库）。

输入：<学科>/知识库/*.md（规律库 / 答题技巧卡 / 错题索引 / 字词积累 / 00-索引）
输出：kb-data.json（同级目录）

重建命令：
    python E:\Fredman\Study\知识库\可视化\kb_extract.py

解析规则要点：
  - 只有缩进 0 的粗体条目才算「字段」；缩进 2 的粗体子条目属于上一字段的条目。
  - 字段内条目按缩进建多级树，步骤下的补充说明不会被压平。
  - 表格分隔行不当作数据行。
  - 逐行计数：源文件每一行（非空、非 frontmatter、非标记）都必须被结构化收纳。
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

# 脱敏规则只有一处来源：sync_publish.py。公开构建时先对源 md 跑同一套脱敏再解析，
# 这样即使 content/ 漏了，产物里也不可能出现个人痕迹。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_publish  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
STRIP_ANSWERS = False
OUT_NAME = 'kb-data.json'

RE_FM = re.compile(r'^---\s*\n(.*?)\n---\s*\n?', re.S)
RE_H = re.compile(r'^(#{1,6})\s+(.*)$')
RE_BOLD_LABEL = re.compile(r'^(?P<indent>[ \t]*)[-*]\s+\*\*(?P<label>[^*]+?)\*\*(?P<mid>[^\n]*?)[：:]\s*(?P<text>.*)$')
RE_BOLD_ONLY = re.compile(r'^(?P<indent>[ \t]*)[-*]\s+\*\*(?P<label>[^*]+?)\*\*\s*$')
RE_BULLET = re.compile(r'^(?P<indent>[ \t]*)[-*]\s+(?P<text>.*)$')
RE_ORDERED = re.compile(r'^(?P<indent>[ \t]*)(?P<num>\d+)[.)]\s+(?P<text>.*)$')
RE_TABLE = re.compile(r'^\s*\|.*\|\s*$')
RE_WIKI = re.compile(r'\[\[([^\]|]+)(?:\|([^\]]*))?\]\]')
RE_START = re.compile(r'<!--\s*\S+:start\s*-->')
RE_END = re.compile(r'<!--\s*\S+:end\s*-->')
RE_VOL = re.compile(r'(?:\d{4}-\d{2}-\d{2}-[^\s，。；、）)/|]+|日期未知-[^\s，。；、）)/|]+|情景\s*\d+)')
RE_EXAMPLE = re.compile(r'\*\*([^*]+?)[·・]\s*第\s*(\d+)(?:\s*[-–—~至]\s*(\d+))?\s*题\*\*')
RE_QNO = re.compile(r'第([\d\-]+)题')
RE_QH = re.compile(r'^##\s+(.*)$')
RE_SEP = re.compile(r'^:?-{2,}:?$')

FIELD_KINDS = {
    '答题技巧卡.md': '答题技巧卡',
    '规律库.md': '规律库',
    '错题索引.md': '错题索引',
    '字词积累.md': '字词积累',
    '00-索引.md': '索引',
}


def guess_kind(fname):
    return FIELD_KINDS.get(fname, '')


def parse_question_link(target):
    parts = target.split('/')
    if len(parts) < 4 or parts[1] != '题库':
        return None
    m = RE_QNO.search(parts[-1])
    return {'subject': parts[0], 'volume': parts[2], 'qno': m.group(1) if m else '',
            'file': parts[-1], 'path': target}


def parse_frontmatter(text):
    m = RE_FM.match(text)
    if not m:
        return {}, text
    fm, body = {}, text[m.end():]
    key = None
    for line in m.group(1).split('\n'):
        if not line.strip():
            continue
        if line.lstrip().startswith('- ') and key:
            if isinstance(fm.get(key), list):
                fm[key].append(line.lstrip()[2:].strip())
            continue
        if ':' in line:
            key, val = line.split(':', 1)
            key = key.strip()
            val = val.strip()
            fm[key] = val if val else []
    return fm, body


def split_links(text):
    return [{'target': t.strip(), 'label': (l or '').strip()} for t, l in RE_WIKI.findall(text)]


def build_tree(rows):
    root = []
    stack = []
    for r in rows:
        node = {'text': r['text'].strip(), 'children': []}
        if r.get('n'):
            node['n'] = r['n']
        while stack and stack[-1][0] >= r['indent']:
            stack.pop()
        if stack:
            stack[-1][1]['children'].append(node)
        else:
            root.append(node)
        stack.append((r['indent'], node))
    return root


def clean_value(v):
    """公开模式下 read_status 只留状态词（完整 / 存疑 / 辨认不清），笔迹观测剥掉。"""
    if not v or not STRIP_ANSWERS:
        return v
    return sync_publish.strip_read_status_value(v)


def parse_question_file(path, subject, raw=None):
    """解析题库卡片（题库/<卷>/第NN题.md）。"""
    if raw is None:
        raw = path.read_text(encoding='utf-8-sig')
    fm, body = parse_frontmatter(raw)
    rel = path.relative_to(ROOT).as_posix()
    sections = {}
    cur = None
    for line in body.split('\n'):
        m = RE_QH.match(line)
        if m:
            cur = m.group(1).strip()
            sections.setdefault(cur, [])
            continue
        if cur is not None:
            sections[cur].append(line)
    for k in sections:
        while sections[k] and not sections[k][-1].strip():
            sections[k].pop()
    pts = fm.get('points')
    return {
        'path': rel,
        'subject': fm.get('subject') or subject,
        'volume': fm.get('volume') or '',
        'qno': fm.get('qno') or '',
        'qtype': fm.get('qtype') or '',
        'points': pts if isinstance(pts, list) else ([pts] if pts else []),
        'answer_source': fm.get('answer_source') or '',
        'read_status': clean_value(fm.get('read_status') or ''),
        'attribution': '' if STRIP_ANSWERS else (fm.get('attribution') or ''),
        'corrected': '' if STRIP_ANSWERS else (fm.get('corrected') or ''),
        'scenario': fm.get('scenario') or '',
        'layer': fm.get('layer') or '',
        'points_total': fm.get('points_total') or '',
        'sections': sections,
    }


def parse_file(path, subject, raw=None):
    if raw is None:
        raw = path.read_text(encoding='utf-8-sig')
    fm, body = parse_frontmatter(raw)
    rel = path.relative_to(ROOT).as_posix()
    kind = fm.get('kind') or guess_kind(path.name)
    lines = body.split('\n')

    doc_title = ''
    chapters = []
    intro = []
    ch = None
    ent = None
    field = None
    consumed = 0
    total_lines = 0

    def new_chapter(name):
        c = {'name': name, 'blocks': [], 'notes': []}
        chapters.append(c)
        return c

    def flush_field():
        nonlocal field
        if field is None or ent is None:
            field = None
            return
        items = build_tree(field['rows'])
        if field['text']:
            items.insert(0, {'text': field['text'], 'children': []})
        ent['fields'].append({'label': field['label'], 'items': items, 'links': []})
        field = None

    def new_entry(title):
        nonlocal ent, ch
        flush_field()
        e = {'title': title, 'notes': [], 'fields': [], 'subheads': [], 'tables': [], 'links': []}
        if ch is None:
            ch = new_chapter('正文')
        ch['blocks'].append({'type': 'entry', 'entry': e})
        ent = e
        return e

    for raw_line in lines:
        line = raw_line.rstrip()
        s = line.strip()
        if not s or s in ('---', '***', '___'):
            continue
        if RE_START.match(s) or RE_END.match(s):
            continue
        total_lines += 1

        mh = RE_H.match(s)
        if mh:
            level, text = len(mh.group(1)), mh.group(2).strip()
            consumed += 1
            if level == 1:
                doc_title = doc_title or text
                continue
            if level == 2:
                flush_field()
                ch = new_chapter(text)
                ent = None
                continue
            if level == 3:
                if ch is None:
                    ch = new_chapter('正文')
                new_entry(text)
                continue
            if level >= 4:
                if ent is not None:
                    ent['subheads'].append(text)
                else:
                    if ch is None:
                        ch = new_chapter('正文')
                    ch['blocks'].append({'type': 'subhead', 'text': text})
                continue

        if s.startswith('>'):
            txt = s[1:].strip()
            consumed += 1
            if ent is not None:
                ent['notes'].append(txt)
            elif ch is not None:
                ch['notes'].append(txt)
            else:
                intro.append(txt)
            continue

        if RE_TABLE.match(line):
            cells = [c.strip() for c in s.strip('|').split('|')]
            consumed += 1
            if all(RE_SEP.match(c) for c in cells if c):
                continue
            if ent is not None:
                target = ent['tables']
            elif ch is not None:
                target = ch['blocks']
            else:
                continue
            if target and isinstance(target[-1], dict) and target[-1].get('type') == 'table':
                target[-1]['rows'].append(cells)
            else:
                target.append({'type': 'table', 'header': cells, 'rows': []})
            continue

        mb = RE_BOLD_LABEL.match(line)
        mo = RE_BOLD_ONLY.match(line) if not mb else None
        if mb or mo:
            indent = len((mb or mo).group('indent').expandtabs(4))
            if indent == 0:
                flush_field()
                label = (mb.group('label') if mb else mo.group('label')).strip()
                mid = mb.group('mid').strip() if mb else ''
                if mid:
                    label += mid
                text = mb.group('text').strip() if mb else ''
                field = {'label': label, 'rows': [], 'text': text}
                if ent is None:
                    if ch is None:
                        ch = new_chapter('正文')
                    ch['blocks'].append({'type': 'text', 'lines': [s]})
                consumed += 1
                continue

        mo2 = RE_ORDERED.match(line)
        mb2 = RE_BULLET.match(line)
        if mo2 or mb2:
            if mo2:
                indent = len(mo2.group('indent').expandtabs(4))
                text = mo2.group('text')
                num = mo2.group('num')
            else:
                indent = len(mb2.group('indent').expandtabs(4))
                text = mb2.group('text')
                num = None
            consumed += 1
            if ent is not None and field is not None:
                field['rows'].append({'indent': indent, 'text': text, 'n': num})
            elif ent is not None:
                flush_field()
                field = {'label': '要点', 'rows': [], 'text': ''}
                field['rows'].append({'indent': indent, 'text': text, 'n': num})
            else:
                if ch is None:
                    ch = new_chapter('正文')
                if ch['blocks'] and ch['blocks'][-1].get('type') == 'list':
                    blk = ch['blocks'][-1]
                else:
                    blk = {'type': 'list', 'items': []}
                    ch['blocks'].append(blk)
                blk['items'].append({'text': text.strip(), 'indent': indent})
            continue

        consumed += 1
        if ent is not None:
            if field is not None and field['rows']:
                field['rows'][-1]['text'] += ' ' + s
            else:
                ent['notes'].append(s)
        elif ch is not None:
            ch['notes'].append(s)
        else:
            intro.append(s)

    flush_field()

    for c in chapters:
        for blk in c['blocks']:
            if blk.get('type') != 'entry':
                continue
            e = blk['entry']
            refs = []
            qlinks = []
            examples = []
            for f in e['fields']:
                f['links'] = split_links(' '.join(i['text'] for i in f['items']))
                e['links'].extend(f['links'])
                if ('来源' in f['label']) or ('出现' in f['label']):
                    plain = ' '.join(i['text'] for i in f['items'])
                    plain = re.sub(r'\[\[[^\]]*\]\]', ' ', plain)
                    refs.extend(RE_VOL.findall(plain))
                for lk in f['links']:
                    q = parse_question_link(lk['target'])
                    if q:
                        qlinks.append(q)
                if '相关例题' in f['label']:
                    for it in f['items']:
                        for m in RE_EXAMPLE.finditer(it['text']):
                            vol = m.group(1).strip()
                            a = int(m.group(2))
                            b = int(m.group(3)) if m.group(3) else a
                            examples.append({'volume': vol, 'from': a, 'to': b,
                                             'text': m.group(0)})
            e['refs'] = sorted(set(refs))
            e['qlinks'] = qlinks
            e['examples'] = examples

    return {'subject': subject, 'kind': kind, 'path': rel, 'title': doc_title,
            'frontmatter': fm, 'intro': intro, 'chapters': chapters,
            'lines_total': total_lines, 'lines_consumed': consumed,
            'fields_count': sum(len(b['entry']['fields']) for c in chapters
                               for b in c['blocks'] if b.get('type') == 'entry')}


def parse_args(argv):
    ap = argparse.ArgumentParser(description='解析知识库与题库 Markdown，输出 kb-data.json')
    ap.add_argument('--root', default=None,
                    help='Study 根目录（默认取脚本上两级）')
    ap.add_argument('--out', default=None,
                    help='输出目录（默认为脚本所在目录）')
    ap.add_argument('--name', default='kb-data.json', help='输出文件名')
    ap.add_argument('--strip-answers', action='store_true',
                    help='剔除全部个人作答痕迹（公开发布时用）：题卡的「作答与批改」段落，'
                         '以及知识库卡片里的「我的表现」「对策」等字段')
    return ap.parse_args(argv)


def main(argv=None):
    global ROOT, OUT_DIR, STRIP_ANSWERS, OUT_NAME
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if args.root:
        ROOT = Path(args.root).resolve()
    if args.out:
        OUT_DIR = Path(args.out).resolve()
    OUT_NAME = args.name
    STRIP_ANSWERS = args.strip_answers
    files = []
    report = []
    # 公开模式下先按唯一来源的脱敏规则处理原文，再解析成结构化数据
    private_vols = sync_publish.load_private_volumes(ROOT) if STRIP_ANSWERS else set()
    for sub in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        kb = sub / '知识库'
        if not kb.is_dir():
            continue
        for md in sorted(kb.glob('*.md')):
            raw = md.read_text(encoding='utf-8-sig')
            if STRIP_ANSWERS:
                raw = sync_publish.strip_kb(raw, private_vols,
                                           md.name == '答题技巧卡.md',
                                           md.name == '00-索引.md')
            parsed = parse_file(md, sub.name, raw)
            files.append(parsed)
            heads = sum(1 for l in raw.split('\n') if l.startswith('### '))
            got = sum(1 for c in parsed['chapters'] for b in c['blocks'] if b.get('type') == 'entry')
            report.append({'file': parsed['path'], 'chapters': len(parsed['chapters']),
                           'h3': heads, 'entries': got, 'fields': parsed['fields_count'],
                           'line_gap': parsed['lines_total'] - parsed['lines_consumed']})

    empty = []
    for sub in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        kb = sub / '知识库'
        if kb.is_dir() and not list(kb.glob('*.md')):
            empty.append(sub.name)
    priority = {'答题技巧卡': 0, '规律库': 1, '字词积累': 2, '错题索引': 3, '索引': 4}
    files.sort(key=lambda f: (priority.get(f['kind'], 9), f['path']))

    questions = {}
    for sub in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        tb = sub / '题库'
        if not tb.is_dir():
            continue
        for md in sorted(tb.rglob('*.md')):
            raw = md.read_text(encoding='utf-8-sig')
            if STRIP_ANSWERS:
                raw = sync_publish.strip_question(raw)
            q = parse_question_file(md, sub.name, raw)
            questions[q['path']] = q

    # 相关例题 -> 题卡路径回链（卷次 + 题号）
    by_vol = {}
    for p, q in questions.items():
        by_vol.setdefault((q['subject'], q['volume']), []).append(q)

    def qno_key(s):
        m = re.match(r'^(\d+)', str(s).strip())
        return int(m.group(1)) if m else None

    linked = 0
    for f in files:
        for c in f['chapters']:
            for b in c['blocks']:
                if b.get('type') != 'entry':
                    continue
                e = b['entry']
                for ex in e.get('examples', []):
                    cands = by_vol.get((f['subject'], ex['volume']), [])
                    hits = []
                    for q in cands:
                        k = qno_key(q['qno'])
                        if k is None:
                            continue
                        if ex['from'] <= k <= ex['to']:
                            hits.append(q)
                    ex['paths'] = [q['path'] for q in hits]
                    if hits:
                        linked += 1

    # 对账：知识库卡片引用的每个题库链接都必须在题卡集合里
    missing = []
    for f in files:
        for c in f['chapters']:
            for b in c['blocks']:
                if b.get('type') != 'entry':
                    continue
                for lk in b['entry'].get('links', []):
                    t = lk.get('target', '')
                    if t.startswith('\u9898\u5e93') and t not in questions:
                        missing.append(t)

    if STRIP_ANSWERS:
        # 对外发布：剔除一切「我做了什么、错在哪」的痕迹。
        # 题卡：作答与批改段落；知识库卡片：我的表现 / 对策 / 我的作答 等字段。
        for q in questions.values():
            q['sections'].pop('作答与批改', None)
        # 字段判定用唯一来源的常量（与脱敏器、产物检查同口径）
        PRIVATE_KB_FIELDS = sync_publish.KB_PRIVATE_FIELDS
        for f in files:
            for ch in f['chapters']:
                for blk in ch['blocks']:
                    if blk.get('type') != 'entry':
                        continue
                    e = blk['entry']
                    e['fields'] = [fl for fl in e['fields']
                                   if not any(k in fl.get('label', '') for k in PRIVATE_KB_FIELDS)]

    # root 是本地 Study 路径。公开发布时（--strip-answers）置空：
    # 既不泄露本地路径，obsidian:// 跳转在公网站点上也没有意义。
    root_value = '' if STRIP_ANSWERS else str(ROOT)
    data = {'generated': date.today().isoformat(), 'root': root_value,
            'empty_subjects': empty, 'files': files, 'questions': questions}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / OUT_NAME
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')

    print('files: %d  entries: %d' % (len(files), sum(r['entries'] for r in report)))
    for r in report:
        print('  %-40s ch=%-3d h3=%-4d entries=%-4d fields=%-4d line_gap=%d' % (
            r['file'], r['chapters'], r['h3'], r['entries'], r['fields'], r['line_gap']))
    bad = [r for r in report if r['h3'] != r['entries'] or r['line_gap'] != 0]
    print('problem files:', len(bad))
    print('question cards:', len(questions))
    print('kb->question links missing target:', len(set(missing)))
    print('example refs linked to a question card:', linked)
    print('written:', out)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
