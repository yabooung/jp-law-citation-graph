"""End-to-end ingest on a two-law mini corpus (an Act and its 施行令).

Covers the v3.2 structure and resolution rules in one place: Article-less
provisions, branch chapters/items, per-block 附則 scopes, kind-aware
attachment ids, defined abbreviations (以下「法」という。), bare/同法 tokens,
enumeration carryover, 同条 antecedents (also when the antecedent's law is
outside the corpus), 前号, pending versions.
"""
import json
import sys

import pytest

from jlawcite.pipeline import ingest_full

ACT_ID = "999AC0000000010"
ORD_ID = "999CO0000000010"
SAMPLE_ID = "999AC0000000020"   # a second Act, named only inside a 読み替え quotation
RULE_ID = "999RJNJ11008000"     # a 人事院規則, cited by number plus parenthesized title

ACT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Law>
  <LawNum>令和二年法律第十号</LawNum>
  <LawBody>
    <LawTitle>テスト法</LawTitle>
    <MainProvision>
      <Chapter Num="1">
        <ChapterTitle>第一章　総則</ChapterTitle>
        <Article Num="1">
          <ArticleTitle>第一条</ArticleTitle>
          <Paragraph Num="1"><ParagraphSentence><Sentence>この法律は、試験を目的とする。</Sentence></ParagraphSentence></Paragraph>
        </Article>
        <Article Num="2">
          <ArticleTitle>第二条</ArticleTitle>
          <Paragraph Num="1">
            <ParagraphSentence><Sentence>第一条及び第三条の規定は、附則第二条の場合に準用する。</Sentence></ParagraphSentence>
            <Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>甲</Sentence></ItemSentence></Item>
            <Item Num="1_2"><ItemTitle>一の二</ItemTitle><ItemSentence><Sentence>乙</Sentence></ItemSentence></Item>
            <Item Num="2"><ItemTitle>二</ItemTitle><ItemSentence><Sentence>前号に掲げるもの</Sentence></ItemSentence></Item>
          </Paragraph>
        </Article>
      </Chapter>
      <Chapter Num="1_2">
        <ChapterTitle>第一章の二　雑則</ChapterTitle>
        <Article Num="3">
          <ArticleTitle>第三条</ArticleTitle>
          <Paragraph Num="1"><ParagraphSentence><Sentence>本文。</Sentence></ParagraphSentence></Paragraph>
          <Paragraph Num="2"><ParagraphSentence><Sentence>前項の規定は、別表第一及び様式第一に掲げる者に適用する。</Sentence></ParagraphSentence></Paragraph>
        </Article>
        <Article Num="7">
          <ArticleTitle>第七条</ArticleTitle>
          <Paragraph Num="1"><ParagraphSentence><Sentence>届出。</Sentence></ParagraphSentence></Paragraph>
        </Article>
        <Article Num="8">
          <ArticleTitle>第八条</ArticleTitle>
          <Paragraph Num="1"><ParagraphSentence><Sentence>削除</Sentence></ParagraphSentence></Paragraph>
        </Article>
      </Chapter>
    </MainProvision>
    <SupplProvision>
      <Article Num="1"><ArticleTitle>第一条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>この法律は、公布の日から施行する。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="2"><ArticleTitle>第二条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>経過措置。</Sentence></ParagraphSentence></Paragraph>
      </Article>
    </SupplProvision>
    <SupplProvision AmendLawNum="令和三年法律第一号" Extract="true">
      <Paragraph Num="1"><ParagraphSentence><Sentence>この法律は、令和三年四月一日から施行する。</Sentence></ParagraphSentence></Paragraph>
    </SupplProvision>
    <SupplProvision Extract="true">
      <Paragraph Num="1"><ParagraphSentence><Sentence>抄録。</Sentence></ParagraphSentence></Paragraph>
    </SupplProvision>
    <AppdxTable><AppdxTableTitle>別表第一（第三条関係）</AppdxTableTitle><Sentence>表</Sentence></AppdxTable>
    <AppdxStyle><AppdxStyleTitle>様式第１</AppdxStyleTitle><Sentence>様式</Sentence></AppdxStyle>
  </LawBody>
</Law>
"""

ORD_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Law>
  <LawNum>令和二年政令第二十号</LawNum>
  <LawBody>
    <LawTitle>テスト法施行令</LawTitle>
    <MainProvision>
      <Article Num="1">
        <ArticleTitle>第一条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>テスト法（令和二年法律第十号。以下「法」という。）第二条第一項の政令で定める者は、法第三条第二項及び第一条に規定する者とする。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="2">
        <ArticleTitle>第二条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>テスト法第三条の規定は、同条第二項に規定する者及び同法第一条の者に適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>第一条の規定は、前項の場合について準用する。この場合において、同条中「者」とあるのは「法人」と読み替えるものとする。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="3">
        <ArticleTitle>第三条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>テスト法第一章（総則）（第一条（目的）を除く。）及び第二章（雑則）（第三条を除く。）の規定は、第二条の処分については、適用しない。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="4">
        <ArticleTitle>第四条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>旧法第二条第一項第一号に掲げる業務に関し同条第二項の規定により締結している協定及び同項第二号の規定による契約については、なお従前の例による。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>架空事業団法（昭和五十年法律第九十九号）第一条の規定は、同条第一項の認可について準用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="3"><ParagraphSentence><Sentence>この政令の施行前に旧法令の規定によりした処分は、新法令の相当規定によりした処分とみなし、共同法人及び旧法人についても、同様とする。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="5">
        <ArticleTitle>第五条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>テスト法第二条第一項第一号に掲げる者は、テスト法第一条の規定にかかわらず、同項第二号に掲げる者とみなす。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>テスト法第二条第一項の規定の適用については、同項第一号中「テスト法第三条第二項」とあるのは「テスト法第三条第一項」と、同項第二号中「者」とあるのは「法人」とする。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="3"><ParagraphSentence><Sentence>テスト法第二条第一項の規定の適用については、同項中「者」とあるのは「見本法第一条に規定する者」と、同法第三条中「者」とあるのは「法人」とする。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="6">
        <ArticleTitle>第六条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>テスト法第一条（テスト法第二条第一項において準用する場合を含む。）、第三条第二項及び第七条の規定は、この政令について適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>テスト法第一条の規定による届出は、第七条に規定する者がする。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="3"><ParagraphSentence><Sentence>テスト法第一条の規定を適用する。第七条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="4"><ParagraphSentence><Sentence>テスト法第一条（テスト法第二条第一項において準用する場合を含む。）、第六条第一項の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="5"><ParagraphSentence><Sentence>テスト法第一条の規定は、架空規則（千九百六十四年規則第十三号）第七条の規定による届出について適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="6"><ParagraphSentence><Sentence>次の表の上欄に掲げる基準は、下欄の規定による。</Sentence></ParagraphSentence>
          <Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Column><Sentence>テスト法第一条に掲げる事項について従うべき基準</Sentence></Column><Column><Sentence>第六条第一項</Sentence></Column></ItemSentence></Item>
          <Item Num="2"><ItemTitle>二</ItemTitle><ItemSentence><Column><Sentence>テスト法</Sentence></Column><Column><Sentence>第七条</Sentence></Column></ItemSentence></Item>
        </Paragraph>
        <Paragraph Num="7"><ParagraphSentence><Sentence>テスト法第一条の届出については、この省令第六条第二項及び第三項の規定を適用する。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="8">
        <ArticleTitle>第八条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>報告。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="9">
        <ArticleTitle>第九条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>法第一条及び第八条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>テスト法第二条第一項（第三条に係る部分に限る。）の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="3"><ParagraphSentence><Sentence>テスト法第一条（第三条の規定により読み替えられる場合を含む。）の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="4"><ParagraphSentence><Sentence>人事院規則一一―八（職員の定年）第二条に掲げる場合は、この限りでない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="5"><ParagraphSentence><Sentence>昭和五十四年法律第七十三号第三条の規定による改正前の例による。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="6"><ParagraphSentence><Sentence>テスト法第一条及ヒ第三条ノ規定ハ之ヲ適用セズ。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="7"><ParagraphSentence><Sentence>テスト法第一条及び第八条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="8"><ParagraphSentence><Sentence>令和二年法律第二十号第三条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="9"><ParagraphSentence><Sentence>テスト法第二条第一項第一号（第一条に係る部分に限る。）、第二号（第三条に係る部分に限る。）の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="10">
        <ArticleTitle>第十条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>法第二条第二号に掲げる者は、届け出るものとする。</Sentence></ParagraphSentence><Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>甲</Sentence></ItemSentence></Item></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>前項の規定は、見本法（令和二年法律第二十号）第一条第一項の認可について適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="3"><ParagraphSentence><Sentence>第一項の請求があつたときは、同項の届出をしなければならない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="4"><ParagraphSentence><Sentence>テスト法第三条第一項及び第二項の規定は、同項の場合に適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="5"><ParagraphSentence><Sentence>見本法第三条の規定中「第一項の届出」とあるのは、「第二項の届出及び同項の認可」と読み替えるものとする。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="6"><ParagraphSentence><Sentence>法第二条第一項第九号又は第二条第八号に掲げる者は、この限りでない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="7"><ParagraphSentence><Sentence>第一項第一号に掲げる者は、同号に掲げる届出をする。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="8"><ParagraphSentence><Sentence>第九十九項の規定は、同項の場合に適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="9"><ParagraphSentence><Sentence>テスト法第三条（第二項に係る部分に限る。）の規定は、同項の届出に適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="10"><ParagraphSentence><Sentence>別表第一の十四の項に掲げる者は、同項の下欄に掲げる届出をする。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="11"><ParagraphSentence><Sentence>次に掲げる者</Sentence></ParagraphSentence>
          <Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>第一項の届出をした者で同項の認可を受けたもの</Sentence></ItemSentence></Item>
        </Paragraph>
      </Article>
      <Article Num="12">
        <ArticleTitle>第十二条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>前条第一項の規定は、同項の届出について適用する。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="13">
        <ArticleTitle>第十三条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>届出をする。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="2"><ParagraphSentence><Sentence>認可を受ける。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="3"><ParagraphSentence><Sentence>前二項の規定は、見本法（令和二年法律第二十号）第一条第一項の認可について適用する。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="4"><ParagraphSentence><Sentence>前各項に定めるもののほか、次に掲げる者とする。</Sentence></ParagraphSentence>
          <Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>丙</Sentence></ItemSentence></Item>
          <Item Num="2"><ItemTitle>二</ItemTitle><ItemSentence><Sentence>丁</Sentence></ItemSentence></Item>
          <Item Num="3"><ItemTitle>三</ItemTitle><ItemSentence><Sentence>その他前二号に掲げる者</Sentence></ItemSentence></Item></Paragraph>
        <Paragraph Num="5"><ParagraphSentence><Sentence>前九項の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
        <Paragraph Num="6"><ParagraphSentence><Sentence>テスト法第三条第二項中「前項」とあるのは「前条第一項、同項、前二項及び見本法第一条」とする。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="14">
        <ArticleTitle>第十四条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>前二条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="16">
        <ArticleTitle>第十六条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>前二条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
      </Article>
    </MainProvision>
    <SupplProvision AmendLawNum="令和四年政令第一号">
      <Article Num="1">
        <ArticleTitle>第一条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>この政令は、公布の日から施行する。ただし、第三条の規定（同条中見本法第一条の改正規定を除く。）は、この限りでない。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="2">
        <ArticleTitle>第二条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>第二条の規定の施行の際現に同条の規定による改正前の見本法第三条の届出をしている者については、なお従前の例による。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="3">
        <ArticleTitle>第三条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>テスト法第一条の規定は、施行日以後にする同条に規定する届出について適用する。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="4">
        <ArticleTitle>第四条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>前各条に定めるもののほか、必要な経過措置は、別に定める。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="5">
        <ArticleTitle>第五条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>第一条の改正規定及び第二条の規定は、公布の日から施行する。第二条の規定による改正後の見本法第三条の規定は、適用しない。</Sentence></ParagraphSentence></Paragraph>
      </Article>
    </SupplProvision>
  </LawBody>
</Law>
"""

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Law>
  <LawNum>令和二年法律第二十号</LawNum>
  <LawBody>
    <LawTitle>見本法</LawTitle>
    <MainProvision>
      <Article Num="1"><ArticleTitle>第一条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>目的。</Sentence></ParagraphSentence></Paragraph>
      </Article>
      <Article Num="3"><ArticleTitle>第三条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>届出。</Sentence></ParagraphSentence></Paragraph>
      </Article>
    </MainProvision>
  </LawBody>
</Law>
"""


RULE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Law>
  <LawNum>令和二年人事院規則一一―八</LawNum>
  <LawBody>
    <LawTitle>人事院規則一一―八（職員の定年）</LawTitle>
    <MainProvision>
      <Article Num="2"><ArticleTitle>第二条</ArticleTitle>
        <Paragraph Num="1"><ParagraphSentence><Sentence>定年。</Sentence></ParagraphSentence></Paragraph>
      </Article>
    </MainProvision>
  </LawBody>
</Law>
"""


def _write(base, dirname, xml):
    d = base / dirname
    d.mkdir(parents=True)
    (d / f"{dirname}.xml").write_text(xml, encoding="utf-8")


@pytest.fixture(scope="module")
def parsed_dir(tmp_path_factory):
    base = tmp_path_factory.mktemp("raw")
    _write(base, f"{ACT_ID}_20200401_000000000000000", ACT_XML)
    _write(base, f"{ACT_ID}_20990101_508AC0000000001", ACT_XML)   # pending version
    _write(base, f"{ORD_ID}_20200401_000000000000000", ORD_XML)
    _write(base, f"{SAMPLE_ID}_20200401_000000000000000", SAMPLE_XML)
    _write(base, f"{RULE_ID}_20200401_000000000000000", RULE_XML)
    out_dir = tmp_path_factory.mktemp("parsed")
    argv = sys.argv
    sys.argv = ["ingest_full", "--input", str(base), "--output", str(out_dir),
                "--as-of", "20260101", "--aliases", str(base / "none.json")]
    try:
        ingest_full.main()
    finally:
        sys.argv = argv
    return out_dir


@pytest.fixture(scope="module")
def out(parsed_dir):
    out_dir = parsed_dir
    nodes ={n["id"]: n for n in map(json.loads, (out_dir / "jp_nodes.jsonl").open(encoding="utf-8"))}
    cites = [json.loads(l) for l in (out_dir / "jp_cites_edges.jsonl").open(encoding="utf-8")]
    attaches = [json.loads(l) for l in (out_dir / "jp_attaches_edges.jsonl").open(encoding="utf-8")]
    pending = [json.loads(l) for l in (out_dir / "jp_pending_versions.jsonl").open(encoding="utf-8")]
    return nodes, {(e["source"], e["target"]): e for e in cites}, attaches, pending


def test_structures_are_not_dropped(out):
    nodes, *_ = out
    # Article under 第一章の二 (was lost when Chapter '1_2' collided with '1')
    assert f"{ACT_ID}_hC1-2" in nodes
    assert nodes[f"{ACT_ID}_a3"]["parent_id"] == f"{ACT_ID}_hC1-2"
    # Branch item 第一号の二
    assert nodes[f"{ACT_ID}_a2_p1_i1-2"]["item_path"] == "1-2"
    # Article-less 附則 blocks → synthetic article '0', unique tag per block
    assert f"{ACT_ID}_asup-sp2-0_p1" in nodes
    assert f"{ACT_ID}_asup-sp3-0_p1" in nodes
    assert nodes[f"{ACT_ID}_asup-sp2-0_p1"]["suppl_amend_law_num"] == "令和三年法律第一号"
    # Kind-aware attachment ids, full-width digits normalized
    assert f"{ACT_ID}_at-1" in nodes and f"{ACT_ID}_at-style-1" in nodes


def test_version_selection_and_pending(out):
    nodes, _, _, pending = out
    law = nodes[ACT_ID]
    assert law["enforcement_date"] == "20200401"
    assert law["is_active"] is True
    assert law["next_enforcement_date"] == "20990101"
    assert [p["enforcement_date"] for p in pending] == ["20990101"]


def test_internal_and_suppl_refs(out):
    _, cites, _, _ = out
    src = f"{ACT_ID}_a2_p1"
    assert (src, f"{ACT_ID}_a1") in cites
    assert (src, f"{ACT_ID}_a3") in cites
    # 附則第二条 → the original 附則 block, not 本則 第二条
    assert (src, f"{ACT_ID}_asup-sp1-2") in cites
    assert (src, f"{ACT_ID}_a2") not in cites


def test_referential_item_and_paragraph(out):
    _, cites, attaches, _ = out
    assert (f"{ACT_ID}_a2_p1_i2", f"{ACT_ID}_a2_p1_i1-2") in cites      # 前号
    assert (f"{ACT_ID}_a3_p2", f"{ACT_ID}_a3_p1") in cites              # 前項
    assert {(e["source"], e["target"]) for e in attaches} == {
        (f"{ACT_ID}_a3_p2", f"{ACT_ID}_at-1"),
        (f"{ACT_ID}_a3_p2", f"{ACT_ID}_at-style-1"),
    }


def test_cross_law_resolution(out):
    _, cites, _, _ = out
    s1 = f"{ORD_ID}_a1_p1"
    # テスト法（令和二年法律第十号。以下「法」という。）第二条第一項
    assert (s1, f"{ACT_ID}_a2_p1") in cites
    # 法第三条第二項 — defined abbreviation, not the 施行令's own 第三条
    assert cites[(s1, f"{ACT_ID}_a3_p2")]["extracted_from"].endswith("defined_abbrev")
    # 及び第一条 — enumeration carryover keeps テスト法
    assert cites[(s1, f"{ACT_ID}_a1")]["extracted_from"] == "INTERNAL_PAT/enum_carryover"
    assert (s1, f"{ORD_ID}_a1") not in cites

    s2 = f"{ORD_ID}_a2_p1"
    # 同条第二項 → antecedent テスト法第三条, paragraph 2
    assert cites[(s2, f"{ACT_ID}_a3_p2")]["extracted_from"] == "REFERENTIAL/同条"
    # 同法第一条 → last external law
    assert (s2, f"{ACT_ID}_a1") in cites


def test_division_exception_carries_the_law(out):
    _, cites, _, _ = out
    s3 = f"{ORD_ID}_a3_p1"
    # 「テスト法第一章（総則）（第一条（目的）を除く。）」 — テスト法第一条, not this order's own 第一条
    assert cites[(s3, f"{ACT_ID}_a1")]["extracted_from"] == "INTERNAL_PAT/division_carry"
    assert (s3, f"{ORD_ID}_a1") not in cites
    # 「…を除く。）及び第二章（雑則）（第三条を除く。）」 — the chained division keeps テスト法
    assert cites[(s3, f"{ACT_ID}_a3")]["extracted_from"] == "INTERNAL_PAT/division_carry"
    # 「第二条の処分」 after the divisions is this order's own article
    assert (s3, f"{ORD_ID}_a2") in cites


def test_same_article_skips_paragraph_antecedents(out):
    """「第一条の規定は、前項の場合について準用する。…同条中」: 同条 is 第一条,
    not the article of 前項 (the source's own 第二条)."""
    _, cites, _, _ = out
    src = f"{ORD_ID}_a2_p2"
    assert cites[(src, f"{ORD_ID}_a1")]["extracted_from"] in ("INTERNAL_PAT", "REFERENTIAL/同条")
    assert (src, f"{ORD_ID}_a2") not in cites


def test_antecedent_outside_the_corpus_gives_no_target(out):
    """「旧法第二条第一項第一号…同条第二項…同項第二号」: 同条/同項 mean the old law's
    第二条, not the source's own article; same after a law that is not in the corpus."""
    _, cites, _, _ = out
    for src in (f"{ORD_ID}_a4_p1", f"{ORD_ID}_a4_p2"):
        assert [t for (s, t) in cites if s == src] == []


def test_same_paragraph_skips_citations_without_a_paragraph(out):
    """「テスト法第二条第一項第一号…テスト法第一条…同項第二号」: 同項 is 第二条第一項,
    not the paragraph-less 第一条 (which made it fall back to the source's own paragraph)."""
    _, cites, _, _ = out
    src = f"{ORD_ID}_a5_p1"
    assert cites[(src, f"{ACT_ID}_a2_p1_i2")]["extracted_from"] == "REFERENTIAL/同項"
    assert (src, src) not in cites


def test_quoted_citations_are_not_antecedents(out):
    """読み替え: 「同項第一号中「テスト法第三条第二項」とあるのは「…第三条第一項」と、同項第二号中」 —
    the second 同項 is still 第二条第一項, not the 第三条第一項 inside the quotation."""
    _, cites, _, _ = out
    src = f"{ORD_ID}_a5_p2"
    assert cites[(src, f"{ACT_ID}_a2_p1_i2")]["extracted_from"] == "REFERENTIAL/同項"
    assert (src, f"{ACT_ID}_a3_p1_i2") not in cites and (src, f"{ACT_ID}_a3_p2_i2") not in cites
    targets = {t for (s_, t) in cites if s_ == src}
    assert f"{ORD_ID}_a5_p2" not in targets


def test_same_law_skips_laws_named_inside_a_quotation(out):
    """「…同項中「者」とあるのは「見本法第一条に規定する者」と、同法第三条中…」: 同法
    outside the quotation is テスト法, not 見本法 named inside it (v3.4)."""
    _, cites, _, _ = out
    src = f"{ORD_ID}_a5_p3"
    assert (src, f"{ACT_ID}_a3") in cites
    assert (src, f"{SAMPLE_ID}_a3") not in cites
    assert (src, f"{SAMPLE_ID}_a1") in cites          # the quoted citation itself is kept


def test_law_tokens_inside_longer_words_are_not_references(out):
    """旧法令・新法令 (laws and orders), 共同法人・旧法人 (corporations) are not 旧法/新法/同法."""
    _, cites, _, _ = out
    assert [t for (s, t) in cites if s == f"{ORD_ID}_a4_p3"] == []


def test_adjacent_articles():
    from jlawcite.pipeline.ingest_full import _adjacent_articles
    assert _adjacent_articles("10", "11") and _adjacent_articles("10", "10-2")
    assert _adjacent_articles("10-2", "11") and _adjacent_articles("10-2", "10-3")
    assert not _adjacent_articles("1", "14")          # 抄 附則: 前条 of 14 is not 1
    assert not _adjacent_articles("0", "1")


def _namer(text, law_id="X", **kw):
    from jlawcite.law_names import Definitions, LawNames
    from jlawcite.pipeline.ingest_full import _Namer
    names = LawNames({"テスト法": ACT_ID, "テスト法施行令": ORD_ID}, {}, {}, {})
    d = dict(names=names, defs=Definitions(), family={}, parents={}, enabling=(), titles={}, quotes=[])
    return _Namer(text, law_id, 0, "main", None, "1", **{**d, **kw})


def test_same_law_token_matches_kind():
    """同法/同令 is the law of that kind named last before it, article or not (v3.9); a law
    outside the corpus named last leaves it open instead of pointing further back."""
    from types import SimpleNamespace
    from jlawcite.pipeline.ingest_full import _resolve_naked
    text = "テスト法及びテスト法施行令の規定により、同法第一条、同令第二条、同規則第三条"
    tok = lambda n: SimpleNamespace(law_name_raw=n, span=(text.index(n), 0))
    n = _namer(text)
    assert _resolve_naked(tok("同法"), n)[0].law_id == ACT_ID
    assert _resolve_naked(tok("同令"), n)[0].law_id == ORD_ID
    assert _resolve_naked(tok("同規則"), n)[0] is None
    text = "テスト法第一条及び滅失法（昭和二十年法律第九号）第二条の規定により、同法第三条"
    assert _resolve_naked(tok("同法"), _namer(text)) == (None, None)


def test_pre_amendment_prefix_detection():
    from jlawcite.pipeline.ingest_full import _names_pre_amendment
    assert _names_pre_amendment("その効力を有するとされる旧不動産登記法", "不動産登記法")
    assert _names_pre_amendment("改正前の消防法", "消防法")
    assert not _names_pre_amendment("改正後の消防法", "消防法")
    assert not _names_pre_amendment("旧令による共済組合等からの年金受給者のための特別措置法",
                                    "旧令による共済組合等からの年金受給者のための特別措置法")


def test_carry_skips_citations_inside_a_parenthetical(out):
    """「テスト法第一条（テスト法第二条第一項において準用する場合を含む。）、第三条第二項」:
    the enumeration continues テスト法 past the parenthetical (v3.4)."""
    _, cites, _, _ = out
    src = f"{ORD_ID}_a6_p1"
    assert cites[(src, f"{ACT_ID}_a3_p2")]["extracted_from"] == "INTERNAL_PAT/enum_carryover"
    assert cites[(src, f"{ACT_ID}_a7")]["extracted_from"] == "INTERNAL_PAT/enum_carryover"
    assert (src, f"{ORD_ID}_a3") not in cites


def test_fallback_to_law_cited_earlier_in_the_sentence(out):
    """「テスト法第一条の規定による届出は、第七条に規定する者」: this order has no 第七条,
    テスト法 (cited earlier in the same sentence) does → lower-confidence edge (v3.4).
    A sentence boundary (。) stops the fallback."""
    _, cites, _, _ = out
    e = cites[(f"{ORD_ID}_a6_p2", f"{ACT_ID}_a7")]
    assert e["extracted_from"] == "INTERNAL_PAT/carry_fallback" and e["confidence"] == 0.7
    assert (f"{ORD_ID}_a6_p3", f"{ACT_ID}_a7") not in cites


def test_export_counts_fallback_edges_as_cross_law(parsed_dir, tmp_path):
    """The release export puts carry_fallback edges (another law's article) in cites_edges /
    cites_law_to_law like enum_carryover; before, they were only in cites_all_edges (v3.4)."""
    import gzip
    from jlawcite.pipeline import export_release
    export_release.main(["--parsed", str(parsed_dir), "--csv", str(tmp_path / "none.csv"),
                         "--snapshot", str(tmp_path / "none.json"), "--out", str(tmp_path)])
    with gzip.open(tmp_path / "cites_edges.jsonl.gz", "rt", encoding="utf-8") as f:
        rows = [json.loads(l) for l in f]
    assert any(r["via"] == "carry_fallback" and r["confidence"] == 0.7
               and (r["src_node"], r["tgt_node"]) == (f"{ORD_ID}_a6_p2", f"{ACT_ID}_a7") for r in rows)


def test_export_of_the_last_stage(parsed_dir, tmp_path):
    """Links of the last stage are cross-law citations when they leave the law, except those to
    the same amending act printed elsewhere (v3.10)."""
    import gzip
    import shutil
    from jlawcite.pipeline import export_release
    data = tmp_path / "parsed"
    shutil.copytree(parsed_dir, data)
    late = [(f"{ORD_ID}_a1", f"{ACT_ID}_a2", "name"), (f"{ORD_ID}_a1", f"{ORD_ID}_a2", "list"),
            (f"{ORD_ID}_a1", f"{ACT_ID}_a1", "other_copy")]
    with (data / "jp_cites_edges.jsonl").open("a", encoding="utf-8") as f:
        for s, t, kind in late:
            f.write(json.dumps({"source": s, "target": t, "rel": "CITES", "raw": "x", "fallback_level": "exact",
                                "extracted_from": f"LEFTOVER/{kind}", "confidence": 0.8}) + "\n")
    export_release.main(["--parsed", str(data), "--csv", str(tmp_path / "none.csv"),
                         "--snapshot", str(tmp_path / "none.json"), "--out", str(tmp_path)])
    with gzip.open(tmp_path / "cites_edges.jsonl.gz", "rt", encoding="utf-8") as f:
        rows = [json.loads(l) for l in f]
    assert [(r["tgt_node"], r["via"]) for r in rows if r["src_node"] == f"{ORD_ID}_a1" and r["confidence"] == 0.8] \
        == [(f"{ACT_ID}_a2", "name")]
    # every edge has a confidence, 1.0 where the rule gives none: `confidence >= 0.7` keeps those
    with (data / "jp_cites_edges.jsonl").open(encoding="utf-8") as f:
        assert any("confidence" not in json.loads(l) for l in f)
    with gzip.open(tmp_path / "cites_all_edges.jsonl.gz", "rt", encoding="utf-8") as f:
        assert all(0 < json.loads(l)["confidence"] <= 1 for l in f)


def test_carry_yields_when_only_this_law_has_the_paragraph(out):
    """Past a parenthetical, 第六条第一項 stays in this order: テスト法 has no 第六条 (v3.4)."""
    _, cites, _, _ = out
    assert (f"{ORD_ID}_a6_p4", f"{ORD_ID}_a6_p1") in cites
    assert not any(s == f"{ORD_ID}_a6_p4" and t.startswith(f"{ACT_ID}_a6") for s, t in cites)


def test_no_fallback_after_an_unparsed_law_name(out):
    """「架空規則（千九百六十四年規則第十三号）第七条」: the article is that law's, so the
    fallback to テスト法 (cited earlier in the sentence) must not fire (v3.4)."""
    _, cites, _, _ = out
    assert (f"{ORD_ID}_a6_p5", f"{ACT_ID}_a7") not in cites
    from jlawcite.pipeline.ingest_full import _after_unparsed_law_name
    t = "施行規則（平成十五年財務省、環境省令第一号）第二十九条"
    assert _after_unparsed_law_name(t, t.index("第二十九条"))
    t = "テスト法第一条（同法第二条において準用する場合を含む。）、第七条"
    assert not _after_unparsed_law_name(t, t.index("第七条"))


def test_table_columns_split_by_a_line_break(out):
    """Item columns are joined with a newline. 「…従うべき基準<newline>第六条第一項」 is a
    heading plus this order's own article; 「テスト法<newline>第七条」 still cites テスト法 (v3.4)."""
    _, cites, _, _ = out
    assert (f"{ORD_ID}_a6_p6_i1", f"{ORD_ID}_a6_p1") in cites
    assert (f"{ORD_ID}_a6_p6_i2", f"{ACT_ID}_a7") in cites


def test_fallback_guards():
    """The fallback to the law cited last in the sentence does not fire for
    「第N条の規定による改正後の…」; inside a 読み替え quotation it takes the law whose
    text is read differently (v3.4)."""
    from jlawcite.pipeline.ingest_full import _fallback_law
    t = "高齢者の医療の確保に関する法律第四十八条に規定する者」と、「第五条の規定による改正後の同法"
    a = [(t.index("に規定する者"), "LAW_A", False)]
    k = t.index("第五条")
    assert _fallback_law(t, k, a, k + 3) is None
    t = ("法人税法第七十二条第一項第二号中「法人税の額」とあるのは「法人税の額並びに"
         "租税特別措置法第六十八条の二の規定により控除されるべき額並びに第六十九条第一項")
    a = [(t.index("中「"), "HOJIN", False), (t.index("の規定により控除"), "SOTOKU", False)]
    assert _fallback_law(t, t.index("第六十九条"), a) == "HOJIN"
    t = "法人税法第七十二条第一項及び租税特別措置法第六十八条の二並びに第六十九条第一項"
    a = [(t.index("及び"), "HOJIN", False), (t.index("並びに"), "SOTOKU", False)]
    assert _fallback_law(t, t.index("第六十九条"), a) == "SOTOKU"


def test_carry_through_pre_1946_connectors():
    """「商業登記法第二条乃至第五条」, 「…第十一条及第二十二条」: old-style connectors (v3.4)."""
    from jlawcite.citation import ENUM_GAP_PAT
    for gap in ("乃至", "及", "、第七条乃至", "並ニ", "若ハ", "又ハ"):
        assert ENUM_GAP_PAT.match(gap.replace("第七条", "")), gap
    assert not ENUM_GAP_PAT.match("の規定により")


def test_law_naming_itself(out):
    """「この省令第六条第二項」 cites this order's own paragraph, not a law named
    「…この省令」 (v3.4). (The bare 「第三項」 after it is not extracted: known limit.)"""
    _, cites, _, _ = out
    assert (f"{ORD_ID}_a6_p7", f"{ORD_ID}_a6_p2") in cites


def test_carry_landing_on_a_deleted_article(out):
    """「法第一条及び第八条」: テスト法第八条 is 「削除」 and this order has a live 第八条, so the
    第八条 carried from the short name 法 is this order's. After the full name
    (「テスト法第一条及び第八条」) it stays テスト法's: old laws list articles deleted since (v3.5)."""
    _, cites, _, _ = out
    s = f"{ORD_ID}_a9_p1"
    assert (s, f"{ORD_ID}_a8") in cites
    assert (s, f"{ACT_ID}_a8") not in cites
    assert (f"{ORD_ID}_a9_p7", f"{ACT_ID}_a8") in cites
    assert (f"{ORD_ID}_a9_p7", f"{ORD_ID}_a8") not in cites
    from jlawcite.pipeline.ingest_full import _deleted_provisions
    recs = [{"section": "main", "type": "Paragraph", "id": "L_a8_p1", "law_id": "L",
             "article_path": "8", "text": "削除"},
            {"section": "main", "type": "Paragraph", "id": "L_a9_p1", "law_id": "L",
             "article_path": "9", "text": "削除"},
            {"section": "main", "type": "Paragraph", "id": "L_a9_p2", "law_id": "L",
             "article_path": "9", "text": "本文。"}]
    assert _deleted_provisions(recs) == {"L_a8_p1", "L_a8", "L_a9_p1"}


def test_article_opening_a_parenthetical_after_another_law(out):
    """「テスト法第二条第一項（第三条に係る部分に限る。）」: テスト法第三条, not this order's.
    「テスト法第一条（第三条の規定により読み替えられる場合を含む。）」: this order's 第三条; the other law's
    would be written 「同法第三条」 (v3.5)."""
    _, cites, _, _ = out
    s = f"{ORD_ID}_a9_p2"
    assert cites[(s, f"{ACT_ID}_a3")]["extracted_from"] == "INTERNAL_PAT/paren_carry"
    assert (s, f"{ORD_ID}_a3") not in cites
    assert (f"{ORD_ID}_a9_p3", f"{ORD_ID}_a3") in cites
    # past a bare 第二号 and a closed parenthetical: 「…第一号（…）、第二号（第三条に係る部分に限る。）」
    assert cites[(f"{ORD_ID}_a9_p9", f"{ACT_ID}_a3")]["extracted_from"] == "INTERNAL_PAT/paren_carry"
    assert (f"{ORD_ID}_a9_p9", f"{ORD_ID}_a3") not in cites
    assert (f"{ORD_ID}_a9_p3", f"{ACT_ID}_a3") not in cites
    from jlawcite.pipeline.ingest_full import _paren_limits_part
    for t, ok in (("第百十八条第一項（第六条及び第五十六条に係る部分に限る。）", True),
                  ("第八十四条第一号（第五十八条第四項に係る部分を除く。）", True),
                  ("第百十二条第二号（第三十八条第一項（第四十一条第二項において準用する場合を含む。）"
                   "及び第二項に係る部分に限る。）", True),
                  ("第二百四十六条（第六十条の規定が適用される場合に限る。以下この号において同じ。）", True),
                  ("第四十二条第二項（第三十一条において準用する場合を含む。）", False),
                  ("第五条第一項（第十四条の規定により適用される場合を含む。）", False)):
        assert _paren_limits_part(t, t.index("（")) is ok, t


def test_law_number_used_as_the_name(out):
    """「令和二年法律第二十号第三条」: the 法令番号 of 見本法; a short name the law defines comes
    first; a number of a law outside the corpus stays unresolved (v3.5)."""
    _, cites, _, _ = out
    assert cites[(f"{ORD_ID}_a9_p8", f"{SAMPLE_ID}_a3")]["extracted_from"] == "INTERNAL_PAT/law_number"
    assert (f"{ORD_ID}_a9_p8", f"{ORD_ID}_a3") not in cites
    from jlawcite.pipeline.ingest_full import _law_number_law
    proms = {"昭和42年法律第104号": "LAW104", "令和2年法律第20号": "MIHON"}
    for t, defs, want in (
            ("を昭和四十二年法律第百四号第一条の十五", {}, "LAW104"),
            ("並びに法律第百五十五号附則第十条", {"法律第百五十五号": "LAW155"}, "LAW155"),
            ("改正前の法律第百五十五号附則第十条", {"法律第百五十五号": "LAW155"}, "LAW155"),
            ("昭和五十四年法律第七十三号第三条", {}, None),
            ("法律第三十四号第三条", {}, None)):
        k = t.index("号") + 1
        assert _law_number_law(t, k, lambda s, _: defs.get(s), proms) == want, t


def test_v35_unparsed_names_and_connectors(out):
    """「人事院規則一一―八（職員の定年）第二条」 cites that rule (found by its full title); an
    article after a law number used as the name is not this order's; 「及ヒ」 continues an
    enumeration (v3.5)."""
    _, cites, _, _ = out
    assert cites[(f"{ORD_ID}_a9_p4", f"{RULE_ID}_a2")]["extracted_from"] == "INTERNAL_PAT/rule_title"
    assert (f"{ORD_ID}_a9_p4", f"{ORD_ID}_a2") not in cites
    assert (f"{ORD_ID}_a9_p5", f"{ORD_ID}_a3") not in cites
    assert (f"{ORD_ID}_a9_p6", f"{ACT_ID}_a3") in cites
    assert (f"{ORD_ID}_a9_p6", f"{ORD_ID}_a3") not in cites
    from jlawcite.pipeline.ingest_full import _after_unparsed_law_name
    for t, k in (("金融機関経理応急措置法施行令（以下令といふ。）第三条第一項", "第三条"),
                 ("漁船特殊規則（昭和九年逓信・農林省令）第六条", "第六条"),
                 ("規則一一―一〇（職員の降給）第五条", "第五条"),
                 ("法律第三十四号第三条", "第三条")):
        assert _after_unparsed_law_name(t, t.index(k)), t
    t = "法第十条（第十二条において準用する場合を含む。）"
    assert not _after_unparsed_law_name(t, t.index("第十二条"))


def test_more_resolver_guards():
    """v3.4: 同法 outside a quotation skips laws named inside it; an article right
    after an unparsed name's promulgation/definition parenthetical or 条約 is not
    this law's; a subitem letter after 第N号 does not break an enumeration."""
    from jlawcite.pipeline.ingest_full import _after_unparsed_law_name, _enum_carry
    t = "告示（平成十五年厚生労働省告示第百九十六号）第六十三条"
    assert _after_unparsed_law_name(t, t.index("第六十三条"))
    t = "整理等に関する法律（以下「整理法」という。）第二条"
    assert _after_unparsed_law_name(t, t.index("第二条"))
    t = "条約第六条"
    assert _after_unparsed_law_name(t, t.index("第六条"))
    t = "この法律（以下「新法」という。）第六条第一項"
    assert not _after_unparsed_law_name(t, t.index("第六条"))
    t = "改正後の農業協同組合法施行規則（次項において「新規則」という。）第九十八条の二"
    assert not _after_unparsed_law_name(t, t.index("第九十八条"), "農業協同組合法施行規則")
    assert _after_unparsed_law_name(t, t.index("第九十八条"), "農業協同組合法")
    t = "法第十条（同法（昭和二十年法律第一号）第二条において準用する場合を含む。）第五条"
    assert not _after_unparsed_law_name(t, t.rindex("第五条"))
    t = "国税通則法第十九条第四項第二号ハ（修正申告）又は第二十八条第二項第三号ハ"
    a = [(t.index("ハ（"), "TSUSOKU", False)]
    assert _enum_carry(t, t.index("第二十八条"), a)[0] == "TSUSOKU"
    t = "旧法第三条ハ、第五条ノ規定ニ依リ"
    a = [(t.index("ハ、"), "OLD", False)]
    assert _enum_carry(t, t.index("第五条"), a)[0] is None
    # Citations inside a closed parenthetical do not use up the look-back:
    # 「法人税法第六十八条（租税特別措置法第一条、…第十条の規定…）、第六十九条」.
    inner = "、".join(f"第{n}条" for n in "一二三四五六七八九十")
    t = f"法人税法第六十八条（租税特別措置法{inner}の規定により読み替えて適用する場合を含む。）、第六十九条"
    a = [(t.index("（"), "HOJIN", False)]
    p = t.index("租税特別措置法")
    for n in "一二三四五六七八九十":
        m = t.index(f"第{n}条", p)
        a.append((m + len(f"第{n}条"), "SOZEI", False))
    assert _enum_carry(t, t.rindex("第六十九条"), a)[0] == "HOJIN"


def test_item_without_a_paragraph(out):
    """「法第二条第二号」: the item, since only one paragraph has a 第二号; a missing item
    is never called exact (v3.6)."""
    _, cites, _, _ = out
    e = cites[(f"{ORD_ID}_a10_p1", f"{ACT_ID}_a2_p1_i2")]
    assert e["fallback_level"] == "exact"
    src = f"{ORD_ID}_a10_p6"
    assert cites[(src, f"{ACT_ID}_a2_p1")]["fallback_level"] == "item_to_paragraph"
    assert cites[(src, f"{ACT_ID}_a2")]["fallback_level"] == "item_to_article"


def test_relative_reference_before_a_law_name_is_kept(out):
    """「前項の規定は、見本法（…）第一条第一項」: two citations, not one law name (v3.6)."""
    _, cites, _, _ = out
    src = f"{ORD_ID}_a10_p2"
    assert cites[(src, f"{ORD_ID}_a10_p1")]["extracted_from"] == "REFERENTIAL/前項"
    assert cites[(src, f"{SAMPLE_ID}_a1_p1")]["raw"].startswith("見本法")


def test_bare_paragraph_is_an_antecedent(out):
    """「第一項の…同項」 means 第一項, itself a citation since v3.9; 「A法第三条第一項及び第二項…同項」 A法第三条第二項;
    in a quotation, or when there is no such paragraph, 同項 has no target (v3.6)."""
    _, cites, _, _ = out
    a = f"{ORD_ID}_a10"
    assert cites[(f"{a}_p3", f"{a}_p1")]["extracted_from"] == "BARE_LOCATOR/第N項"
    assert cites[(f"{a}_p4", f"{ACT_ID}_a3_p2")]["extracted_from"] == "BARE_LOCATOR/第N項"
    assert cites[(f"{a}_p7", f"{a}_p1_i1")]["extracted_from"] == "BARE_LOCATOR/第N項"
    assert {t for (s, t) in cites if s == f"{a}_p5"} == {f"{SAMPLE_ID}_a3", f"{SAMPLE_ID}_a3_p1"}
    for src in (f"{a}_p8", f"{a}_p10", f"{ORD_ID}_a12_p1"):   # no such paragraph; a table row; 前条 missing
        assert not [t for (s, t) in cites if s == src]
    assert (f"{a}_p9", f"{ACT_ID}_a3_p2") in cites              # 第三条（第二項に係る部分…
    assert (f"{a}_p11_i1", f"{a}_p1") in cites                  # an item: 「一<newline>第一項の…」
    assert not [s for (s, t) in cites if s == t and s.startswith(a)]


def test_grouped_relative_references(out):
    """前二項/前各項/前二号/前二条/前各条: one edge per provision, and none at all when one of
    them is missing (v3.7)."""
    _, cites, _, _ = out
    a, s = f"{ORD_ID}_a13", f"{ORD_ID}_asup-sp1-"

    def to(src):
        return {t for (x, t) in cites if x == src}
    assert to(f"{a}_p3") == {f"{a}_p1", f"{a}_p2", f"{SAMPLE_ID}_a1_p1"}
    assert cites[(f"{a}_p3", f"{a}_p1")]["extracted_from"] == "REFERENTIAL/前N項"
    assert cites[(f"{a}_p3", f"{a}_p1")]["raw"] == "前二項"
    assert to(f"{a}_p4") == {f"{a}_p1", f"{a}_p2", f"{a}_p3"}
    assert to(f"{a}_p4_i3") == {f"{a}_p4_i1", f"{a}_p4_i2"}
    assert to(f"{a}_p5") == set()                                   # 前九項 of a 第五項
    assert to(f"{ORD_ID}_a14_p1") == {f"{ORD_ID}_a12", a}
    assert to(f"{ORD_ID}_a16_p1") == set()                          # no 第十五条
    assert to(f"{s}4_p1") == {f"{s}1", f"{s}2", f"{s}3"}


def test_relative_reference_inside_a_quotation(out):
    """「テスト法第三条第二項中「前項」とあるのは「前条第一項、同項…」」: relative to the place the text is
    put, テスト法第三条 (no target in v3.7, linked there since v3.9); it has no 前二項."""
    _, cites, _, _ = out
    assert {t for (s, t) in cites if s == f"{ORD_ID}_a13_p6"} == {
        f"{ACT_ID}_a3_p2", f"{SAMPLE_ID}_a1", f"{ACT_ID}_a3_p1", f"{ACT_ID}_a2_p1"}


def test_amending_laws_own_article(out):
    """In an amending law's 附則, 「第三条の規定（同条中見本法…」 and 「同条の規定による改正前の」 are
    that law's own article, 「テスト法第一条…同条に規定する」 is not (v3.7)."""
    _, cites, _, _ = out
    s = f"{ORD_ID}_asup-sp1-"
    assert not [e for (x, _), e in cites.items() if x in (f"{s}1_p1", f"{s}2_p1")
                and e["extracted_from"] == "REFERENTIAL/同条"]
    assert (f"{s}1_p1", f"{SAMPLE_ID}_a1") in cites and (f"{s}2_p1", f"{SAMPLE_ID}_a3") in cites
    assert (f"{s}3_p1", f"{ACT_ID}_a1") in cites


def test_bare_article_in_an_amending_laws_suppl(out):
    """「第一条の改正規定」 is this law's article; 「第二条の規定は…施行する」 and 「第二条の規定による改正後
    の」 are the amending law's and get no edge (v3.8)."""
    _, cites, _, _ = out
    s = f"{ORD_ID}_asup-sp1-5_p1"
    got = {t: e for (x, t), e in cites.items() if x == s}
    assert set(got) == {f"{ORD_ID}_a1", f"{SAMPLE_ID}_a3"}
    e = got[f"{ORD_ID}_a1"]
    assert e["extracted_from"] == "INTERNAL_PAT/amend_target" and e["confidence"] == 0.9
