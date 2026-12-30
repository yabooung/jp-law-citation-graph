// Logic of check/check.js on a small made-up set of laws. Run by tests/test_check_page.py (node --test).
import test from "node:test";
import assert from "node:assert/strict";
import { Laws, normalize, extract, candidates, judge, label, toNum } from "../check/check.js";

const law = (id, title, num) => [id, title, num, 1, "20260101", "act"];
const db = new Laws({
  laws: [law("A", "建築基準法", "昭和25年法律第201号"), law("B", "労働基準法", "昭和22年法律第49号"), law("C", "労働基準法施行規則", "昭和22年厚生省令第23号"),
    law("D", "民法", "明治29年法律第89号"), law("E", "都市計画法", "昭和43年法律第100号")],
  names: [["建築基準法", 0, 0], ["昭和25年法律第201号", 0, 3], ["労働基準法", 1, 0], ["労基法", 1, 1], ["労働基準法施行規則", 2, 0], ["民法", 3, 0], ["明治29年法律第89号", 3, 3], ["都市計画法", 4, 0], ["昭和43年法律第100号", 4, 3]],
  suppl: { 1: "122,136,136-2" },
  shape: ["6:2:,3;7:4:;48:3:;48-2:1:;50:x", "36:11:4;89:1:11", "5-2:2:", "1:3:|38-84", "29:3:12,,;30:3:,:2"],
}, { 0: [["20270401", "", "改正法1", "令和8年法律第1号", "u1", { "7.2": "c" }], ["20280401", "期日未定", "改正法2", "令和8年法律第2号", "u2", { "48": "m:49", "7.3": "m:7.4", "6.2.3": "x" }]] });
const run = (s, base) => extract(normalize(s), db, base).map((c) => { const j = judge(c, db); return [c.kind, c.law === undefined ? c.name ?? "" : db.title(c.law), label(c.article, c.paragraph, c.item, c.itemSub), j.state, j.why ?? j.kind ?? ""].join("|"); });
const only = (s, base) => run(s, base).filter((x) => !x.startsWith("own"));

test("numbers", () => { assert.deepEqual(["244", "二百四十四", "十", "百一", "二〇"].map(toNum), [244, 244, 10, 101, 20]); assert.equal(label("48-2", 1, 3), "第48条の2第1項第3号"); });
test("defined short name, 同条, enumeration", () => assert.deepEqual(run("第1条　建築基準法（昭和２５年法律第２０１号。以下「法」という。）第６条第１項、第７条及び同条第４項並びに法第999条の手数料。"),
  ["own||第1条|skip|", "law|建築基準法|第6条第1項|ok|", "law|建築基準法|第7条|ok|", "law|建築基準法|第7条第4項|ok|", "law|建築基準法|第999条|missing|article"]));
test("an article of the document itself is not a citation of the last law", () => assert.deepEqual(run("建築基準法第6条の申請。前項の規定は、第45条において同じ。\n第45条　申請は、第3条の規定による。"),
  ["law|建築基準法|第6条|ok|", "own||第45条|skip|", "own||第45条|skip|", "own||第3条|skip|"]));
test("X則 is the 施行規則 of X法", () => assert.deepEqual(only("労基則第5条の2第3項、労基法第三十六条第十二項"), ["law|労働基準法施行規則|第5条の2第3項|missing|paragraph", "law|労働基準法|第36条第12項|missing|paragraph"]));
test("a rule of a corporation is not the national rule of the same short name", () => assert.deepEqual(only("労働基準法施行規則（以下「規則」という。）第5条の2とし、法人の組織に関する規則（平成16年法人規則第1号）第89条の2第2項による。"),
  ["law|労働基準法施行規則|第5条の2|ok|", "outside|規則|第89条の2第2項|skip|"]));
test("同法 after a law that is not known", () => assert.deepEqual(only("民法第1条。架空の手続に関する法律（令和4年法律第69号）第2条及び第3条。ただし、同法第9条を除く。").map((x) => x.split("|")[3]), ["ok", "skip", "skip", "skip"]));
test("同法 is the law named last, also without an article or across a line break in a narrow table", () => {
  assert.deepEqual(only("労働基準法第36条第1項の協定。\n\n 1 建築基準法\n第6条第1項\nの規定に基づ\nく確認又は同法第7条第4項\nに基づく検査"), ["law|労働基準法|第36条第1項|ok|", "law|建築基準法|第6条第1項|ok|", "law|建築基準法|第7条第4項|ok|"]);
  assert.deepEqual(only("労働基準法第89条の規則。建築基準法による確認は、同法第6条の申請をいう。"), ["law|労働基準法|第89条|ok|", "law|建築基準法|第6条|ok|"]);
  assert.deepEqual(only("民法第1条。" + "あ".repeat(500) + "同法第2条").map((x) => x.split("|")[0]), ["law", "unknown"]);
  assert.deepEqual(only("建築基準法第6条。架空法等の一部を改正する法律（令和4年法律第69号）附則第2条によることとされる同法第2条").map((x) => x.split("|")[0]), ["law", "outside", "unknown"]);
});
test("a short name defined again further down", () => assert.deepEqual(only("建築基準法（以下この表において「法」という。）第6条。\n都市計画法（以下この表において「法」という。）第29条第1項、法第30条第2項。法第48条。"),
  ["law|建築基準法|第6条|ok|", "law|都市計画法|第29条第1項|ok|", "law|都市計画法|第30条第2項|missing|deleted", "law|都市計画法|第48条|missing|article"]));
test("deleted provisions", () => assert.deepEqual(only("建築基準法第50条、民法第38条、民法第84条、民法第85条").map((x) => x.split("|").pop()), ["deleted", "deleted", "deleted", "article"]));
test("line breaks of a pasted PDF", () => assert.deepEqual(only("この規程において定める手数料の額は、建築\n基準法（昭和25年法律第201号）第48\n条の2第１\n項の規定による。"), ["law|建築基準法|第48条の2第1項|ok|"]));
test("amendments not yet in force", () => {
  assert.deepEqual(only("建築基準法第7条第2項、第48条第1項、第7条第3項、第6条第2項第3号、第6条第2項第2号、第7条第1項"),
    ["第7条第2項|coming|c", "第48条第1項|coming|m", "第7条第3項|coming|m", "第6条第2項第3号|coming|x", "第6条第2項第2号|ok|", "第7条第1項|ok|"].map((x) => "law|建築基準法|" + x));
  const [c] = extract("建築基準法第48条", db); assert.equal(judge(c, db).to, "49"); assert.equal(judge(c, db).date, "20280401");
});
test("not checked: 附則, notices, ordinances, the text before an amendment", () => assert.deepEqual(only("建築基準法附則第2条、指針（平成30年厚生労働省告示第323号）第5条、甲市手数料条例第3条、旧建築基準法第6条").map((x) => x.split("|")[3]), ["skip", "skip", "skip", "skip"]));
test("a longer name that ends like a known law", () => assert.deepEqual(only("地方建築基準法第6条").map((x) => x.split("|")[0]), ["unknown"]));
test("第 left out, as in textbooks and articles", () => {
  assert.deepEqual(only("民法1条3項、建築基準法の48条の2第1項。労基則5条の2、「労働基準法」第36条1項、労働基準法37条"), ["law|民法|第1条第3項|ok|", "law|建築基準法|第48条の2第1項|ok|", "law|労働基準法施行規則|第5条の2|ok|", "law|労働基準法|第36条第1項|ok|", "law|労働基準法|第37条|missing|article"]);
  assert.deepEqual(only("建築基準法48条の21項"), ["law|建築基準法|第48条の2第1項|ok|"]);
  assert.deepEqual(run("建築基準法は全107条である。札幌市北3条西6丁目。（平成27条例47・追加）建築基準法の10条件"), []);
});
test("an enumeration that is broken after its connecting mark", () => assert.deepEqual(only("建築基準法6条\n～7条、\n第48条の規定"), ["law|建築基準法|第6条|ok|", "law|建築基準法|第7条|ok|", "law|建築基準法|第48条|coming|m"]));
test("an article of the 附則 whose number goes on from the main provisions", () => assert.deepEqual(only("労働基準法第136条、労働基準法第137条"), ["law|労働基準法|第136条|ok|", "law|労働基準法|第137条|missing|article"]));
const S2 = "労働基準法の解説。36条1項の協定（第89条）。同条第1項、規則第5条の2、旧第24条、この規程第3条。民法の定め（第36条）と同法第1条。\n第89条　就業規則";
test("without a chosen law, an article without a law name is only counted", () => {
  assert.deepEqual(only(S2).filter((x) => x.startsWith("law")), ["law|民法|第1条|ok|"]);
  assert.equal(extract(normalize(S2), db).filter((c) => c.bare).length, 5);
});
test("a chosen law reads them, but not 旧, the document's own articles and headings", () => {
  assert.deepEqual(only(S2, 1), ["law|労働基準法|第36条第1項|ok|", "law|労働基準法|第89条|ok|", "law|労働基準法|第89条第1項|ok|", "law|労働基準法施行規則|第5条の2|ok|", "outside|旧|第24条|skip|", "law|労働基準法|第36条|ok|", "law|民法|第1条|ok|"]);
  assert.equal(extract(normalize(S2), db, 1).filter((c) => c.bare).length, 5);
  assert.deepEqual(only("施行令第3条。第999条", 0), ["unknown|施行令|第3条|skip|", "law|建築基準法|第999条|missing|article"]);
});
test("本法 at the end of a law's name is not \"this law\"", () => assert.deepEqual(run("教育基本法第2条、本法第2条").map((x) => x.split("|")[0]), ["unknown", "own"]));
test("candidates are the laws named most often", () => assert.deepEqual(candidates("労働基準法と民法。労基法、労働基準法施行規則、地方建築基準法、方法", db), [1, 3]));
test("nothing to find", () => { assert.deepEqual(run(""), []); assert.deepEqual(run("引用のない文章。"), []); });
