# JLaw-CiteGraph 🇯🇵⚖️

[English](README.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **简体中文**

![code: Apache-2.0](https://img.shields.io/badge/code-Apache--2.0-blue) ![data: CC BY 4.0](https://img.shields.io/badge/data-CC--BY--4.0-green) ![deterministic](https://img.shields.io/badge/pipeline-deterministic%20·%20no%20LLM-brightgreen) ![version](https://img.shields.io/badge/release-v2.14.0-informative) [![PyPI](https://img.shields.io/pypi/v/jlawcite)](https://pypi.org/project/jlawcite/) [![Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97-dataset-yellow)](https://huggingface.co/datasets/yabooung/jp-law-citation-graph)

**开放的日本法令引用图谱与检索索引，引用关系全部以确定性方法解析。**

本项目把日本政府官方 [e-Gov](https://laws.e-gov.go.jp/) 法令 XML 中的全部现行法令解析到条、项、号，并将正文中的引用对应到它实际指向的条文（同一法令内 <!--v:res.internal-->97.5%<!--/v-->，跨法令 <!--v:res.external-->93.7%<!--/v-->；未能解析的引用也以列表形式公开，并注明原因）。
项目提供数据文件、单文件浏览器、无需向量嵌入的检索命令行工具 `jlawcite`，以及面向 LLM 的 MCP 服务器。

> **用语说明**：本文沿用日本法的称呼。日本法的「条・項・号」分别相当于中国法的「条、款、项」，因此下文的「项」对应中国法的「款」，「号」对应中国法的「项」。

[![JLaw-CiteGraph 交互式浏览器](assets/explorer-screenshot.png)](explorer.html)

<sub>[`explorer.html`](explorer.html)：选择一部法令，即可查看它引用的法令（绿色）和引用它的法令（黄色）。</sub>

## 在浏览器中检查文档里的引用

[![条文引用チェック：把引用分为现行法令中不存在、即将变动、现行法令中存在、未检查四类](assets/check-result.png)](https://yabooung.github.io/jp-law-citation-graph/check/)

**[条文引用チェック](https://yabooung.github.io/jp-law-citation-graph/check/)**（日文页面）会逐一检查你粘贴的文本所引用的日本国家法令的条、项、号：
它在现行法令中是否存在，是否会因已公布但尚未施行的修正而被删除、改变编号或改变内容。
无需安装，也无需注册；文本只在浏览器内处理，不会发送到任何地方。

- **发布或签署之前：** 复查合同、公司规章、手册、教材、文章中的引用
- **沿用旧文档时：** 找出现在已不存在的编号
- **法令修正施行之前：** 了解哪些引用会受影响
- **收到他人或 AI 写的文本时：** 确认其中的条文编号是否真实存在
- **针对某一条文：** 列出引用它的法令

我们用 32 份公开文档（写明法令名称的引用共 2,099 处）做了测试，其中 18 处显示为“现行法令中不存在”：9 处是过时或写错的编号，
8 处是有意引用旧编号（例如新旧对照表的“修正前”一栏），1 处是 PDF 文字提取错误（与原文的比对由 AI 完成，未经法律专家确认）。
因此，请把结果当作需要复查的位置，而不是错误的判定。本页面不判断引用内容是否恰当，也不检查对附则、地方条例、告示、通达和判例的引用。它不构成法律意见。

## 概览（e-Gov <!--v:snapshot-->2027-01-01<!--/v--> 快照）

| | |
|---|---|
| **法令** | <!--v:laws-->9,006<!--/v--> 部（<!--v:as_of-->2027-01-02<!--/v--> 当日施行中的版本），另有 **<!--v:pending-->1,375<!--/v--> 项待施行的修正**（含施行日和修正法令） |
| **图谱** | <!--v:nodes_man-->190万<!--/v-->个节点（条、项、号、附则、附表）· <!--v:cites_man-->202万<!--/v-->条引用边 · <!--v:delegates-->68,335<!--/v--> 条委任边（政令で定める）· <!--v:attachment_refs-->64,259<!--/v--> 条附表/样式（別表/様式）引用 |
| **法令间网络** | <!--v:pairs-->82,700<!--/v--> 个法令对 · <!--v:article_links-->612,110<!--/v--> 条条文级的跨法令链接 |
| **引用解析率** | 同一法令内 <!--v:res.internal-->97.5%<!--/v--> · 跨法令 <!--v:res.external-->93.7%<!--/v--> · 前条、同項 等指代 <!--v:res.referential-->95.4%<!--/v--> |
| **精确率** | 99.0%（95% 区间 97.1–99.7；从 confidence ≥ 0.7 的边中随机抽取 300 条，297 条正确，这类边占全部引用边的 97.7%）。由三个 AI 模型在看不到图谱答案的情况下判读，**并非人类专家验证**（见下文） |
| **召回率** | 97.9%（95% 区间 96.2–99.3）：随机抽取的正文中，所指对象存在于图谱的 537 处引用有 524 处连到了正确的条款（同一批判读） |
| **检索** | `jlawcite get 民法第七百九条` · BM25 检索 · 在 <!--v:queries-->1,186<!--/v--> 个真实税务问题上，加入引用图谱后 Recall@10 从 <!--v:ret.bm25.r10-->0.31<!--/v--> 提高到 <!--v:ret.bm25+graph.r10-->0.51<!--/v--> |
| **方法** | 100% 确定性（规则 + 词典 + 文档内上下文），不使用 LLM，可从 e-Gov 公开的批量下载数据复现 |
| **更新** | 每月从 e-Gov 重新构建，每个快照都在 Hugging Face 上打标签（`jlawcite download --list` 查看，`--snapshot YYYY-MM-DD` 固定版本） |

## 适合谁使用？

| 如果你是…… | 可以这样用 |
|---|---|
| **法律 NLP 研究者** | 在法条检索、RAG 中加入引用邻居（效果见下文的检索基准），或把确定性解析器用于自己的语料 |
| **法律科技开发者** | 回答“哪些法令引用了 X？”（引用 個人情報保護法 的法令有 **<!--v:cited_by:個人情報の保護に関する法律-->140<!--/v-->** 部）和“什么时候会改什么？”（`pending_versions.csv`） |
| **网络分析、比较法研究者** | 研究枢纽法令（引用 地方自治法 的法令有 <!--v:cited_by:地方自治法-->1,293<!--/v--> 部）、委任链条和依赖群落 |
| **LLM 法律助手开发者** | 通过 MCP 服务器以确定性方式把引用落实到条文：`会社法第737条` → 该条正文 |

## 快速开始
```bash
pip install jlawcite                                 # 从 PyPI 安装命令行工具和库
jlawcite download                                    # 预构建的检索数据库（下载约 126 MB，解包约 1 分钟）
jlawcite get 民法第七百九条

# 如需自行重建图谱：
git clone https://github.com/yabooung/jp-law-citation-graph && cd jp-law-citation-graph
pip install -e .                                     # Python 3.11+

jlawcite fetch                                       # e-Gov 批量 XML（约 320 MB）
jlawcite build --input data/raw/law_xml \
    --csv data/raw/law_xml/all_law_list.csv --output data/parsed      # 约 20 分钟，确定性
jlawcite validate --data data/parsed                 # 11 项完整性检查
jlawcite index                                       # 检索索引（约 2 分钟，2.8 GB）

jlawcite get 民法第七百九条                           # 也可写作 労働基準法20条1項、激甚法第三条 等
jlawcite search 解雇 予告                             # 关键词检索（BM25）
jlawcite search --nl "通勤手当の非課税限度額は月額か日割額か"  # 日语问句：BM25 + 引用图谱
jlawcite refs 労働基準法第二十条                       # 它引用的条文 / 引用它的条文
jlawcite pending --until 20261231                    # 即将施行的修正
jlawcite pending-breaks --until 20271231             # 因这些修正而失去对象的引用
```

法令名称和检索词请使用日文原文（例如写 `労働基準法`，而不是“劳动基准法”）。

**无法直接访问 huggingface.co 时**，`jlawcite download` 和 MCP 服务器可以改从环境变量 `JLAWCITE_HF_ENDPOINT` 指定的镜像下载：
```bash
export JLAWCITE_HF_ENDPOINT=https://镜像地址            # PowerShell：$env:JLAWCITE_HF_ENDPOINT = "https://镜像地址"
jlawcite download
```

## 数据（`/data`）
| 文件 | 内容 |
|---|---|
| `laws.csv` | v1 的列 + `enforcement_date, next_enforcement_date, pending_versions` |
| `cites_law_to_law.csv` | 法令 → 法令的汇总计数（沿用 v1 的列） |
| `cites_edges.jsonl.gz` ¹ | 所有以法令名称指明对象的引用：v1 字段 + `src_node`, `tgt_node`, `fallback_level` |
| `cites_all_edges.jsonl.gz` ¹ | 图谱的**全部**边（含同一法令内引用、前条/同項、委任、附表引用、修正关系） |
| `unresolved_citations.jsonl.gz` ¹ | 未能建立边的 <!--v:un.total-->186,729<!--/v--> 处引用：引用原文、前后文字及原因（[字段说明，英文](DATA_CARD.md#unresolved_citationsjsonlgz--citations-without-an-edge)） |
| `unresolved_stats.json` | 上述文件的统计 |
| `pending_versions.csv` | 待施行的修正（施行日、施行日備考、修正法令、e-Gov URL） |
| `pending_breaks.csv` | 待施行的修正生效后，所指条文将变为「削除」或不复存在的现行引用及其日期（见下文） |
| `pending_breaks_stats.json` | 上述文件的统计 |
| `release_stats.json` | 本页引用的各项数字 |

¹ 仅在 [Hugging Face](https://huggingface.co/datasets/yabooung/jp-law-citation-graph) 上提供（数据集的 `data/` 目录，每个快照一个标签；`jlawcite download --data DIR` 可下载本表的全部文件；v2.13.0 及更早版本不含未解析引用和 `pending_breaks`）。git 会保存文件的每个版本，而压缩文件无法以差异形式存储，因此这三个文件（合计约 48 MB）不会每月提交到仓库。

节点文件（全部条、项、号及其正文）不在 `/data` 中，也不在 Hugging Face 上。[v2.0.0 发布页](https://github.com/yabooung/jp-law-citation-graph/releases/tag/v2.0.0)提供 2026-09-27 快照的节点文件；当前快照的节点文件可用 `jlawcite build`（见“快速开始”）生成到 `data/parsed/jp_nodes.jsonl`。

## 即将失去对象的引用与官方原文的存疑之处
**即将失去对象的引用。** `jlawcite pending-breaks` 列出这样的现行引用及其日期：待施行的修正生效后，所指条文将变为「削除」或不复存在。如果引用方法令自身的待施行修正会在该日期或之前改好这处引用，则不列入。在 e-Gov <!--v:pb.snapshot-->2027-01-01<!--/v--> 的数据中，共有 <!--v:pb.citing_laws-->252<!--/v--> 部法令中的 **<!--v:pb.open-->1,144<!--/v--> 处引用**指向 <!--v:pb.target_laws-->68<!--/v--> 部将被修正的法令（已排除引用方会自行改好的 <!--v:pb.amended-->1,235<!--/v--> 处）。随机抽查 20 处，依公开数据全部属实（由一人核对，非盲评）。这是一份关注清单，不是错误清单：相关政令、省令仍可能在该日期之前修正。此命令需要本地构建的图谱（见“快速开始”）以及构建所用的 e-Gov XML。

**官方原文的存疑之处。** [`errata/`](errata/README.md)（英文、日文）列出现行 e-Gov 正文中指向已「削除」条文的引用：confirmed <!--v:se.confirmed-->4<!--/v--> 项（通读两遍，并确认删除该条文的修正法附则中没有使其继续有效的规定）、probable <!--v:se.probable-->45<!--/v--> 项，以及附有理由的 excluded <!--v:se.excluded-->12<!--/v--> 项（多为本项目解析器的错误）。提供 JSON 和 CSV。所列引用可能是有意保留的；本清单不构成法律意见。

## 在 LLM 中使用：MCP 服务器
在 Claude Code 中只需一行命令（需要 [uv](https://docs.astral.sh/uv/)；首次启动时自动下载数据，此后每天检查一次新快照，并从下次启动起使用）：
```bash
claude mcp add jlawcite -- uvx --from "jlawcite[mcp]" jlawcite mcp
```
工具：`resolve_citation`、`what_cites`、`what_law_cites`、`citation_path`、`get_law`、
`get_provision`（引用字符串 → 条文正文）、`search_statutes`、`pending_amendments`。详见 [`mcp/README.md`](mcp/README.md)（英文）。

## 检索基准
使用日本国税厅「質疑応答事例」（税务问答案例）<!--v:queries-->1,186<!--/v--> 例，每例的回答都注明了所依据的条文。以问题作为查询，按条计分（`jlawcite eval`）。

| method | R@1 | R@5 | R@10 | R@20 | R@50 | MRR@50 | s/query |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 (character-trigram OR) | <!--v:ret.bm25.recall@1-->0.101<!--/v--> | <!--v:ret.bm25.recall@5-->0.234<!--/v--> | <!--v:ret.bm25.recall@10-->0.311<!--/v--> | <!--v:ret.bm25.recall@20-->0.390<!--/v--> | <!--v:ret.bm25.recall@50-->0.502<!--/v--> | <!--v:ret.bm25.mrr@50-->0.169<!--/v--> | <!--v:ret.bm25.s-->0.09<!--/v--> |
| BM25 + 1-hop citation graph | **<!--v:ret.bm25+graph.recall@1-->0.279<!--/v-->** | **<!--v:ret.bm25+graph.recall@5-->0.433<!--/v-->** | **<!--v:ret.bm25+graph.recall@10-->0.505<!--/v-->** | **<!--v:ret.bm25+graph.recall@20-->0.559<!--/v-->** | **<!--v:ret.bm25+graph.recall@50-->0.611<!--/v-->** | **<!--v:ret.bm25+graph.mrr@50-->0.351<!--/v-->** | <!--v:ret.bm25+graph.s-->0.21<!--/v--> |

<sub><!--v:queries-->1,186<!--/v--> queries (NTA collected 2026-09-29) · e-Gov snapshot <!--v:snapshot-->2027-01-01<!--/v--> · `eval/v2/nta_retrieval_results.json`</sub>

一跳扩展会加入排名靠前的结果所引用的条文：检索到 施行令 的某一项时，它所实施的上位法条文也会随之上升。自 v2.13.0 起，`jlawcite search --nl` 与 MCP 工具 `search_statutes(natural=true)` 返回的就是第二行的排序；此前的版本只用 BM25。两行结果都不使用向量嵌入，可作为稠密检索或混合检索的基线。

## 质量与局限
- 没有缺少正文的法令，11 项完整性检查全部通过，相同输入得到相同输出。
- 解析率的分母不含所指对象不在语料中的引用（修正前的旧法、修正法，以及修正法附则内的引用）。构建时会将其另行统计到 `data/parsed/jp_cites_stats.json`。
- **精确率为 99.0%**（从 confidence ≥ 0.7 的边中随机抽取 300 条，297 条正确，95% 区间 97.1–99.7）。三个 AI 模型（Claude）在看不到图谱答案的情况下阅读原文，以至少两个模型一致的答案为准。**尚未经过人类专家验证**，而且判读模型与协助编写规则的 AI 属于同一系列。全部题目、每个模型的回答以及重新统计这些数字的脚本公开在 [`eval/blind`](eval/blind/README.md)（英文）。
- **召回率为 97.9%**（96.2–99.3）。在随机抽取的 220 段正文中，所指对象存在于图谱的 537 处引用有 524 处连到了正确的条款。自 v2.11.0 起，不带条号的「第N項」「第N号」，以及表格、附表和 読み替え（准用时的字句替换）引文中的引用也会连接；v2.10.0 及之前不含这些引用，召回率为 87%。
- **没有边的引用**大多指向图谱中不存在的内容：已不存在的条文、修正法和已废止法令、条约、告示。其中根据原文本来可以连接的估计占 9.2%（95% 区间 6.1–12.4）。
- **低置信度的边。** 用 `confidence >= 0.7` 过滤，可以去掉不太可靠的几类：修正法附则中措辞无法判定属于哪部法令的「第N条」（`amend_suppl`，0.4，抽样 30 条中 19 条正确）、在原条款中查找 読み替え 引文后连接的边（`as_quoted`，0.65，60 条中 54 条正确）、单独出现的 旧法、新法（0.65，60 条中 56 条正确）、最后根据图谱中其他位置的证据连接的边（`LEFTOVER`，不高于 0.65，200 条中 182 条正确）。指向修正前条文的引用（「旧○○法第N条」）连到现行条文，带有 `version: "pre_amendment"`，confidence 不高于 0.7。详见 [docs/METHODOLOGY.md](docs/METHODOLOGY.md)（英文）。
- 范围仅限现行的国家法令，不含判例、通达（行政机关内部通知）、地方条例，也不含已废止法令和修正法的正文。イ、ロ、ハ 细目并入所属的号。

## 从 v1 到 v2

| | v1.0（2026-06） | **v2（当前）** |
|---|---|---|
| 单位 | 法令 → 法令（条仅为字符串） | 条、项、号节点（含附则和附表） |
| 边 | 跨法令引用 | + 同一法令内引用、前条/同項/前号、委任、附表引用 |
| 条文级跨法令链接（去重） | 173,844 | **<!--v:article_links-->612,110<!--/v-->** |
| 法令对 | 55,651 | **<!--v:pairs-->82,700<!--/v-->** |
| 版本 | 每部法令的最新文件 | 基准日施行中的版本 + 待施行的修正 |
| 检索 | – | `jlawcite` 命令行（条文查询、BM25、图遍历）+ 检索基准 |
| 精确率 | 0 错误 / 400（LLM 建议的标签） | AI 盲评测得 99.0%，召回率 97.9%；每一轮结果都附区间公布 |

v1 对引用的*每次出现*都写一行，因此 121 万行中不同的链接只有 173,844 条；v2 对每个（来源，目标）组合只计一次。此后的各次发布见 [CHANGELOG.md](CHANGELOG.md)。

## 参与贡献
欢迎提交 Issue 和 PR：[CONTRIBUTING.md](CONTRIBUTING.md)。目前最有帮助的贡献是盲评标注（`eval/`），它能把初步的精确率变成经过验证的数字。

## 许可与引用
代码：Apache-2.0。数据：CC BY 4.0（来源：e-Gov 法令数据；`eval/v2/nta_gold.jsonl` 由日本国税厅网站内容加工而成）。详见 [DATA_LICENSE.md](DATA_LICENSE.md)。
本项目不构成法律意见；作法律判断时请核对 e-Gov 或 官報 的原文。引用本项目请使用 [README.md](README.md#citation) 中的 BibTeX。
