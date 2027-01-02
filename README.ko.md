# JLaw-CiteGraph 🇯🇵⚖️

[English](README.md) · [日本語](README.ja.md) · **한국어** · [简体中文](README.zh-CN.md)

![code: Apache-2.0](https://img.shields.io/badge/code-Apache--2.0-blue) ![data: CC BY 4.0](https://img.shields.io/badge/data-CC--BY--4.0-green) ![deterministic](https://img.shields.io/badge/pipeline-deterministic%20·%20no%20LLM-brightgreen) ![version](https://img.shields.io/badge/release-v2.14.0-informative) [![PyPI](https://img.shields.io/pypi/v/jlawcite)](https://pypi.org/project/jlawcite/) [![Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97-dataset-yellow)](https://huggingface.co/datasets/yabooung/jp-law-citation-graph)

**일본 법령의 인용 관계를 결정론적으로 해석한 공개 인용 그래프이자 검색 인덱스입니다.**

일본 정부 공식 [e-Gov](https://laws.e-gov.go.jp/) 법령 XML에서 현행 법령 전체를 조·항·호 단위까지 파싱하고,
본문 속 인용을 실제로 가리키는 조문에 연결했습니다(같은 법령 안 <!--v:res.internal-->97.5%<!--/v-->, 다른 법령 <!--v:res.external-->93.7%<!--/v-->. 연결하지 못한 인용도 까닭과 함께 목록으로 공개합니다). 데이터 파일, 단일 파일 탐색기, 임베딩 없이 동작하는
검색 CLI `jlawcite`, LLM용 MCP 서버를 함께 제공합니다.

[![JLaw-CiteGraph 탐색기](assets/explorer-screenshot.png)](explorer.html)

<sub>[`explorer.html`](explorer.html): 법령을 고르면 그 법령이 인용하는 법령(녹색)과 그 법령을 인용하는 법령(노랑)이 보입니다.</sub>

## 브라우저에서 글 속 인용 확인하기

[![条文引用チェック: 인용을 지금 법령에 없음, 앞으로 바뀜, 지금 법령에 있음, 확인하지 않음으로 나눈 화면](assets/check-result.png)](https://yabooung.github.io/jp-law-citation-graph/check/)

**[条文引用チェック](https://yabooung.github.io/jp-law-citation-graph/check/)**(일본어 페이지)는 붙여 넣은 글이 인용한 일본 국가 법령의 조·항·호를 하나씩 확인합니다.
지금 법령에 있는지, 이미 공포된 개정으로 없어지거나 번호가 바뀌거나 문장이 바뀌는지 알 수 있습니다.
설치도 등록도 필요 없고, 붙여 넣은 글은 브라우저 안에서만 처리하며 어디에도 보내지 않습니다.

- **글을 내기 전에:** 계약서, 사내 규정, 매뉴얼, 교재, 기사의 인용을 다시 봅니다
- **오래된 문서를 다시 쓸 때:** 지금은 없는 번호를 찾습니다
- **법 개정에 대비해:** 시행되기 전에 영향을 받는 인용을 압니다
- **다른 사람이나 AI가 쓴 글을 받았을 때:** 나오는 조문 번호가 실제로 있는지 봅니다
- **어떤 조문 하나에 대해:** 그 조문을 인용하는 법령을 목록으로 봅니다

공개 문서 32개(법령 이름이 있는 인용 2,099건)로 시험하니 18건이 "지금 법령에 없음"으로 나왔습니다. 9건은 옛 번호이거나 번호를 잘못 쓴 것,
8건은 신구대조표의 "개정 전" 칸처럼 옛 번호인 줄 알고 인용한 것, 1건은 PDF에서 글자를 잘못 꺼낸 것이었습니다(원문 대조는 AI가 했고 법률 전문가의 확인은 받지 않았습니다).
그러니 "없음"은 잘못이라는 판정이 아니라 다시 볼 곳이라는 표시로 봐 주십시오. 인용한 내용이 맞는지는 판정하지 않으며,
부칙·조례·고시·통달·판례 인용은 확인하지 않습니다. 법률 자문이 아닙니다.

## 한눈에 보기 (e-Gov <!--v:snapshot-->2027-01-01<!--/v--> 스냅샷)

| | |
|---|---|
| **법령** | <!--v:laws-->9,006<!--/v-->개 (<!--v:as_of-->2027-01-02<!--/v--> 기준 시행 중인 버전) + **시행 예정 개정 <!--v:pending-->1,375<!--/v-->건** (시행일·개정법령) |
| **그래프** | 노드 <!--v:nodes_man_ko-->190만<!--/v--> (조·항·호·附則·별표) · 인용 엣지 <!--v:cites_man_ko-->202만<!--/v--> · 위임(政令で定める) <!--v:delegates-->68,335<!--/v--> · 별표/様式 참조 <!--v:attachment_refs-->64,259<!--/v--> |
| **법령 간 네트워크** | 법령 쌍 <!--v:pairs-->82,700<!--/v--> · 조 단위 법령 간 링크 <!--v:article_links-->612,110<!--/v--> |
| **인용 해석률** | 같은 법령 안 <!--v:res.internal-->97.5%<!--/v--> · 다른 법령 <!--v:res.external-->93.7%<!--/v--> · 前条·同項 같은 지시어 <!--v:res.referential-->95.4%<!--/v--> |
| **정확도** | 99.0% (95% 구간 97.1–99.7. confidence 0.7 이상 엣지에서 무작위로 뽑은 300개 중 297개이고, 이런 엣지가 전체 인용 엣지의 97.7%입니다). AI 모델 셋이 그래프의 답을 보지 않고 읽은 값이며 **사람 전문가의 검증이 아닙니다**(아래 참고) |
| **재현율** | 97.9% (95% 구간 96.2–99.3). 무작위 본문에서 대상이 그래프에 있는 인용 537개 중 524개를 바른 조항에 이었습니다(같은 판독) |
| **검색** | `jlawcite get 民法第七百九条` · BM25 검색 · 실제 세무 질문 <!--v:queries-->1,186<!--/v-->건에서 인용 그래프를 쓰면 Recall@10이 <!--v:ret.bm25.r10-->0.31<!--/v--> → <!--v:ret.bm25+graph.r10-->0.51<!--/v--> |
| **방법** | 100% 결정론적 (규칙 + 사전 + 문서 내 문맥). LLM 없음. e-Gov 일괄 다운로드에서 그대로 재현 |
| **갱신** | 매월 e-Gov에서 다시 빌드. 스냅샷마다 Hugging Face에 태그 (`jlawcite download --list`, `--snapshot YYYY-MM-DD`로 고정) |

## 누가 쓰나요?

| 이런 분이라면 | 이렇게 씁니다 |
|---|---|
| **법률 NLP 연구자** | 조문 검색·RAG에 인용 이웃을 더합니다(효과는 아래 검색 벤치마크). 결정론적 해석기를 다른 말뭉치에 쓸 수도 있습니다 |
| **법률 테크 개발자** | "X를 인용하는 법령은?"(個人情報保護法을 인용하는 법령 **<!--v:cited_by:個人情報の保護に関する法律-->140<!--/v-->**개), "언제 무엇이 바뀌나?"(`pending_versions.csv`)에 답합니다 |
| **네트워크·비교법 연구자** | 허브 법령(地方自治法을 인용하는 법령 <!--v:cited_by:地方自治法-->1,293<!--/v-->개), 위임 사슬, 의존 군집을 살펴봅니다 |
| **LLM 법률 도우미 개발자** | MCP 서버로 인용을 결정론적으로 찾아 줍니다: `会社法第737条` → 그 조문 본문 |

## 빠른 시작
```bash
pip install jlawcite                                 # PyPI에서 CLI·라이브러리 설치
jlawcite download                                    # 미리 빌드한 검색 DB (다운로드 약 126MB, 풀기 약 1분)
jlawcite get 民法第七百九条

# 그래프를 직접 다시 빌드하려면:
git clone https://github.com/yabooung/jp-law-citation-graph && cd jp-law-citation-graph
pip install -e .                                     # Python 3.11+

jlawcite fetch                                       # e-Gov 일괄 XML (약 320MB)
jlawcite build --input data/raw/law_xml \
    --csv data/raw/law_xml/all_law_list.csv --output data/parsed      # 약 20분, 결정론적
jlawcite validate --data data/parsed                 # 무결성 검사 11개
jlawcite index                                       # 검색 인덱스 (약 2분, 2.8GB)

jlawcite get 民法第七百九条                           # 労働基準法20条1項, 激甚法第三条 형식도 가능
jlawcite search 解雇 予告                             # 단어 검색(BM25)
jlawcite search --nl "通勤手当の非課税限度額は月額か日割額か"  # 질문 문장(일본어): BM25 + 인용 그래프
jlawcite refs 労働基準法第二十条                       # 인용하는 조문 / 인용되는 조문
jlawcite pending --until 20261231                    # 시행 예정 개정
jlawcite pending-breaks --until 20271231             # 그 개정으로 끊길 인용
```

## 데이터 (`/data`)
| 파일 | 내용 |
|---|---|
| `laws.csv` | v1 열 + `enforcement_date, next_enforcement_date, pending_versions` |
| `cites_law_to_law.csv` | 법령 → 법령 집계 (v1 열 그대로) |
| `cites_edges.jsonl.gz` ¹ | 법령 이름으로 가리킨 인용 전체. v1 필드 + `src_node`, `tgt_node`, `fallback_level` |
| `cites_all_edges.jsonl.gz` ¹ | 그래프의 모든 엣지 (같은 법령 안·前条/同項·위임·별표 참조·개정) |
| `unresolved_citations.jsonl.gz` ¹ | 연결하지 못한 인용 <!--v:un.total-->186,729<!--/v-->건: 인용한 말, 앞뒤 글, 까닭 ([칸 설명, 영어](DATA_CARD.md#unresolved_citationsjsonlgz--citations-without-an-edge)) |
| `unresolved_stats.json` | 그 집계 |
| `pending_versions.csv` | 시행 예정 개정 (시행일·施行日備考·개정법령·e-Gov URL) |
| `pending_breaks.csv` | 시행 예정 개정이 시행되면 가리키는 조문이 「削除」가 되거나 없어지는 현행 인용과 그 날짜 (아래) |
| `pending_breaks_stats.json` | 그 집계 |
| `release_stats.json` | 이 문서에 나오는 수치 |

¹ [Hugging Face](https://huggingface.co/datasets/yabooung/jp-law-citation-graph)에만 있습니다(데이터셋의 `data/`. 스냅샷마다 태그. `jlawcite download --data DIR`로 이 표의 파일을 모두 받습니다. v2.13.0까지는 연결하지 못한 인용과 `pending_breaks`가 빠집니다). git은 파일의 모든 버전을 보관하고 압축 파일은 바뀐 부분만 저장할 수 없어서, 합쳐 약 48MB인 이 세 파일은 매달 커밋하지 않습니다.

노드 파일(조·항·호 전체와 본문)은 `/data`와 Hugging Face에 없습니다. [v2.0.0 릴리스](https://github.com/yabooung/jp-law-citation-graph/releases/tag/v2.0.0)에 2026-09-27 스냅샷 것이 있고, 지금 스냅샷은 `jlawcite build`(빠른 시작)가 `data/parsed/jp_nodes.jsonl`로 만듭니다.

## 끊길 인용과 원문 오류 후보
**끊길 인용.** `jlawcite pending-breaks`는 시행 예정 개정이 시행되면 가리키는 조문이 「削除」가 되거나 없어지는 현행 인용을 그 날짜와 함께 보여 줍니다. 인용하는 법령이 자기 시행 예정 개정으로 그날까지 고치는 인용은 뺍니다. e-Gov <!--v:pb.snapshot-->2027-01-01<!--/v--> 묶음에서 <!--v:pb.citing_laws-->252<!--/v-->개 법령이 개정되는 <!--v:pb.target_laws-->68<!--/v-->개 법령을 가리키는 **<!--v:pb.open-->1,144<!--/v-->곳**입니다(인용하는 쪽이 이미 고치는 <!--v:pb.amended-->1,235<!--/v-->곳을 뺀 수). 무작위로 고른 20곳은 모두 공개 데이터 기준으로 실제로 끊기는 인용이었습니다(한 사람이 확인, 블라인드 아님). 오류 목록이 아니라 지켜볼 목록입니다. 정령·성령은 그날 전에 고쳐질 수 있습니다. 로컬 빌드(빠른 시작)와 그 빌드에 쓴 e-Gov XML이 있어야 합니다.

**원문 오류 후보.** [`errata/`](errata/README.md)(영어·일본어)는 현행 e-Gov 본문에서 이미 「削除」인 조문을 가리키는 인용 목록입니다. confirmed <!--v:se.confirmed-->4<!--/v-->건(두 번 읽고, 삭제한 개정법의 부칙에 옛 조문을 살려 두는 규정이 없음을 확인), probable <!--v:se.probable-->45<!--/v-->건, 까닭을 붙인 excluded <!--v:se.excluded-->12<!--/v-->건(대부분 우리 해석기의 오류)입니다. JSON과 CSV로 제공합니다. 실린 인용이 일부러 남긴 것일 수 있으며, 법률 자문이 아닙니다.

## MCP 서버
Claude Code에서는 한 줄로 추가합니다([uv](https://docs.astral.sh/uv/) 필요, 데이터는 처음 실행할 때 자동으로 받고, 하루 한 번 새 스냅샷을 확인해 다음 실행부터 씀):
```bash
claude mcp add jlawcite -- uvx --from "jlawcite[mcp]" jlawcite mcp
```
도구: `resolve_citation`, `what_cites`, `what_law_cites`, `citation_path`, `get_law`,
`get_provision`(인용 문자열 → 조문 본문), `search_statutes`, `pending_amendments`. 자세한 사용법은 [`mcp/README.md`](mcp/README.md)에 있습니다.

## 검색 벤치마크
국세청 「質疑応答事例」 <!--v:queries-->1,186<!--/v-->건을 씁니다. 모두 답변이 근거 조문을 밝힌 사례입니다. 질문문을 질의로 쓰고, 조 단위로 채점합니다.

| method | R@1 | R@5 | R@10 | R@20 | R@50 | MRR@50 | s/query |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 (character-trigram OR) | <!--v:ret.bm25.recall@1-->0.101<!--/v--> | <!--v:ret.bm25.recall@5-->0.234<!--/v--> | <!--v:ret.bm25.recall@10-->0.311<!--/v--> | <!--v:ret.bm25.recall@20-->0.390<!--/v--> | <!--v:ret.bm25.recall@50-->0.502<!--/v--> | <!--v:ret.bm25.mrr@50-->0.169<!--/v--> | <!--v:ret.bm25.s-->0.09<!--/v--> |
| BM25 + 1-hop citation graph | **<!--v:ret.bm25+graph.recall@1-->0.279<!--/v-->** | **<!--v:ret.bm25+graph.recall@5-->0.433<!--/v-->** | **<!--v:ret.bm25+graph.recall@10-->0.505<!--/v-->** | **<!--v:ret.bm25+graph.recall@20-->0.559<!--/v-->** | **<!--v:ret.bm25+graph.recall@50-->0.611<!--/v-->** | **<!--v:ret.bm25+graph.mrr@50-->0.351<!--/v-->** | <!--v:ret.bm25+graph.s-->0.21<!--/v--> |

<sub><!--v:queries-->1,186<!--/v--> queries (NTA collected 2026-09-29) · e-Gov snapshot <!--v:snapshot-->2027-01-01<!--/v--> · `eval/v2/nta_retrieval_results.json`</sub>

1단계 확장은 상위 검색 결과가 인용하는 조문에 점수를 나눠 줍니다. 施行令 항이 검색되면 그 항이 인용한
모법 조문도 함께 올라옵니다. v2.13.0부터는 `jlawcite search --nl`과 MCP `search_statutes(natural=true)`도 둘째 줄의
순위를 돌려줍니다(그전에는 BM25만 썼습니다). 두 방법 모두 임베딩을 쓰지 않는 기준선입니다.

## 품질과 한계
- 본문 없는 법령은 0개입니다. 무결성 검사 11개를 모두 통과했고, 같은 입력이면 같은 출력이 나옵니다.
- 해석률의 분모에서는 대상 본문이 코퍼스에 없는 인용(개정 전 법령, 개정법, 개정법 附則 안의 인용)을 뺐습니다. 빌드하면 이 인용들을 `data/parsed/jp_cites_stats.json`에 따로 집계합니다.
- **정확도는 99.0%입니다**(confidence 0.7 이상 엣지에서 무작위로 뽑은 300개 중 297개, 95% 구간 97.1–99.7). AI 모델 셋(Claude)이 그래프의 답을 보지 않고 원문을 읽었고, 둘 이상이 같은 답을 정답으로 삼았습니다. **사람 전문가가 검증한 것은 아니며**, 판독한 모델은 규칙 작성을 도운 AI와 같은 계열입니다. 문제와 모든 답, 이 수치를 다시 세는 스크립트를 [`eval/blind`](eval/blind/README.md)(영어)에 공개했습니다.
- **재현율은 97.9%입니다**(96.2–99.3). 무작위로 뽑은 본문 조각 220개에서 대상이 그래프에 있는 인용 537개 중 524개를 바른 조항에 이었습니다. v2.11.0부터는 조 없이 적은 「第N項」「第N号」와 표·별표·읽어바꾸기 인용문 안의 인용도 잇습니다. 이것들이 빠져 있던 v2.10.0까지는 87%였습니다.
- **엣지가 없는 인용**은 대부분 그래프에 없는 것을 가리킵니다. 이미 없어진 조, 개정법과 폐지 법령, 조약, 告示입니다. 원문을 보고 이을 수 있었던 것은 추정 9.2%(95% 구간 6.1–12.4)입니다.
- **신뢰도가 낮은 엣지.** `confidence >= 0.7`로 거르면 덜 정확한 갈래가 빠집니다. 개정법 附則 안에서 누구의 조인지 글귀로 가려지지 않는 「第N条」(`amend_suppl`, 0.4, 표본 30개 중 19개 맞음), 읽어바꾸기 인용문을 바탕 조항에서 찾아 이은 것(`as_quoted`, 0.65, 60개 중 54개), 조 없이 쓴 旧法·新法(0.65, 60개 중 56개), 그래프의 다른 곳을 근거로 마지막에 이은 것(`LEFTOVER`, 0.65 이하, 200개 중 182개)입니다. 개정 전 조문을 가리키는 인용(「旧○○法第N条」)은 현행 조문에 잇고 `version: "pre_amendment"`를 붙이며 confidence는 0.7 이하입니다. 자세한 내용은 [docs/METHODOLOGY.md](docs/METHODOLOGY.md)와 [docs/ko/DATASET.md](docs/ko/DATASET.md)에 있습니다.
- 범위는 현행 국가 법령뿐입니다. 판례·통달·조례, 폐지 법령과 개정법의 본문은 들어 있지 않습니다. イ·ロ·ハ 세목은 호 본문에 합쳐져 있습니다.

## v1에서 v2로

| | v1.0 (2026-06) | **v2 (현재)** |
|---|---|---|
| 단위 | 법령 → 법령 (조는 문자열로만) | 조·항·호 노드 (附則·별표 포함) |
| 엣지 | 법령 간 인용 | + 같은 법령 안 인용, 前条/同項/前号, 위임, 별표 참조 |
| 조 단위 법령 간 링크 (중복 제거) | 173,844 | **<!--v:article_links-->612,110<!--/v-->** |
| 법령 쌍 | 55,651 | **<!--v:pairs-->82,700<!--/v-->** |
| 버전 | 법령별 최신 파일 | 기준일에 시행 중인 버전 + 시행 예정 개정 |
| 검색 | 없음 | `jlawcite` CLI (조문 조회·BM25·그래프 탐색) + 검색 벤치마크 |
| 정확도 | 오류 0 / 400 (LLM이 제안한 라벨) | AI 판독 블라인드 측정에서 99.0%, 재현율 97.9%. 잰 결과를 모두 구간과 함께 공개 |

v1은 같은 인용이 *나올 때마다* 한 줄씩 기록해서, 121만 줄 중 서로 다른 링크는 173,844개였습니다.
v2는 (출처, 대상) 쌍을 한 번만 셉니다. 그 뒤의 모든 릴리스는 [CHANGELOG.md](CHANGELOG.md)에 있습니다.

## 상세 문서 (한국어)
[데이터셋 카드](docs/ko/DATASET.md) · [스키마·해석 규칙](docs/ko/GRAPH_SCHEMA.md) · [검색 도구](docs/ko/SEARCH.md) · [개선 핸드북](docs/ko/IMPROVING_THE_GRAPH.md)

## 기여
이슈와 PR을 환영합니다: [CONTRIBUTING.md](CONTRIBUTING.md). 가장 도움이 되는 기여는 블라인드 주석 라운드(`eval/`)입니다. 지금의 예비 정확도를 검증된 수치로 바꿀 수 있습니다.

## 라이선스·인용
코드는 Apache-2.0, 데이터는 CC BY 4.0입니다. 출처는 e-Gov 법령 데이터이고, `eval/v2/nta_gold.jsonl`은 국세청 홈페이지 자료를 가공한 것입니다.
법률 자문이 아닙니다. 법적 판단에는 e-Gov·官報 원문을 확인하세요. 인용 형식은 [README.md](README.md#citation)의 BibTeX를 쓰면 됩니다.
