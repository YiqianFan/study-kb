# 学习知识库（study-kb）

本仓库是 **Study 学习工作空间**知识库与题库的只读发布镜像，用于在浏览器里
通读、检索每个知识点与题目卡片。

## 内容

| 目录 | 内容 |
|------|------|
| `content/<学科>/知识库/` | 跨卷累积的知识卡片：规律库、答题技巧卡、错题索引、字词积累 |
| `content/<学科>/题库/` | 逐题卡片：题干、答案、考点、所属情景 |

## 隐私

仓库为**公开**。同步进仓库前已做过脱敏，个人作答痕迹不会出现在本仓库：

- 题卡的个人作答段落整段删除；
- 题卡 frontmatter 里的 `attribution`、`corrected` 两个字段删除；
- 知识库卡片里的个人表现、对策类字段块删除；
- 错题索引里由脚本生成的清单区与个人归类明细表删除。

CI 在构建前还会再跑一遍隐私闸门，产物中检出个人痕迹即让构建失败、不发布。

## 构建

`.github/workflows/pages.yml` 在 push 到 `main` 后自动：

1. `tools/kb_extract.py --root content --out build --strip-answers` 解析并脱敏；
2. `tools/build_viewer.py` 生成 `site/index.html` + `site/kb-data.json`；
3. 隐私闸门检查；
4. 部署到 GitHub Pages。

页面本身不内嵌数据，运行时读取同目录的 `kb-data.json`。

## 许可

内容为个人学习笔记，仅供本人复习使用。
