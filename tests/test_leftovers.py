"""The last stage of linking: it adds links from evidence elsewhere in the graph, and changes none."""
import re

import pytest

from jlawcite.pipeline.ingest_full import _Wording
from jlawcite.pipeline.leftovers import _path_in, link_leftovers

FISH, FISH_ORDER, PORT, AMENDED = "324AC0000000267", "325CO0000000030", "325AC0000000218", "331AC0000000101"
TITLES = {FISH: "漁業法", FISH_ORDER: "漁業法施行令", PORT: "港湾法", AMENDED: "海岸法"}


class Graph:
    """Nodes and links as the linking step leaves them."""

    def __init__(self, *empty):
        self.texts = {i: "" for i in (*TITLES, *empty)}
        self.links, self.open = [], []

    def text(self, node, words, linked=(), left=()):
        """`linked`: {words cited: node}; `left`: (kind, words cited, extra fields)."""
        self.texts[node] = words
        for raw, target in dict(linked).items():
            self.links.append({"source": node, "target": target, "rel": "CITES", "raw": raw, "span": self.at(words, raw),
                               "fallback_level": "exact", "extracted_from": "x"})
        for kind, raw, extra in left:
            path = _path_in(raw)
            self.open.append({"kind": kind, "source": node, "raw": raw, "span": self.at(words, raw),
                              **({"path": list(path[1]), "suppl": path[0]} if path and kind == "internal" else {}), **extra})

    @staticmethod
    def at(words, raw):
        assert words.count(raw) >= 1, raw
        a = words.rindex(raw)
        return [a, a + len(raw)]

    def run(self):
        before = [dict(e) for e in self.links]
        records = [{"id": i, "type": "Law" if i in TITLES else "x", "text": t} for i, t in self.texts.items()]
        link_leftovers(self.links, self.open, _Wording(records), self.texts.get, TITLES,
                       {t: (i, "canonical") for i, t in TITLES.items()}, self.texts.__contains__, {})
        assert self.links[:len(before)] == before       # none that was there is changed
        assert all(e["confidence"] <= 0.65 for e in self.links[len(before):])
        return {(e["source"], e["raw"]): (e["target"], e["extracted_from"].split("/")[1]) for e in self.links[len(before):]}


def test_a_quoted_article_is_of_the_law_the_amended_provision_cites():
    """「第三条の改正規定（「第六十条」を…」: 第三条 cites 漁業法第六十条."""
    g = Graph(f"{FISH}_a60", f"{PORT}_a60", f"{PORT}_a61")
    g.text(f"{PORT}_a3", "漁業法第六十条の漁業権を有する者は、届け出なければならない。", {"漁業法第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_asup-sp2-1_p1", "ただし、第三条の改正規定（「第六十条」を「第六十一条」に改める部分に限る。）は、公布の日から施行する。",
           {"第三条": f"{PORT}_a3"}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == {(f"{PORT}_asup-sp2-1_p1", "第六十条"): (f"{FISH}_a60", "quoted_article")}


def test_two_laws_with_that_article_leave_it_open():
    g = Graph(f"{FISH}_a60", f"{PORT}_a60", f"{AMENDED}_a60")
    g.text(f"{PORT}_a3", "漁業法第六十条及び海岸法第六十条の規定は、適用しない。",
           {"漁業法第六十条": f"{FISH}_a60", "海岸法第六十条": f"{AMENDED}_a60"})
    g.text(f"{PORT}_asup-sp2-1_p1", "第三条の改正規定（「第六十条」を「第六十一条」に改める部分に限る。）",
           {"第三条": f"{PORT}_a3"}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == {}


def test_a_law_named_in_the_next_quotation_leaves_it_open():
    """「「漁業法」を「水産業法」に、「第六十一条」を…」: 第六十一条 may be of either."""
    for words, linked in (("「第六十条」を「第六十一条」に", True), ("「漁業法」を「水産業法」に、「第六十条」を「第六十一条」に", False)):
        g = Graph(f"{FISH}_a60", f"{FISH}_a61")
        g.text(f"{PORT}_a3", "漁業法第六十条の漁業権を有する者は、届け出なければならない。", {"漁業法第六十条": f"{FISH}_a60"})
        g.text(f"{PORT}_asup-sp2-1_p1", f"第三条の改正規定（{words}改める部分に限る。）",
               {"第三条": f"{PORT}_a3"}, [("internal", "第六十一条", {"amend_suppl": "unknown"})])
        assert bool(g.run()) == linked


def test_a_lone_quoted_paragraph_is_left_open():
    """「第三条の改正規定（「第二項」を…」: the wording has moved too often to tell whose 第二項 it was."""
    g = Graph(f"{FISH}_a60", f"{FISH}_a60_p2", f"{PORT}_a3_p2")
    g.text(f"{PORT}_a3", "漁業法第六十条第一項又は第二項の許可を受けた者は、届け出なければならない。",
           {"第二項": f"{FISH}_a60_p2"})
    g.text(f"{PORT}_asup-sp2-1_p1", "第三条の改正規定（「第二項」を「第三項」に改める部分に限る。）",
           {"第三条": f"{PORT}_a3"}, [("bare_locator", "第二項", {})])
    assert g.run() == {}


def test_an_uncertain_link_is_no_evidence():
    g = Graph(f"{FISH}_a60")
    g.text(f"{PORT}_a3", "漁業法第六十条の漁業権を有する者は、届け出なければならない。", {"漁業法第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_asup-sp2-1_p1", "第三条の改正規定（「第六十条」を「第六十一条」に改める部分に限る。）",
           {"第三条": f"{PORT}_a3"}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    g.links[0]["confidence"] = 0.65
    assert g.run() == {}


def test_a_provision_that_lost_the_paragraph_is_no_evidence():
    """「第三条第二項中「第六十条」とあるのは」, but 第三条 has no 第二項 any more."""
    g = Graph(f"{FISH}_a60")
    g.text(f"{PORT}_a3", "漁業法第六十条の漁業権を有する者は、届け出なければならない。", {"漁業法第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_asup-sp2-1_p1", "第三条第二項の改正規定（「第六十条」を「第六十一条」に改める部分に限る。）",
           {"第三条第二項": f"{PORT}_a3"}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == {}


@pytest.mark.parametrize("cited, last, linked", [(FISH, 9, True), (PORT, 9, False), (FISH, 70, False)])
def test_what_the_law_cites_elsewhere_counts_for_its_own_act_only(cited, last, linked):
    """漁業法施行令第三条 does not cite a 第六十条 now; another article of the order does. An order that goes up to
    第七十条 has had a 第六十条 itself."""
    g = Graph(f"{FISH_ORDER}_a3", f"{FISH_ORDER}_a{last}", f"{cited}_a60")
    g.text(f"{FISH_ORDER}_a9", "届出は、" + TITLES[cited] + "第六十条による。", {TITLES[cited] + "第六十条": f"{cited}_a60"})
    g.text(f"{FISH_ORDER}_asup-sp2-1_p1", "第三条の改正規定（「第六十条」を「第六十一条」に改める部分に限る。）",
           {"第三条": f"{FISH_ORDER}_a3"}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == ({(f"{FISH_ORDER}_asup-sp2-1_p1", "第六十条"): (f"{FISH}_a60", "quoted_article")} if linked else {})


def test_the_row_of_an_act_in_an_annex_gives_the_law():
    g = Graph(f"{AMENDED}_a37-3", f"{AMENDED}_a37-3_p1")
    g.text(f"{PORT}_asup-sp2-1_p1",
           "別表第一海岸法（昭和三十一年法律第百一号）の項の改正規定（「第三十七条の三第一項」を「第三十七条の四第一項」に改める部分に限る。）",
           {}, [("internal", "第三十七条の三第一項", {"amend_suppl": "unknown"})])
    assert g.run()[f"{PORT}_asup-sp2-1_p1", "第三十七条の三第一項"] == (f"{AMENDED}_a37-3_p1", "annex_row")


CLAUSE = "この法律は、公布の日から施行する。ただし、第六十条の次に一条を加える改正規定は、令和八年四月一日から施行する。"


def test_the_copy_of_the_law_amended_gives_the_link():
    """The same 附則 is printed in both laws; in 漁業法 the 第六十条 is linked."""
    g = Graph(f"{FISH}_a60")
    g.text(f"{FISH}_asup-sp9-1_p1", CLAUSE, {"第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_asup-sp4-1_p1", CLAUSE, {}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == {(f"{PORT}_asup-sp4-1_p1", "第六十条"): (f"{FISH}_a60", "other_copy")}


@pytest.mark.parametrize("there, here", [(0.4, 0.4), (0.9, 0.65)])
def test_a_copied_link_is_no_surer_than_the_one_it_is_copied_from(there, here):
    """`amend_suppl` links have confidence 0.4; what is listed after the copy of one has no more."""
    words = CLAUSE.replace("第六十条の次に一条を加える改正規定", "第六十条及び第六十一条の改正規定")
    g = Graph(f"{FISH}_a60", f"{FISH}_a61")
    g.text(f"{FISH}_asup-sp9-1_p1", words, {"第六十条": f"{FISH}_a60"})
    g.links[0]["confidence"] = there
    g.text(f"{PORT}_asup-sp4-1_p1", words, {}, [("internal", "第六十条", {"amend_suppl": "unknown"}),
                                                ("internal", "第六十一条", {"amend_suppl": "unknown"})])
    found = g.run()
    assert found[f"{PORT}_asup-sp4-1_p1", "第六十条"] == (f"{FISH}_a60", "other_copy")
    assert found[f"{PORT}_asup-sp4-1_p1", "第六十一条"] == (f"{FISH}_a61", "list")
    assert {e["confidence"] for e in g.links[1:]} == {here}


def test_a_copy_does_not_lend_what_another_law_is_named_for():
    words = CLAUSE.replace("第六十条の次", "港湾法第三条の改正規定、第六十条の次")
    g = Graph(f"{FISH}_a60", f"{PORT}_a3")
    g.text(f"{FISH}_asup-sp9-1_p1", words, {"第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_asup-sp4-1_p1", words, {}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == {}


def test_an_article_of_the_amending_law_is_not_borrowed():
    """「第六十条の規定」 in such a clause is the amending law's own."""
    words = "この法律は、公布の日から施行する。ただし、第六十条の規定は、令和八年四月一日から施行する。"
    g = Graph(f"{FISH}_a60")
    g.text(f"{FISH}_asup-sp9-1_p1", words, {"第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_asup-sp4-1_p1", words, {}, [("internal", "第六十条", {"amend_suppl": "unknown"})])
    assert g.run() == {}


def test_a_name_with_words_before_it():
    g = Graph(f"{FISH}_a60", f"{FISH}_a61")
    g.text(f"{FISH_ORDER}_a1", "法第六十条の届出", {"法第六十条": f"{FISH}_a60"})
    g.text(f"{FISH_ORDER}_a2", "これを順次法第六十一条の規定により控除する。", {},
           [("external_law", "順次法第六十一条", {"law_name": "順次法"})])
    assert g.run() == {(f"{FISH_ORDER}_a2", "順次法第六十一条"): (f"{FISH}_a61", "name")}


@pytest.mark.parametrize("raw,name", [
    ("旧漁業法第六十条", "旧漁業法"),                                      # an older act
    ("この漁業法（明治四十三年法律第五十八号）第六十条", "この漁業法"),        # another act of that name
])
def test_a_name_of_another_act_stays_open(raw, name):
    g = Graph(f"{FISH}_a60")
    g.text(f"{PORT}_a2", f"{raw}の規定による。", {}, [("external_law", raw, {"law_name": name})])
    assert g.run() == {}


def test_the_label_of_a_row_is_what_the_row_was_linked_to():
    """「第五条の表第六十条の項中」: the row of that table is about 漁業法第六十条."""
    g = Graph(f"{FISH}_a60")
    g.text(f"{PORT}_a5", "次の表の上欄に掲げる漁業法の規定中\n第六十条\t漁業権\t港湾", {"第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_a6", "第五条の表第六十条の項中「漁業権」とあるのは「水利権」と読み替える。", {"第五条": f"{PORT}_a5"},
           [("internal", "第六十条", {})])
    assert g.run() == {(f"{PORT}_a6", "第六十条"): (f"{FISH}_a60", "row_label")}


def test_the_paragraph_added_in_a_bracket():
    g = Graph(f"{FISH}_a60", f"{FISH}_a60_p10")
    g.text(f"{PORT}_asup-sp2-1_p1", "漁業法第六十条に五項を加える改正規定（第十項に係る部分に限る。）",
           {"漁業法第六十条": f"{FISH}_a60"}, [("bare_locator", "第十項", {})])
    assert g.run() == {(f"{PORT}_asup-sp2-1_p1", "第十項"): (f"{FISH}_a60_p10", "bracket")}


def test_an_item_of_a_law_without_articles():
    g = Graph(f"{FISH_ORDER}_a0", f"{FISH_ORDER}_a0_p1", f"{FISH_ORDER}_a0_p1_i455")
    g.text(f"{FISH_ORDER}_asup-sp2-0_p1", "ただし、本則に三号を加える改正規定（第四百五十五号に係る部分に限る。）は、公布の日から施行する。", {},
           [("bare_locator", "第四百五十五号", {})])
    assert g.run() == {(f"{FISH_ORDER}_asup-sp2-0_p1", "第四百五十五号"): (f"{FISH_ORDER}_a0_p1_i455", "main_item")}


def test_the_articles_listed_after_a_linked_one():
    g = Graph(f"{FISH}_a60", f"{FISH}_a61", f"{FISH}_a62")
    g.text(f"{PORT}_a2", "漁業法第六十条、第六十一条及び第六十二条の規定", {"漁業法第六十条": f"{FISH}_a60"},
           [("external_law", "第六十一条", {"law_name": "(enum carryover)"}),
            ("external_law", "第六十二条", {"law_name": "(enum carryover)"})])
    assert g.run() == {(f"{PORT}_a2", "第六十一条"): (f"{FISH}_a61", "list"),
                       (f"{PORT}_a2", "第六十二条"): (f"{FISH}_a62", "list")}


def test_an_article_the_law_does_not_have_and_cites_of_one_law():
    g = Graph(f"{PORT}_a1", f"{FISH}_a60", f"{FISH}_a60_p2")
    g.text(f"{PORT}_a2", "漁業法の規定は、次のとおり読み替えるものとする。\n第六十条\t漁業権", {"第六十条": f"{FISH}_a60"})
    g.text(f"{PORT}_a3", "次の表のとおり読み替えるものとする。\n第六十条第二項\t漁業権", {}, [("internal", "第六十条第二項", {})])
    assert g.run() == {(f"{PORT}_a3", "第六十条第二項"): (f"{FISH}_a60_p2", "same_in_law")}


def test_paths():
    assert _path_in("漁業法附則第六条の二第三項第四号の五") == (True, ("6-2", 3, "4-5"))
    assert _path_in("第三項") is None
    assert re.match("第", "第三項")


def test_a_reference_back_is_no_surer_than_what_it_refers_to():
    """「第六十条（同条第二項」 with 第六十条 undecided (0.4): 同条第二項 is as undecided. The link itself stays."""
    from jlawcite.pipeline.ingest_full import _no_surer_than_antecedent
    src = f"{FISH}_asup-sp9-1_p1"
    cite = lambda a, target, kind, **c: {"source": src, "target": target, "span": [a, a + 3], "extracted_from": kind, **c}
    links = [cite(0, f"{FISH}_a60", "INTERNAL_PAT/amend_suppl", confidence=0.4),
             cite(20, f"{FISH}_a60_p3", "BARE_LOCATOR/第N項"),              # after 同条第二項, so as weak as it is
             cite(10, f"{FISH}_a60_p2", "REFERENTIAL/同条"),
             cite(30, f"{PORT}_a3", "EXTERNAL_FULL_PAT/canonical", confidence=0.95),
             cite(40, f"{PORT}_a3_p1", "REFERENTIAL/同条"),
             cite(50, f"{FISH}_a60", "INTERNAL_PAT/amend_target", confidence=0.9),
             cite(60, f"{FISH}_a60_p4", "REFERENTIAL/同条"),
             cite(70, f"{FISH}_asup-sp9-1_p2", "BARE_LOCATOR/第N項"),       # of the citing article itself
             cite(80, f"{PORT}_a4", "REFERENTIAL/前条")]
    targets = [e["target"] for e in links]
    assert _no_surer_than_antecedent(links) == 4
    assert [e.get("confidence") for e in links] == [0.4, 0.4, 0.4, 0.95, 0.95, 0.9, 0.9, None, None]
    assert [e["target"] for e in links] == targets
