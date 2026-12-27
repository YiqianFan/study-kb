# -*- coding: utf-8 -*-
r"""把 Study 的知识库与题库 Markdown 同步到发布仓库的工作副本。

用法：
    python sync_publish.py --repo E:\Fredman\Publish\study-knowledge-base
    python sync_publish.py --check content          # 校验目录里是否还有个人痕迹

只处理 <学科>/知识库/*.md 与 <学科>/题库/**/*.md，不碰其它文件。

**同步时即脱敏**（公开仓库必须）：源 md 里本来带着「作答与批改」「我的表现」
「对策」这些个人痕迹，直接复制就会连同仓库一起公开。本脚本在写盘前就把它们
从 Markdown 里去掉，保证仓库里出现的一切都不含个人作答。

脱敏分三层：
    1. 题卡层：删「作答与批改」整段、frontmatter 的 attribution / corrected。
    2. 知识库层：删「我的表现」「对策」字段块、「我的表现」总表整节、
       以本人作答行为为对象的卡片、高频错题行、标题里的个人学情括注。
    3. 例题层：删逐题复述「你写了什么」的例题行、常见坑里引用本人卷面的括注，
       以及技巧卡里由这些例题带来的来源卷次。

另有块级判定：任何「失分归因枚举 + 题号」的块（「哪几题错在哪」）整块去掉。

脱敏只针对**承载个人数据的载体**，不按错误类型词删行——
「概念不清 / 计算失误 / 审题失误」在技巧卡里是正当知识内容。
本模块同时是唯一的规则来源：推前闸门与 CI 的隐私检查都跑同一套规则
（--check 幂等校验：已脱敏的目录再脱敏一次必须无变化）。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(r"E:\Fredman\Study")
SUBJECTS = ["语文", "数学", "物理", "化学", "地理"]

# 题卡里整段去掉的二级标题
Q_PRIVATE_SECTIONS = ("作答与批改",)

# 知识库里整节去掉的章节：这些章节记录的是**本人的卷面**与失分情况
KB_PRIVATE_SECTIONS = ("我的表现",)

# 以本人作答行为为对象的卡片（标题本身就是个人表现陈述）→ 整节去掉
KB_PERSONAL_CARDS = (
    "客观题卡上手写答案",
    "订正不等于订正到位",
    "列式正确但没有结论",
    "重点划出来了，答案没写",
)

# 知识库卡片里整块去掉的粗体字段（缩进 0 的条目及其子条目）
KB_PRIVATE_FIELDS = ("我的表现", "我的作答", "对策", "批改痕迹", "失分归因")

# 失分归因的固定枚举（AGENTS.md §2 阶段 5）——用于判定「本人在哪几题上错在哪」
# 刻意不含「审题失误 / 计算失误」：这两个词在技巧卡的常见坑里是正当知识
ERROR_ENUM = (
    "知识点未掌握", "概念不清", "方法没想到", "步骤不规范", "表述不规范",
    "未作答", "无法归因",
)

# 标题里出现这些词，说明该标题自带个人学情信息
HEADING_PRIVATE = ("有作答", "失分归因", "做过并有批改")

# 观测**本人卷面**的词汇：出现在字段里，就是在描述自己写了什么
PERSONAL_OBSERVE = (
    "黑笔", "蓝笔", "红笔", "笔迹", "涂改", "划掉", "填涂", "漏填",
    "未作答", "答错", "全对", "半对", "订正层", "批改",
)

# 含真实学情统计的**数据行**（字段行或表格行）。
# 注意：**不能**把错误类型词当通用行级标记——「概念不清 / 计算失误 / 审题失误」
# 在技巧卡里是正当知识内容（如「常见坑：审题失误」）。也不能把「已订正 / 待复查」
# 当通用标记——它们在技巧卡正文里也是正当说法（如「不要混进『已订正』清单」），
# 按词删行会把正文步骤整段删掉。
PRIVATE_ROW_MARKERS = (
    "失分归因", "已订正", "待复查", "错因归因",
    "做过并有批改", "考生已作答", "我的作答", "批改痕迹",
)

RE_SCRIPT_BLOCK = re.compile(
    r"<!--\s*错题清单:start\s*-->.*?<!--\s*错题清单:end\s*-->",
    re.S,
)

RE_KB_FIELD = re.compile(r"^([ \t]*)[-*]\s*\*\*(?P<label>[^*]+?)\*\*")

# 题号引用：第 N 题；以及 4、6、16 这种题号串
RE_QNO = re.compile(r"第\s*\d")
RE_QNO_LIST = re.compile(r"\d(?:\.\d+)?\s*、\s*\d")

# 错题索引里的错题明细表行：卷次 | 题号 | 考点 | 归因 | 订正 | 链接
RE_WRONG_TABLE_ROW = re.compile(
    r"^\|\s*[^|]*\|\s*\d+\s*\|.*\|\s*(?:知识点未掌握|概念不清|方法没想到|"
    r"审题失误|计算失误|步骤不规范|表述不规范|未作答|无法归因)\s*\|"
)

INDENT = (" ", "\t")


# ---------------------------------------------------------------- 题卡层

def strip_question(text):
    """去掉题卡的「作答与批改」整段，以及 frontmatter 里的失分归因与订正状态。"""
    out = []
    skipping = False
    in_fm = False
    for i, line in enumerate(text.split("\n")):
        if i == 0 and line.strip() == "---":
            in_fm = True
            out.append(line)
            continue
        if in_fm:
            if line.strip() == "---":
                in_fm = False
                out.append(line)
                continue
            if line.startswith("attribution:") or line.startswith("corrected:"):
                continue
            out.append(line)
            continue
        m = re.match(r"^##\s+(.*)$", line)
        if m:
            skipping = m.group(1).strip() in Q_PRIVATE_SECTIONS
        if not skipping:
            out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------- 知识库层

def _is_heading(line):
    s = line.lstrip()
    return s.startswith("#") and len(s) > 1 and (s[1] == " " or s[1] == "#")


def _heading_text(line):
    return line.strip().lstrip("#").strip()


def _heading_level(line):
    s = line.lstrip()
    n = 0
    while n < len(s) and s[n] == "#":
        n += 1
    return n


def _split_sections(lines):
    """返回 [(标题行下标, 该节结束下标(不含)), ...]

    结束下标按**标题层级**算：到下一个同级或更高级的标题为止。
    （按「下一个任意标题」算会把 ## 模块标题误判成空节——它的正文在 ### 子节里。）
    """
    heads = [(i, _heading_level(l)) for i, l in enumerate(lines) if _is_heading(l)]
    out = []
    for k, (s, lv) in enumerate(heads):
        e = len(lines)
        for (j, lv2) in heads[k + 1:]:
            if lv2 <= lv:
                e = j
                break
        out.append((s, e))
    return out


def _field_label(line):
    m = RE_KB_FIELD.match(line)
    return m.group("label").strip() if m else None


def _is_data_line(line):
    """数据行 = 字段行（- **标签**：…）或表格行（| … |）"""
    s = line.strip()
    return s.startswith("|") or _field_label(line) is not None


def _heading_core(head):
    """取标题的核心词：优先「」内的内容，否则去掉编号与类型前缀"""
    if "「" in head and "」" in head:
        a = head.find("「")
        b = head.find("」")
        return head[a + 1:b]
    t = head
    if "·" in t:
        t = t.split("·")[-1].strip()
    if "、" in t[:5]:
        t = t.split("、", 1)[1]
    return t.strip()


def _drop_sections(lines, titles):
    """整节去掉标题命中 titles 的章节，返回 (新行, 被删标题列表)"""
    drop = set()
    dropped = []
    for s, e in _split_sections(lines):
        h = _heading_text(lines[s])
        if any(t in h for t in titles):
            drop.update(range(s, e))
            dropped.append(lines[s])
    return [l for i, l in enumerate(lines) if i not in drop], dropped


def _drop_field_blocks(lines, labels):
    """去掉粗体字段块（含其缩进子条目）"""
    out = []
    skip_indent = None
    for line in lines:
        m = RE_KB_FIELD.match(line)
        if m:
            indent = len(m.group(1).expandtabs(4))
            label = m.group("label").strip()
            if indent == 0 and any(k in label for k in labels):
                skip_indent = 0
                continue
            skip_indent = None
        elif skip_indent is not None:
            if line.strip() and not line.startswith(INDENT):
                skip_indent = None
            else:
                continue
        out.append(line)
    return out


def _is_example_bullet(line):
    """例题条目行：缩进的列表项，或带「卷·第N题」「合看」的不缩进列表项"""
    s = line.strip()
    if not s.startswith("- "):
        return False
    if line[:1] in INDENT:
        return True
    return ("·第" in s) or s.startswith("- **合看")


def _strip_examples(lines, vols):
    """例题层：删掉逐题复述本人作答的例题行（连带「合看」与空掉的标签行）"""
    out = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.strip().startswith("- ") and "相关例题" in line and "**" in line:
            j = i + 1
            ex = []
            while j < n and _is_example_bullet(lines[j]):
                ex.append(lines[j])
                j += 1
            # 只有当这个例题块里**确实引用了带作答的卷**时，「合看」才是个人表现
            # 的复述；否则「合看」是跨题的方法归纳（很有价值），必须保留。
            cited = [e for e in ex if any(v in e for v in vols)]
            personal = list(cited)
            if cited:
                personal += [e for e in ex if e.strip().startswith("- **合看")]
            if ex and len(personal) == len(ex):
                # 例题全部来自带作答的卷 → 整块删掉（含标签行）
                i = j
                continue
            if personal:
                out.append(line)
                for e in ex:
                    if e in personal:
                        continue
                    out.append(e)
            else:
                out.append(line)
                out.extend(ex)
            i = j
            continue
        out.append(line)
        i += 1
    return out


def _strip_tech_sources(lines, vols):
    """技巧卡的「来源卷次」若指向带作答的卷 → 删掉（它的例题已删，来源不再外发）"""
    out = []
    for line in lines:
        label = _field_label(line)
        if label == "来源卷次" and any(v in line for v in vols):
            keep = [p for p in line.split("；") if not any(v in p for v in vols)]
            new = "；".join(keep).strip()
            if new.rstrip("： ").strip() in ("", "- **来源卷次**"):
                continue
            out.append(new)
            continue
        out.append(line)
    return out


def _has_qno(line):
    if RE_QNO.search(line):
        return True
    return bool(RE_QNO_LIST.search(line))


def _flush_block(block):
    """块（空行分隔）里若有「归因枚举 + 题号」→ 整块去掉"""
    if not block:
        return []
    for l in block:
        if any(e in l for e in ERROR_ENUM) and _has_qno(l):
            return []
    return block


def _drop_personal_blocks(lines):
    """块级判定：空行分隔的块里若出现「归因枚举 + 题号」→ 整块去掉"""
    out = []
    block = []
    for line in lines:
        if line.strip():
            block.append(line)
            continue
        out.extend(_flush_block(block))
        block = []
        out.append(line)
    out.extend(_flush_block(block))
    return out


def _drop_observed_field_blocks(lines):
    """字段块里出现对本人卷面的观测（黑笔 / 蓝笔 / 填涂…）→ 整块去掉"""
    out = []
    skip = False
    for line in lines:
        label = _field_label(line)
        if label:
            skip = any(m in line for m in PERSONAL_OBSERVE)
            if skip:
                continue
            out.append(line)
            continue
        if skip:
            if line.strip() and not line.startswith(INDENT):
                skip = False
            else:
                continue
        out.append(line)
    return out


def _strip_heading_private_paren(line):
    """标题里的个人学情括注（如「（有作答，25 题有失分归因）」）→ 去掉"""
    if not _is_heading(line):
        return line
    i = line.rfind("（")
    j = line.rfind("）")
    if i < 0 or j < i:
        return line
    inner = line[i + 1:j]
    if any(m in inner for m in HEADING_PRIVATE):
        return line[:i].rstrip() + line[j + 1:]
    return line


def _strip_personal_paren(line):
    """去掉括注里引用本人卷面的部分（常见坑里的证据括注）"""
    out = []
    i = 0
    while i < len(line):
        if line[i] == "（":
            j = line.find("）", i)
            if j < 0:
                out.append(line[i:])
                break
            inner = line[i + 1:j]
            if any(m in inner for m in PERSONAL_OBSERVE) or "本次" in inner:
                i = j + 1
                continue
            out.append(line[i:j + 1])
            i = j + 1
        else:
            out.append(line[i])
            i += 1
    return "".join(out)


def _drop_empty_sections(lines):
    """删掉脱敏后变空的章节（只剩标题）"""
    while True:
        drop = set()
        for s, e in _split_sections(lines):
            body = lines[s + 1:e]
            substantive = [x for x in body if x.strip() and x.strip() != "---"]
            if not substantive:
                drop.add(s)
        if not drop:
            break
        lines = [l for i, l in enumerate(lines) if i not in drop]
    return lines


def _strip_index_refs(lines, cores):
    """索引文件里指向已删章节的条目行 → 删掉，避免悬空链接"""
    if not cores:
        return lines
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("-") and any(c and c in line for c in cores):
            continue
        out.append(line)
    return out


def strip_kb(text, vols, is_tech=False, is_index=False):
    """知识库层的脱敏"""
    text = RE_SCRIPT_BLOCK.sub("", text)
    # 说明文字里提到该区名字的段落也去掉（否则「错题清单:start」字样仍会命中闸门）
    # 注意：这里**不能**用 re.S —— `.` 跨行会让匹配一路吞到下一个 `> ` 行或文件末尾，
    # 曾把整章标题连同内容一起删掉。这里只删**单行**。
    text = re.sub(r"^>.*错题清单.*$", "", text, flags=re.M)
    text = re.sub(r"^.*错题清单:start.*$\n?", "", text, flags=re.M)

    lines = text.split("\n")

    # 整节去掉：个人表现总表 + 以本人作答行为为对象的卡片
    # （索引文件除外：它只是目录，条目另由索引清理处理）
    titles = list(KB_PRIVATE_SECTIONS) + list(KB_PERSONAL_CARDS)
    if not is_index:
        titles += [v for v in vols]
    lines, dropped = _drop_sections(lines, tuple(titles))

    # 字段块去掉（「我的表现」「对策」等）
    lines = _drop_field_blocks(lines, KB_PRIVATE_FIELDS)

    # 例题层：逐题复述本人作答的例题
    lines = _strip_examples(lines, vols)

    # 技巧卡：来源卷次字段与汇总表里引用带作答的卷的行
    if is_tech:
        lines = _strip_tech_sources(lines, vols)
        keep = []
        for line in lines:
            if line.strip().startswith("|") and any(v in line for v in vols):
                continue
            keep.append(line)
        lines = keep

    # 「现象」字段里对本人卷面的观测
    keep = []
    for line in lines:
        label = _field_label(line)
        if label and label.startswith("现象") and any(m in line for m in PERSONAL_OBSERVE):
            continue
        keep.append(line)
    lines = keep

    # 块级：哪几题错在哪（归因枚举 + 题号）→ 整块去掉
    lines = _drop_personal_blocks(lines)

    # 标题里的个人学情括注
    lines = [_strip_heading_private_paren(l) for l in lines]

    # 常见坑里引用本人卷面的括注
    lines = [_strip_personal_paren(l) if "**常见坑**" in l else l for l in lines]

    # 高频错题行：列出的是本人做错的题号
    keep = []
    for line in lines:
        cells = line.split("|")
        if len(cells) > 1 and cells[1].strip() == "高频错题":
            continue
        keep.append(line)
    lines = keep

    # 含真实学情统计的数据行（字段行 / 表格行）
    keep = []
    for line in lines:
        if _is_data_line(line) and any(mark in line for mark in PRIVATE_ROW_MARKERS):
            continue
        keep.append(line)
    lines = keep

    # 错题索引里手写的错题明细表（每行 = 卷次|题号|考点|归因|订正|链接）整行去掉
    lines = [l for l in lines if not RE_WRONG_TABLE_ROW.match(l)]

    # 脱敏后变空的章节
    lines = _drop_empty_sections(lines)

    # 索引文件：指向已删章节的条目
    if is_index:
        cores = list(KB_PRIVATE_SECTIONS) + list(KB_PERSONAL_CARDS)
        cores += [_heading_core(_heading_text(h)) for h in dropped]
        lines = _strip_index_refs(lines, cores)

    return "\n".join(lines)


# ---------------------------------------------------------------- 调度

def find_private_volumes(src_root):
    """找出带作答的卷（题卡里有 attribution / corrected 字段的卷）"""
    vols = set()
    for subj in SUBJECTS:
        q = src_root / subj / "题库"
        if not q.is_dir():
            continue
        for md in q.rglob("*.md"):
            text = md.read_text(encoding="utf-8-sig")
            parts = text.split("---", 2)
            fm = parts[1] if len(parts) > 2 else ""
            for line in fm.split("\n"):
                s = line.strip()
                if s.startswith("attribution:") or s.startswith("corrected:"):
                    vols.add(md.parent.name)
                    break
    return vols


def load_private_volumes(root):
    """发布仓库自带 .publish/private-volumes.txt（题卡已脱敏，自动识别不出来）"""
    vols = set()
    # 发布仓库里 content/ 的上级目录才有 .publish/private-volumes.txt
    for base in (root, root.parent):
        f = base / ".publish" / "private-volumes.txt"
        if f.is_file():
            for line in f.read_text(encoding="utf-8").split("\n"):
                s = line.strip()
                if s:
                    vols.add(s)
    vols |= find_private_volumes(root)
    return vols


def sanitize(text, is_question, vols, is_tech=False, is_index=False):
    if is_question:
        return strip_question(text)
    return strip_kb(text, vols, is_tech, is_index)


def _sanitize_file(text, rel_parts, name, vols):
    is_q = ("题库" in rel_parts)
    return sanitize(text, is_q, vols, name == "答题技巧卡.md", name == "00-索引.md")


def copy_md(src_root, dst_root):
    vols = find_private_volumes(src_root)
    if vols:
        print("带作答的卷（其个人表现不外发）：", sorted(vols))
    n = 0
    for subj in SUBJECTS:
        for sub in ("知识库", "题库"):
            src = src_root / subj / sub
            if not src.is_dir():
                continue
            for md in sorted(src.rglob("*.md")):
                rel = md.relative_to(src_root)
                dst = dst_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                text = md.read_text(encoding="utf-8-sig")
                out = _sanitize_file(text, rel.parts, md.name, vols)
                dst.write_text(out, encoding="utf-8", newline="\n")
                n += 1
    return n


def check_content(root, vols):
    """幂等校验：目录里的 md 再脱敏一次若还有变化 → 说明还残留个人痕迹"""
    bad = []
    for subj in SUBJECTS:
        for sub in ("知识库", "题库"):
            src = root / subj / sub
            if not src.is_dir():
                continue
            for md in sorted(src.rglob("*.md")):
                rel = md.relative_to(root)
                text = md.read_text(encoding="utf-8-sig")
                out = _sanitize_file(text, rel.parts, md.name, vols)
                if out != text:
                    bad.append(str(rel))
    return bad


def main():
    ap = argparse.ArgumentParser(description="同步 Study 的 md 到发布仓库（同步时脱敏）")
    ap.add_argument("--repo", help="发布仓库本地路径")
    ap.add_argument("--src", default=str(ROOT), help="Study 根目录")
    ap.add_argument("--check", action="store_true",
                    help="只校验：目录里若还有会被脱敏的内容即退出码 1")
    args = ap.parse_args()
    if args.check:
        root = Path(args.src).resolve()
        vols = load_private_volumes(root)
        bad = check_content(root, vols)
        if bad:
            print("PRIVACY CHECK FAILED：下列文件仍含个人作答痕迹")
            for p in bad:
                print("  -", p)
            sys.exit(1)
        print("privacy check passed：目录内无个人作答痕迹")
        return
    if not args.repo:
        ap.error("--repo 必填")
    repo = Path(args.repo).resolve()
    content = repo / "content"
    content.mkdir(parents=True, exist_ok=True)
    n = copy_md(Path(args.src).resolve(), content)
    print("copied md files (已脱敏):", n)
    print("into:", content)


if __name__ == "__main__":
    main()