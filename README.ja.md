# JLaw-CiteGraph 🇯🇵⚖️

[English](README.md) · **日本語** · [한국어](README.ko.md) · [简体中文](README.zh-CN.md)

![code: Apache-2.0](https://img.shields.io/badge/code-Apache--2.0-blue) ![data: CC BY 4.0](https://img.shields.io/badge/data-CC--BY--4.0-green) ![deterministic](https://img.shields.io/badge/pipeline-deterministic%20·%20no%20LLM-brightgreen) ![version](https://img.shields.io/badge/release-v2.14.0-informative) [![PyPI](https://img.shields.io/pypi/v/jlawcite)](https://pypi.org/project/jlawcite/) [![Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97-dataset-yellow)](https://huggingface.co/datasets/yabooung/jp-law-citation-graph)

**日本の法令の引用関係を決定論的に解決した、オープンな引用グラフと検索インデックス。**

公式 [e-Gov](https://laws.e-gov.go.jp/) の法令XMLから、現行の全法令を条・項・号まで解析し、本文中の
引用を参照先の規定に解決しています（同一法令内 <!--v:res.internal-->97.5%<!--/v-->、他法令 <!--v:res.external-->93.7%<!--/v-->。解決できなかった引用も、理由を付けた一覧として公開しています）。データファイル、単一ファイルのエクスプローラ、埋め込み不要の
検索CLI `jlawcite`、LLM向けのMCPサーバーを同梱しています。

[![JLaw-CiteGraph インタラクティブ・エクスプローラ](assets/explorer-screenshot.png)](explorer.html)

<sub>[`explorer.html`](explorer.html) — 法令を選ぶと、その引用先（緑）と被引用元（黄）が表示されます。</sub>

## 文章の引用をブラウザで確かめる

[![条文引用チェック: 引用を「いまの法令にない」「これからの改正で動く」「いまの法令にある」「確かめていない」に分けた画面](assets/check-result.png)](https://yabooung.github.io/jp-law-citation-graph/check/)

**[条文引用チェック](https://yabooung.github.io/jp-law-citation-graph/check/)** は、貼り付けた文章が引用している国の法令の条・項・号を一つずつ確かめるページです。
いまの法令にあるか、公布済みの改正でなくなる・番号が動く・条文が変わることがないかがわかります。
インストールも登録もいりません。文章はブラウザの中だけで処理し、どこにも送りません。

- **書いたものを出す前に:** 契約書、社内規程、マニュアル、教材、記事の引用を見直す
- **古い文書を使い回すときに:** いまはない番号を見つける
- **法改正に備えて:** 施行される前に、影響を受ける引用を知る
- **人やAIが書いた文章を受け取ったときに:** 出てくる条番号が実際にあるかを見る
- **ある条について:** それを引用している法令を一覧で見る

公開されている32の文書（法令の名前がある引用2,099件）で試したところ、18件が「いまの法令にない」と出ました。9件は古い番号や番号の書き間違い、
8件は新旧対照表の「改正前」の欄のように、古い番号とわかって引用しているもの、1件はPDFの文字の取り出し誤りでした（原文との照合はAIによるもので、法律の専門家の確認は受けていません）。
「ない」と出た箇所は、誤りと決めつけず、見直す場所の目印としてお使いください。引用の内容が正しいかどうかは判定しません。
附則・条例・告示・通達・判例の引用は確かめません。法的助言ではありません。

## 概要（e-Gov <!--v:snapshot-->2027-01-01<!--/v--> スナップショット）

| | |
|---|---|
| **法令** | <!--v:laws-->9,006<!--/v-->（<!--v:as_of-->2027-01-02<!--/v--> 時点で施行中の版）＋ **施行予定の改正 <!--v:pending-->1,375<!--/v-->件**（施行日・改正法令） |
| **グラフ** | <!--v:nodes_man-->190万<!--/v-->ノード（条・項・号・附則・別表）· 引用エッジ <!--v:cites_man-->202万<!--/v--> · 委任（政令で定める）<!--v:delegates-->68,335<!--/v--> · 別表/様式参照 <!--v:attachment_refs-->64,259<!--/v--> |
| **法令間ネットワーク** | 法令ペア <!--v:pairs-->82,700<!--/v--> · 条レベルの法令間リンク <!--v:article_links-->612,110<!--/v--> |
| **引用解決率** | 同一法令内 <!--v:res.internal-->97.5%<!--/v--> · 他法令 <!--v:res.external-->93.7%<!--/v--> · 前条/同項などの指示語 <!--v:res.referential-->95.4%<!--/v--> |
| **精度** | 99.0%（95%区間 97.1–99.7。confidence 0.7以上のエッジから無作為抽出した300件中297件。このエッジは引用エッジ全体の97.7%）。AIモデル3種がグラフの答えを見ずに判読した値で、**人間の専門家による検証ではありません**（下記参照） |
| **再現率** | 97.9%（95%区間 96.2–99.3）。無作為に選んだ本文で、参照先がグラフにある引用537件中524件が正しい条項に結ばれています（同じ判読による） |
| **検索** | `jlawcite get 民法第七百九条` · BM25検索 · 実際の税務質問<!--v:queries-->1,186<!--/v-->件で引用グラフを使うと Recall@10 が <!--v:ret.bm25.r10-->0.31<!--/v--> → <!--v:ret.bm25+graph.r10-->0.51<!--/v--> |
| **手法** | 100%決定論的（規則＋辞書＋文書内文脈）。LLMなし。e-Gov一括ダウンロードから再現可能 |
| **更新** | e-Govから毎月再構築。各スナップショットはHugging Faceにタグ付け（`jlawcite download --list`、`--snapshot YYYY-MM-DD` で固定） |

## 想定する利用者

| 利用者 | 使い方 |
|---|---|
| **法律NLPの研究者** | 条文検索・RAGに引用の近傍を加える（効果は下の検索ベンチマーク）。決定論的なリゾルバを別のコーパスに使うこともできる |
| **リーガルテックの開発者** | 「Xを引用している法令は？」（個人情報保護法を引用する法令は **<!--v:cited_by:個人情報の保護に関する法律-->140<!--/v-->**）、「いつ何が変わる？」（`pending_versions.csv`）に答える |
| **ネットワーク・比較法の研究者** | ハブ（地方自治法を引用する法令は <!--v:cited_by:地方自治法-->1,293<!--/v-->）、委任の連鎖、依存のまとまりを調べる |
| **LLMの法律アシスタントの開発者** | MCPサーバーで引用を決定論的に条文へ結びつける：`会社法第737条` → その条文の本文 |

## クイックスタート
```bash
pip install jlawcite                                 # PyPI から CLI とライブラリ
jlawcite download                                    # 構築済み検索DB（ダウンロード約126MB、展開約1分）
jlawcite get 民法第七百九条

# グラフを再構築する場合:
git clone https://github.com/yabooung/jp-law-citation-graph && cd jp-law-citation-graph
pip install -e .                                     # Python 3.11+

jlawcite fetch                                       # e-Gov 一括XML（約320MB）
jlawcite build --input data/raw/law_xml \
    --csv data/raw/law_xml/all_law_list.csv --output data/parsed      # 約20分・決定論的
jlawcite validate --data data/parsed                 # 整合性チェック11項目
jlawcite index                                       # 検索インデックス（約2分、2.8GB）

jlawcite get 民法第七百九条                           # 労働基準法20条1項、激甚法第三条なども可
jlawcite search 解雇 予告                             # キーワード検索（BM25）
jlawcite search --nl "通勤手当の非課税限度額は月額か日割額か"  # 質問文：BM25＋引用グラフ
jlawcite refs 労働基準法第二十条                       # 引用先・被引用元
jlawcite pending --until 20261231                    # 施行予定の改正
jlawcite pending-breaks --until 20271231             # その改正で切れる引用
```

## データ（`/data`）
| ファイル | 内容 |
|---|---|
| `laws.csv` | v1 の列＋ `enforcement_date, next_enforcement_date, pending_versions` |
| `cites_law_to_law.csv` | 法令→法令の集計（v1 の列） |
| `cites_edges.jsonl.gz` ¹ | 法令名で示された引用すべて。v1 の項目＋ `src_node`, `tgt_node`, `fallback_level` |
| `cites_all_edges.jsonl.gz` ¹ | グラフの全エッジ（同一法令内・前条/同項・委任・別表参照・改正） |
| `unresolved_citations.jsonl.gz` ¹ | エッジを付けられなかった引用 <!--v:un.total-->186,729<!--/v--> 件：引用の文言、前後の文、理由（[項目の説明・英語](DATA_CARD.md#unresolved_citationsjsonlgz--citations-without-an-edge)） |
| `unresolved_stats.json` | その集計 |
| `pending_versions.csv` | 施行予定の改正（施行日・施行日備考・改正法令・e-Gov URL） |
| `pending_breaks.csv` | 施行予定の改正が施行されると引用先が「削除」になる、またはなくなる現行の引用と、その日付（下記） |
| `pending_breaks_stats.json` | その集計 |
| `release_stats.json` | このページの数値 |

¹ [Hugging Face](https://huggingface.co/datasets/yabooung/jp-law-citation-graph) のみ（データセットの `data/`。スナップショットごとにタグ。`jlawcite download --data DIR` でこの表の全ファイルを取得できます。v2.13.0 までは未解決の引用と `pending_breaks` を除く）。git はファイルの全版を保存し、圧縮ファイルは差分で持てないため、この 3 つ（合わせて約 48MB）は毎月はコミットしません。

ノードファイル（条・項・号のすべてと本文）は `/data` にも Hugging Face にもありません。[v2.0.0 リリース](https://github.com/yabooung/jp-law-citation-graph/releases/tag/v2.0.0) に 2026-09-27 スナップショットのものがあり、現在のスナップショットは `jlawcite build`（クイックスタート）が `data/parsed/jp_nodes.jsonl` に出力します。

## 切れる予定の引用と、法令本文の要確認箇所
**切れる予定の引用。** `jlawcite pending-breaks` は、施行予定の改正が施行されると引用先が「削除」になる、またはなくなる現行の引用を、その日付とともに一覧にします。引用する法令自身の施行予定の改正がその日までに引用を直すものは除きます。e-Gov <!--v:pb.snapshot-->2027-01-01<!--/v--> のデータでは、<!--v:pb.citing_laws-->252<!--/v--> 法令から改正される <!--v:pb.target_laws-->68<!--/v--> 法令への **<!--v:pb.open-->1,144<!--/v--> 件** です（引用側で直される <!--v:pb.amended-->1,235<!--/v--> 件を除いた数）。無作為に選んだ20件はすべて公開データ上で実際に切れるものでした（読み手1人、盲検ではない）。誤りの一覧ではなく注意リストです。政省令はその日までに改正されることがあります。ローカルのビルド（クイックスタート）と、その元の e-Gov XML が必要です。

**法令本文の要確認箇所。** [`errata/`](errata/README.ja.md) は、現行の e-Gov 本文のうち、すでに「削除」となった規定を引用している箇所の一覧です。confirmed <!--v:se.confirmed-->4<!--/v--> 件（2回読み、削除した改正法令の附則に効力を残す規定がないことを確認）、probable <!--v:se.probable-->45<!--/v--> 件、理由付きの excluded <!--v:se.excluded-->12<!--/v--> 件（主に当方のリゾルバの誤り）。JSON と CSV、説明は英語と日本語。掲載した引用は意図的な場合があり、法的助言ではありません。

## MCPサーバー
Claude Code なら1行で追加できます（[uv](https://docs.astral.sh/uv/) が必要。データは初回起動時に自動ダウンロードし、新しいスナップショットを1日1回確かめて次の起動から使う）:
```bash
claude mcp add jlawcite -- uvx --from "jlawcite[mcp]" jlawcite mcp
```
ツール：`resolve_citation`、`what_cites`、`what_law_cites`、`citation_path`、`get_law`、
`get_provision`（引用文字列→条文）、`search_statutes`、`pending_amendments`。詳細は [`mcp/README.md`](mcp/README.md)。

## 検索ベンチマーク
国税庁「質疑応答事例」<!--v:queries-->1,186<!--/v-->件（回答が根拠条文を示すもの）について、質問文をクエリとし、条単位で評価します。

| method | R@1 | R@5 | R@10 | R@20 | R@50 | MRR@50 | s/query |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 (character-trigram OR) | <!--v:ret.bm25.recall@1-->0.101<!--/v--> | <!--v:ret.bm25.recall@5-->0.234<!--/v--> | <!--v:ret.bm25.recall@10-->0.311<!--/v--> | <!--v:ret.bm25.recall@20-->0.390<!--/v--> | <!--v:ret.bm25.recall@50-->0.502<!--/v--> | <!--v:ret.bm25.mrr@50-->0.169<!--/v--> | <!--v:ret.bm25.s-->0.09<!--/v--> |
| BM25 + 1-hop citation graph | **<!--v:ret.bm25+graph.recall@1-->0.279<!--/v-->** | **<!--v:ret.bm25+graph.recall@5-->0.433<!--/v-->** | **<!--v:ret.bm25+graph.recall@10-->0.505<!--/v-->** | **<!--v:ret.bm25+graph.recall@20-->0.559<!--/v-->** | **<!--v:ret.bm25+graph.recall@50-->0.611<!--/v-->** | **<!--v:ret.bm25+graph.mrr@50-->0.351<!--/v-->** | <!--v:ret.bm25+graph.s-->0.21<!--/v--> |

<sub><!--v:queries-->1,186<!--/v--> queries (NTA collected 2026-09-29) · e-Gov snapshot <!--v:snapshot-->2027-01-01<!--/v--> · `eval/v2/nta_retrieval_results.json`</sub>

1ホップ展開では、上位の検索結果が引用する条文にスコアを分配します。施行令の項がヒットすると、
それが引用する本法の条も上がってきます。v2.13.0 からは `jlawcite search --nl` と MCP の `search_statutes(natural=true)` も
2行目の順位を返します（それまでは BM25 のみ）。いずれも埋め込みを使わない基準値です。

## 品質と制約
- 本文のない法令は0件、整合性チェック11項目はすべて通過し、同じ入力からは同じ出力になります。
- 解決率の分母からは、コーパス外を参照する引用（改正前の法令、改正法、改正法附則内の引用）を除いています。件数はビルド時に `data/parsed/jp_cites_stats.json` に別途記録されます。
- **精度は99.0%です**（confidence 0.7以上のエッジから無作為抽出した300件中297件、95%区間 97.1–99.7）。AIモデル3種（Claude）がグラフの答えを見ずに原文を読み、2種以上が一致した答えを正解としました。**人間の専門家による検証は受けていません**。判読したモデルは、規則の作成を補助したAIと同じ系列です。問題と全回答、この数値を数え直すスクリプトを [`eval/blind`](eval/blind/README.md)（英語）で公開しています。
- **再現率は97.9%です**（96.2–99.3）。無作為に選んだ本文220か所で、参照先がグラフにある引用537件中524件が正しい条項に結ばれていました。v2.11.0からは、条を伴わない「第N項」「第N号」と、表・別表・読替えの引用文の中の引用も結びます。これらを含まなかったv2.10.0までは87%でした。
- **エッジのない引用**の大半は、グラフにないものを指しています（すでに存在しない条、改正法や廃止法令、条約、告示）。原文から結べたはずのものは、推定で9.2%（95%区間 6.1–12.4）です。
- **信頼度の低いエッジ。** `confidence >= 0.7` で絞ると、精度の低いグループが外れます。改正法附則の中で、どの法令の条か文言では決まらない「第N条」（`amend_suppl`、0.4、標本30件中19件が正しい）、読替えの引用文を元の条項から探して結んだもの（`as_quoted`、0.65、60件中54件）、条を伴わない旧法・新法（0.65、60件中56件）、グラフの他の箇所を根拠に最後に結んだもの（`LEFTOVER`、0.65以下、200件中182件）です。改正前の条文を指す引用（「旧○○法第N条」）は現行の条文に結び、`version: "pre_amendment"` を付け、confidence は0.7以下です。詳細は [docs/METHODOLOGY.md](docs/METHODOLOGY.md)。
- 対象は現行の国の法令のみです。判例・通達・条例・廃止法令や改正法の本文は含みません。イ・ロ・ハの細目は号に含めています。

## v1 から v2 へ

| | v1.0（2026-06） | **v2（現行）** |
|---|---|---|
| 単位 | 法令→法令（条は文字列） | 条・項・号ノード（附則・別表を含む） |
| エッジ | 法令間引用 | ＋同一法令内引用、前条/同項/前号、委任、別表参照 |
| 条レベルの法令間リンク（重複除去） | 173,844 | **<!--v:article_links-->612,110<!--/v-->** |
| 法令ペア | 55,651 | **<!--v:pairs-->82,700<!--/v-->** |
| 版 | 法令ごとの最新ファイル | 基準日に施行中の版＋施行予定の改正 |
| 検索 | – | `jlawcite` CLI（条文参照・BM25・グラフ探索）＋検索ベンチマーク |
| 精度 | 誤り0 / 400（LLM提案ラベル） | AIの判読によるブラインド測定で99.0%、再現率97.9%。測定結果はすべて区間付きで公開 |

v1 は同じ引用の*出現ごと*に1行を書いていたため、121万行のうち異なるリンクは173,844でした。
v2 は（出典, 参照先）の組を1回だけ数えます。以降のすべてのリリースは [CHANGELOG.md](CHANGELOG.md)。

## コントリビュート
Issue・PR を歓迎します：[CONTRIBUTING.md](CONTRIBUTING.md)。最も役に立つのはブラインドのアノテーション（`eval/`）で、暫定の精度を検証済みの数値にできます。

## ライセンス・引用
コード: Apache-2.0。データ: CC BY 4.0（出典：e-Gov法令データ。`eval/v2/nta_gold.jsonl` は国税庁ホームページを加工）。
法的判断には e-Gov・官報の原文を確認してください。引用は [README.md](README.md#citation) の BibTeX をお使いください。
