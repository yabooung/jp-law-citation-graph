// 文章の中の法令引用を取り出し、いまの法令と施行予定の改正に照らす。すべてブラウザの中で動く。
const D = {〇:0,一:1,二:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9}, U = {十:10,百:100,千:1000};
export function toNum(s) {
  if (/^\d+$/.test(s)) return +s;
  if (/^[〇一二三四五六七八九]{2,}$/.test(s)) return +[...s].map((c) => D[c]).join("");
  let n = 0, cur = 0;
  for (const c of s) if (c in D) cur = D[c]; else if (c in U) { n += (cur || 1) * U[c]; cur = 0; } else return NaN;
  return n + cur;
}
const N = "[0-9〇一二三四五六七八九十百千]+";
const REF = new RegExp(`(同条)|(第?)(${N})条((?:の${N}(?![0-9,，]))*)`, "g");
const TAIL = new RegExp(`^(?:第?(${N})項(?!目))?(?:第?(${N})号((?:の${N})*))?`);
const DEFINE = /[（(。、]\s*以下[^「」（）()]{0,24}「([^」]{1,20})」\s*と\s*(?:いう|いいます|略)/g;
const GAP = /^(?:[、､,，・･ 　〜～~-]|及び|並びに|又は|若しくは|および|ならびに|または|もしくは|から|まで|本文|ただし書き?|前段|後段|柱書き?|各号|第?\d+[項号](?:の\d+)*|[イロハニホヘト]|[（(]\d+[）)])*$/;
const LAWISH = /([一-龥ぁ-んァ-ヶー・]{1,60}(?:法|法律|政令|省令|府令|規則|条例|規程|規約|要綱|令|則|指針|告示|通達|協定|契約))$/;
const CUT = /^.*(?:[、。「」『』（(]|は|が|を|で|と|も|により|による|に規定する|に掲げる|に定める|及び|並びに|又は|若しくは|について|場合の|ときの|する|した|及|の(?=[^の]*(?:条例|規程|要綱)$))/;
const PREFIX_OK = new Set(["上記","前記","後記","当該","現行","改正後","改正前","新","旧","同","本","各","前掲","前述","関係","特に","例","他"]);
const KANJI = /[一-龥ァ-ヶー]$/;
// 「労基則」「安衛則」のような規則の略称で、「法」を「則」に替えるだけでは題名に戻らないもの
const EXTRA = {安衛則:"労働安全衛生規則",労安則:"労働安全衛生規則",有機則:"有機溶剤中毒予防規則",特化則:"特定化学物質障害予防規則",酸欠則:"酸素欠乏症等防止規則",石綿則:"石綿障害予防規則",クレーン則:"クレーン等安全規則"};

export class Laws {
  constructor(raw, pending) {
    this.laws = raw.laws; this.shapeRaw = raw.shape; this.suppl = raw.suppl ?? {}; this.pending = pending ?? {}; this.cache = new Map();
    this.by = new Map(); this.max = 0;
    for (const [n, i, k] of raw.names) {
      if (!this.by.has(n)) this.by.set(n, []);
      this.by.get(n).push([i, k]);
      if (k < 3) this.max = Math.max(this.max, n.length);
    }
    raw.laws.forEach((l, i) => { // 題名のない法令は「昭和…第百七十五号（…法律）」の形なので、括弧の中の名前でも引く
      const m = /^[^（]+号（(.+)）$/.exec(l[1]);
      if (m) { if (!this.by.has(m[1])) this.by.set(m[1], []); this.by.get(m[1]).push([i, 0]); this.max = Math.max(this.max, m[1].length); }
    });
  }
  ids(name) {
    const h = (this.by.get(name) ?? []).filter((x) => x[1] < 3), best = Math.min(...h.map((x) => x[1]));
    return { ids: [...new Set(h.filter((x) => x[1] === best).map((x) => x[0]))], old: best === 2 };
  }
  title(i) { const t = this.laws[i][1]; return /^[^（]+号（(.+)）$/.exec(t)?.[1] ?? t; }
  /** 末尾に一致する最も長い法令名。「労基則」「労基令」は「労基法」の施行規則・施行令として読む */
  suffix(s) {
    for (let n = Math.min(this.max, s.length); n >= 2; n--) {
      const name = s.slice(-n), h = this.ids(name);
      if (h.ids.length) return { name, ...h };
      if (n <= 14 && name in EXTRA) return { name, ...this.ids(EXTRA[name]) };
      const m = n >= 3 && n <= 14 && /^(.+)(則|令)$/.exec(name);
      if (m && !/(規|総|原|法|省|府|政|命|訓|指)$/.test(m[1])) {
        const p = this.ids(m[1] + "法").ids;
        const q = p.length === 1 ? this.ids(this.title(p[0]) + (m[2] === "則" ? "施行規則" : "施行令")) : { ids: [] };
        if (q.ids.length === 1) return { name, ...q };
      }
    }
    return null;
  }
  sub(i, kind) { const h = this.ids(this.title(i) + kind).ids; return h.length === 1 ? h[0] : undefined; }
  byNumber(text) {
    const m = new RegExp(`(明治|大正|昭和|平成|令和)(元|${N})年(.+?)第(${N})号`).exec(text);
    if (!m) return null;
    return (this.by.get(`${m[1]}${m[2] === "元" ? 1 : toNum(m[2])}年${m[3]}第${toNum(m[4])}号`) ?? []).filter((x) => x[1] === 3).map((x) => x[0]);
  }
  shape(i) {
    let s = this.cache.get(i);
    if (!s) {
      const [arts, rng] = this.shapeRaw[i].split("|");
      s = { arts: new Map(), rng: (rng ?? "").split(",").filter(Boolean).map((r) => r.split("-").map(Number)) };
      for (const a of arts.split(";")) {
        const [k, n, items, del] = a.split(":");
        s.arts.set(k, n === "x" ? { gone: true } : { p: +n || 0, items: (items ?? "").split(",").map((x) => +x || 0), del: (del ?? "").split(",").filter(Boolean).map(Number) });
      }
      this.cache.set(i, s);
    }
    return s;
  }
  /** いまの法令にあるか。{ok} か {ok:false, why} */
  exists(i, art, p, item) {
    const s = this.shape(i), a = s.arts.get(art), n = +art.split("-")[0];
    if (s.rng.some(([x, y]) => n >= x && n <= y && (!a || a.gone))) return { ok: false, why: "deleted" };
    if (!a) return (this.suppl[i] ?? "").split(",").includes(art) ? { ok: true, suppl: true } : { ok: false, why: "article" }; // 労働基準法第136条のように、本則から続く番号で附則にある条
    if (a.gone) return { ok: false, why: "deleted" };
    if (p && p > Math.max(1, a.p)) return { ok: false, why: "paragraph", max: Math.max(1, a.p) };
    if (p && a.del.includes(p)) return { ok: false, why: "deleted" };
    const m = a.items[(p ?? 1) - 1] || 0;
    if (item && m && item > m) return { ok: false, why: "item", max: m };
    return { ok: true, noItems: !!item && !m };
  }
  /** 公布済みで施行前の改正のうち、この条・項・号を変える最初のもの */
  coming(i, art, p, item) {
    for (const [date, note, amend, num, url, ch] of this.pending[i] ?? []) {
      const a = ch[art], q = p ? ch[`${art}.${p}`] : undefined, r = item ? ch[`${art}.${p ?? 1}.${item}`] : undefined;
      const hard = (x) => x && x !== "c";
      const hit = hard(a) ? a : hard(q) ? q : hard(r) ? r : item ? r : p ? q : a;
      if (hit) return { date, note, amend, num, url, kind: hit[0], to: hit[0] === "m" ? hit.slice(2) : undefined };
    }
    return null;
  }
}

const half = (s) => s.replace(/[０-９]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0)).replace(/\r\n?/g, "\n");
const HEAD = /^[ 　\t]*(?:第[0-9〇一二三四五六七八九十百千]+[章節条]|[（(〔【○◯●・※①-⑳]|\d+[ 　．.、]|[一二三四五六七八九十]+[ 　、]|[ア-ン][ 　]|附則|別表|- ?\d+ ?-)/;
/** PDF から写した文章の、文の途中の改行と数字まわりの空白を詰める */
export function normalize(input) {
  const L = half(input).split("\n").filter((l) => !/^\s*(?:- ?\d+ ?-|\d{1,3})\s*$/.test(l)); let out = "";
  L.forEach((l, i) => {
    if (!i) { out = l; return; }
    const prev = L[i - 1].trimEnd(), cur = l.trimStart();
    const mid = /(?:第|第?[0-9]+[条項号]?の?|[、・及び又は])$/.test(prev) && /^[0-9条項号の第、]/.test(cur) && prev.length >= 15;
    const split = /第[0-9]*$/.test(prev) && /^[0-9条項号]/.test(cur) // 「第48」と「条の2」に分かれた行
      || /(?:法|法律|令|規則)[）)]?$/.test(prev) && /^第[0-9]+条(?:の[0-9]+)*(?:第|の規定|に|及び|又は|、)/.test(cur); // 法令名の後で折り返した行
    if (split || cur && prev.length >= 15 && !/[。」）)]$/.test(prev) && (mid || !HEAD.test(l))) out = out.trimEnd() + cur; else out += "\n" + l;
  });
  return out.replace(/(\d)[ 　]+(?=[条項号の])/g, "$1").replace(/(第)[ 　]+(?=\d)/g, "$1").replace(/([条項号の])[ 　]+(?=\d+(?:[条項号]|の\d))/g, "$1").replace(/([条項号])[ 　]+(?=第\d)/g, "$1");
}

/** 引用を取り出す。law=法令の番号, kind: law | own（この文書の中の条） | unknown | outside（条例・告示など）。
 *  bare=法令の名前がない「第○条」。base に法令の番号を渡すと、それをその法令の条として読む（渡さなければこの文書の中の条）。guess=base をもとに読んだもの */
export function extract(text, db, base) {
  const defs = []; // [位置, 略称, 法令の番号（-1=この文書や条例など, -2=改正前の法令）]
  for (const d of text.matchAll(DEFINE)) {
    const at = d.index, open = /[（(]/.test(text[at]) ? at : Math.max(text.lastIndexOf("（", at), text.lastIndexOf("(", at));
    if (open < 0 || at - open > 90) continue;
    const before = text.slice(Math.max(0, open - 200), open), inside = text.slice(open + 1, at);
    const h = db.suffix(before), num = db.byNumber(inside);
    const ids = h ? (h.ids.length > 1 && num ? h.ids.filter((i) => num.includes(i)) : h.ids) : num ?? [];
    const own = /(?:条例|規程|要綱|協定|契約)$/.test(before) && !h;
    const past = /^旧/.test(d[1]) || /改正前の[^、。]{0,60}$/.test(before);
    if (past) defs.push([at, d[1], -2]); else if (ids.length === 1) defs.push([at, d[1], ids[0]]); else if (own) defs.push([at, d[1], -1]);
  }
  // 同じ略称を表ごとに定め直す文書があるので、その位置より前でいちばん近い定めを使う
  const localAt = (pos) => { const m = new Map(); for (const [at, n, i] of defs) if (at < pos || !m.has(n)) m.set(n, i); return m; };
  const out = [], last = {}, lastEnd = {}; let prev, prevEnd = -1;
  // 「同法」は、直前に名前の出た法律を指す（条を引いていない名前も見る）。400 字より離れていれば決めない
  const sameAct = (s) => {
    const from = Math.max(0, s - 400, lastEnd["法"] ?? 0);
    for (let i = text.lastIndexOf("法", s - 1); i >= from; i = text.lastIndexOf("法", i - 1)) {
      const w = text.slice(Math.max(0, i - 80), i + (text[i + 1] === "律" ? 2 : 1)), h = /同法$/.test(w) ? null : db.suffix(w);
      if (h && (h.name.length >= 3 || !KANJI.test(w.slice(0, -h.name.length))) && h.ids.length === 1 && /法律?$/.test(db.title(h.ids[0]))) return h.ids[0];
      if (!h && /する法律$/.test(w)) return undefined; // 題名の分からない法律（「…の一部を改正する法律」など）のほうが近い
      if (i === 0) break;
    }
    return lastEnd["法"] !== undefined && s - lastEnd["法"] <= 400 ? last["法"] : undefined;
  };
  const subOf = { 令: "施行令", 政令: "施行令", 施行令: "施行令", 則: "施行規則", 規則: "施行規則", 省令: "施行規則", 施行規則: "施行規則" };
  // base があるときの、名前のない条と「令」「規則」だけの名前の読み方
  const ofBase = (n) => { const law = n ? db.sub(base, subOf[n]) : base; return law === undefined ? { kind: "unknown", name: n } : { kind: "law", law, name: n, guess: true }; };
  const nameless = (w) => base === undefined ? { kind: "own" } : /(?:旧|改正前)$/.test(w) ? { kind: "outside", name: "旧" } : ofBase(/(?:^|[^一-龥ァ-ヶー])(令|則)$/.exec(w)?.[1]);
  // 「12条の2\n～12条の4」のように、つなぎの記号の前後で折り返した列挙も続きとして読む
  const joined = (a, b) => { const g = text.slice(a, b); return GAP.test(g) || g.length < 12 && /[、､,，・･〜～~]|及び|又は|並びに|若しくは/.test(g) && !/\n[^\n]*\n/.test(g) && GAP.test(g.replace("\n", "")); };
  for (const m of text.matchAll(REF)) {
    if (!m[1] && !m[2] && (!/^\d+$/.test(m[3]) || /(?:[\d,，.．東西南北全計約各数]|残り|\d[ 　]*[、､,，・･〜～~-][ 　]*)$/.test(text.slice(Math.max(0, m.index - 12), m.index)) || /^[例約文件規]/.test(text.slice(m.index + m[0].length)))) continue; // 「民法709条」は読み、「全5条」「北3条」「平成27条例」は読まない
    const s = m.index, glued = !m[2] && /^項/.test(text.slice(s + m[0].length)) && /^((?:の\d+)*の\d)(\d+)$/.exec(m[4]); // 「899条の21項」は第899条の2第1項
    if (glued) { m[4] = glued[1]; m[0] = m[0].slice(0, -glued[2].length); }
    const t = TAIL.exec(text.slice(s + m[0].length)), end = s + m[0].length + t[0].length;
    const paragraph = t[1] ? toNum(t[1]) : undefined, item = t[2] ? toNum(t[2]) : undefined, itemSub = t[3] || undefined;
    const put = (c, start = s) => {
      const r = { start, end, raw: text.slice(start, end), paragraph, item, itemSub, ...c };
      out.push(r); prev = r; prevEnd = end;
      if ((r.kind === "unknown" || r.kind === "outside") && /法律?$/.test(r.name ?? "") && !/^同/.test(r.name)) { last["法"] = undefined; lastEnd["法"] = end; } // 分からない法律の後の「同法」を、その前の法律に結び付けない
      if (r.kind === "law" && !r.guess) { const T = db.title(r.law), K = /規則$/.test(T) ? "規則" : /令$/.test(T) ? "令" : "法"; last[K] = r.law; lastEnd[K] = end; }
    };
    if (m[1]) { if (prev) put({ kind: prev.kind, law: prev.law, name: prev.name, bare: prev.bare, guess: prev.guess, article: prev.article, via: "同条" }); continue; }
    const ns = [m[3], ...m[4].split("の").filter(Boolean)].map(toNum);
    if (ns.some((x) => !x)) continue;
    const article = ns.join("-"), lineStart = text.lastIndexOf("\n", s - 1) + 1;
    // 行の頭の「第3条　…」「（見出し）第3条」は、この文書自身の条
    if (!text.slice(lineStart, s).replace(/^[ 　\t]*(?:[（(][^（）()\n]{1,40}[）)])?[ 　\t]*/, "") && !t[0] && /^[ 　\t\n（(]/.test(text.slice(end, end + 1) || "\n")) { put({ kind: "own", article }); prev = { ...nameless(""), article, bare: true }; continue; }
    if (prev && joined(prevEnd, s)) { put({ kind: prev.kind, law: prev.law, name: prev.name, bare: prev.bare, guess: prev.guess, article }); continue; }
    let w = text.slice(Math.max(0, s - 160), s).trimEnd(), cut = s - (text.slice(0, s).length - text.slice(0, s).trimEnd().length);
    const paren = /[（(]([^（）()]{1,90})[）)]$/.exec(w); let num;
    if (paren) { w = w.slice(0, paren.index); cut -= paren[0].length; if (/告示|通達|基発|条例/.test(paren[1]) && !/以下「/.test(paren[1].split("条例")[0])) { put({ kind: "outside", article, name: w.replace(CUT, "") }, s); continue; } num = db.byNumber(paren[1]); }
    if (/の$/.test(w)) { w = w.slice(0, -1); cut--; }
    if (/[^「『][」』]$/.test(w)) { w = w.slice(0, -1); cut--; } // 「労働基準法」第36条
    const at = (name) => cut - name.length;
    let k = /同(法|令|規則)$/.exec(w);
    if (k) { const law = k[1] === "法" ? sameAct(at(k[0])) : last[k[1]]; put(law !== undefined ? { kind: "law", law, name: k[0], article } : { kind: "unknown", name: k[0], article }, at(k[0])); continue; }
    if (/附則$/.test(w)) { put({ kind: "outside", name: "附則", article }, at("附則")); continue; }
    if (/(?:この|(?<![一-龥ァ-ヶー])本)(?:法律?|政令|省令|規則|条例|規程|規約|要綱|契約|協定|告示|指針)$/.test(w)) { put({ kind: "own", article }); continue; }
    const h = db.suffix(w), local = localAt(s); let loc;
    const foreign = paren && /年.{1,40}第?.+号/.test(paren[1]) && !num?.length; // 番号が国の法令にない（法人の規則など）
    for (const [n, i] of local) if (w.endsWith(n) && (!loc || n.length > loc[0].length) && !(n.length === 1 && KANJI.test(w.slice(0, -1)))) loc = [n, i];
    k = /(施行令|施行規則)$/.exec(w);
    if (k && !(h && h.name.endsWith(k[1])) && !loc) {
      const head = w.slice(0, -k[1].length), sm = /同法?$/.exec(head); let par = sm ? sameAct(at(sm[0] + k[1])) : undefined, label = sm ? sm[0] + k[1] : k[1];
      if (!sm) { for (const [n, i] of local) if (i >= 0 && head.endsWith(n)) { par = i; label = n + k[1]; } const q = db.suffix(head); if (par === undefined && q?.ids.length === 1) { par = q.ids[0]; label = q.name + k[1]; } if (par === undefined && !KANJI.test(head)) par = base; }
      const law = par !== undefined ? db.sub(par, k[1]) : undefined;
      put(law !== undefined ? { kind: "law", law, name: label, article } : { kind: "unknown", name: label, article }, at(label)); continue;
    }
    if (foreign && (!h || h.name.length < 5 || loc && loc[0].length >= h.name.length)) { put({ kind: "outside", name: (LAWISH.exec(w)?.[1] ?? "").replace(CUT, ""), article }); continue; }
    if (loc && (!h || loc[0].length >= h.name.length)) { put(loc[1] === -2 ? { kind: "outside", article, name: loc[0] } : loc[1] < 0 ? { kind: "own", article, name: loc[0] } : { kind: "law", law: loc[1], name: loc[0], article }, at(loc[0])); continue; }
    const before = h ? w.slice(0, -h.name.length) : "", run = /[一-龥ァ-ヶー]+$/.exec(before)?.[0];
    if (h && !(run && !PREFIX_OK.has(run) && !PREFIX_OK.has(run.slice(-2)))) {
      const ids = h.ids.length > 1 && num ? h.ids.filter((i) => num.includes(i)) : h.ids;
      if (run === "旧" || /改正前の?$/.test(before)) put({ kind: "outside", name: "旧" + h.name, article }, at(h.name));
      else if (ids.length === 1) put({ kind: "law", law: ids[0], name: h.name, article, old: h.old, numberMismatch: !!num?.length && !num.includes(ids[0]) }, at(h.name));
      else put({ kind: "unknown", name: h.name, article }, at(h.name));
      continue;
    }
    k = base !== undefined && /(?:^|[^一-龥ァ-ヶー])(政令|規則|省令)$/.exec(w);
    if (k) { put({ ...ofBase(k[1]), article }, at(k[1])); continue; }
    const g = LAWISH.exec(w)?.[1].replace(CUT, "");
    if (g && g.length >= 2) put(/^(?:この|本)/.test(g) ? { kind: "own", article } : { kind: /(?:条例|規程|規約|要綱|指針|告示|通達|協定|契約|就業規則)$/.test(g) ? "outside" : "unknown", name: g, article }, at(g));
    else put({ ...nameless(w), article, bare: true });
  }
  return out;
}

/** 名前のよく出る法律。法令の名前がない「第○条」をどの法令の条として読むかの候補 */
export function candidates(text, db, max = 3) {
  const n = new Map();
  for (const m of text.matchAll(/法律?/g)) {
    const w = text.slice(Math.max(0, m.index - 80), m.index + m[0].length), h = db.suffix(w);
    const run = h && /[一-龥ァ-ヶー]+$/.exec(w.slice(0, -h.name.length))?.[0];
    if (h?.ids.length === 1 && (!run || run === "改正" || PREFIX_OK.has(run))) n.set(h.ids[0], (n.get(h.ids[0]) ?? 0) + 1);
  }
  return [...n].sort((a, b) => b[1] - a[1]).slice(0, max).map((x) => x[0]);
}

/** 1 件の判定。state: missing（いまの法令にない） | coming（施行予定の改正で動く） | ok | skip */
export function judge(c, db) {
  if (c.kind !== "law") return { state: "skip" };
  const e = db.exists(c.law, c.article, c.paragraph, c.item);
  if (!e.ok) return { state: "missing", ...e };
  const f = db.coming(c.law, c.article, c.paragraph, c.itemSub ? undefined : c.item);
  return f ? { state: "coming", ...f } : { state: "ok", noItems: e.noItems, suppl: e.suppl };
}
export const label = (a, p, i, sub) => { const [h, ...b] = a.split("-"); return `第${h}条${b.map((x) => "の" + x).join("")}${p ? `第${p}項` : ""}${i ? `第${i}号${sub ?? ""}` : ""}`; };
