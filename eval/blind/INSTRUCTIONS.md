# What the readers were told

A translation of the instructions given to the three AI readers in rounds 4 to 7. The original is Korean:
[INSTRUCTIONS.ko.md](INSTRUCTIONS.ko.md). Earlier rounds had shorter versions of the same text; what was added later is
listed at the end. In the data files the Korean labels (`이 법령`, `본칙` …) are in English.

---

# Reading instructions

Write down **which provision of which law a citation refers to**, for citations in the text of Japanese laws. Decide from
the source text. Do not fill in from memory; if needed, look it up in the law texts in the `laws/` folder.

## What you receive

- A question file (JSONL, one question per line). `lawfile` is the text of the citing law. The texts of **other laws** named
  in the passage are in `laws/` too; find a file by title in `laws/_목록.txt` (the file name follows the tab). Each line of a
  law file is one provision, `[position] heading | text`. The files are large, so search them with Grep.
- Positions: `본칙 5-2 항3 호1` = main provisions, 第五条の二 第3項 第一号. `부칙#4(平成…法律第…号) 2 항1` = 第二条 第1項 of the fourth
  附則 (supplementary provisions) attached to that law; the act that made it is in brackets. Article `0` means main
  provisions or a 附則 with paragraphs but no articles. `[본칙 별표「別表第一」]` is the text of an annex or form. The first line
  `# title（number）` gives the title and number of the law. `제정문` is the enacting clause at the head of a law
  (「…の規定に基づき、…を次のように定める」).
- ` | ` in a passage separates table cells. A passage from a table comes with the sentence just before the table, which says
  how to read it, and the first row, which often holds the column names.
- **Do not open any file other than these instructions, the question file and `laws/`, and do not open the web.**

## How to write the target (all question files)

| Field | Value |
|---|---|
| `law` | `this law` if it is the law the sentence is in. Otherwise the full title (find the definition of short forms such as 「法」「令」「同法」「新法」 and write out the full title). In the 附則 of an amending act, `the amending act` if it is **an article of the amending act itself**. **Add the law number where the title alone does not tell the law from a current one**, as with partial-amendment acts, 整備法 and repealed laws: `会社更生法（昭和二十七年法律第百七十二号）`, `健康保険法等の一部を改正する法律（平成十八年法律第八十三号）` (copy the number from the place that defines it). Write the names of treaties, agreements and 告示 too. `unknown` if it cannot be found |
| `part` | `main`; `this suppl` (the 附則 block the sentence is in); `original suppl` (the 附則 from when the law was first made); `other suppl` (any other amending 附則). For the 附則 of another law, `original suppl` unless the text says otherwise |
| `art` | The article number in digits: 第五十六条の二 → `"56-2"`. `null` for a 附則 or main provisions with paragraphs but no articles, and for a whole law. For a group such as 前二条, the first and last: `"3~4"` |
| `para` | The paragraph number. `null` if it is not written (do not guess 1). For a group such as 前二項, `"1~2"` |
| `item` | The item number: 第十二号の二 → `"12-2"`. Several items: `"1~3"`. `null` if none. Do not write smaller units such as イ, ロ, (1) |
| `old` | `true` if it refers to the text before an amendment (「旧法第三条」「改正前の○○法第三条」), otherwise `false`. Write the current title of that law in `law` |

Rules for deciding:
- 前条 and 次条 are the articles just before and after in the same main provisions (or the same 附則 block). A branch number (の二) is
  an article of its own. The same goes for 前項, 次項, 前号 and 次号. A deleted (削除) article still counts as a place.
- 同条, 同項, 同号 and 同法 take up the citation just before them. Decide by the meaning of the sentence. Include the paragraph and
  item that follow, as in 前条第二項 or 同条第三項.
- 前各号 is all the preceding items (`"1~n"`).
- 「旧法」「新法」「旧令」「新規則」 without an article means the whole law. Find the definition (「改正前の○○法（以下「旧法」という。）」) in an earlier
  article of the same 附則, or else in the main provisions, write the full title, and leave `art` as `null`. Without a definition,
  decide from the context.
- In a list such as 「A法第三条、第五条及び第七条」 the later articles are A法's if the context says so. If they are this law's, write
  `this law`. Judge by the meaning of the sentence and the actual articles of both laws.
- A bare 「第N条」 in the 附則 of an amending act is one of three: an article of this law, which was amended (「改正後の第十条」「新法第十条」); an
  article of the amending act itself (第二条 in 「第二条の規定による改正後の」, 第三条 in 「この法律中第三条の規定は」); or an article of another law named
  before it (in 「第一条中A規則第三条の改正規定、第五条の改正規定」, 第五条 can be A規則's, or the amending act's own). Decide from the order of the
  numbers and the actual articles. If the question lists other laws that carry a 附則 of the same amending act, those are the laws the act
  amended. A passage that only lists amended articles without naming a law may mean one of them, so open the texts and check in which
  law those articles **actually exist**.
- In a 読み替え table (「次の表の上欄に掲げる○○法の規定中同表の中欄に掲げる字句は、下欄に掲げる字句に読み替える」) the provisions in the first column are
  ○○法's. Read a citation in the words to be replaced, or in the replacement, as it reads in the provision where those words stand
  (the provision in the first column). The words to be replaced (middle column) are in that provision today, so **open it in the law
  file** and see what they refer to.
- In a table that names a law in each row and provisions in the next column, a bare provision belongs to the law of its row (「この法律」 and
  「法」 are read from that law too).
- Bare provisions in the items, イ or ロ after 「次に掲げる○○法の規定」 are ○○法's.
- Parts of other words, such as 「第一項症」「第一号被保険者」「第二号様式」, are not citations.
- For a citation inside 「」 in a 読み替え clause (「第五条中「第三条」とあるのは「第八条」と」), write the provision it refers to where the text
  actually stands. For 第三条 in 「A法第五条中「第三条」とあるのは」, open 第五条 of A法 and see which law's 第三条 is written there (A法's, or that
  of another law named just before it).
- The provisions inside 「」 in an amending clause, 「第四条の改正規定（「第八条」を「第九条」に改める部分に限る。）」, are also text of the amended
  provision (第四条). Open the amended provision and see which law's article the citation is.

## Question file 1 (ids starting with P)

Write the target of the **one** citation marked ⟦ ⟧ in `text`. The mark may start at the article number, so look at the law name just
before it as well. If the marked text is not a citation, write `not a citation` in `law`.

Output: `{"id":"P001","law":"this law","part":"main","art":"56-2","para":1,"item":null,"old":false,"note":""}`

## Question file 2 (ids starting with R)

Write down **every citation of a provision** in `text`, in order (`ctx` is the context just before; read it, but do not list the
citations in it). If there is none, give an empty list.

List: every expression that refers to a particular 条, 項 or 号.
- `article`: 第N条 (with 第M項第K号 as one piece), 附則第N条, 附則第N項
- `relative`: 前条 次条 同条 前項 次項 同項 前号 次号 同号 前各号 前各項 前二項 前三条 and so on, with a following paragraph or item as one piece
  (同条第二項)
- `bare`: 第N項 or 第N号 with no article just before it (第二項 in 「第三条第一項及び第二項」, 第一項 in 「第一項の規定により」)

Do not list: 本条, 本項, この条, この項 (the provision itself); 各号 and 次の各号 (for 「第三条第一項各号」, only 第三条第一項); whole laws
(「○○法の規定」, 同法 with no article after it); chapters, sections and subsections (章, 節, 款); annexes and forms (別表, 様式); law numbers
(第二百二十六号 in 「昭和二十五年法律第二百二十六号」) and the numbers of rules.

For 「第三条から第五条まで」 list 第三条 and 第五条. List a group such as 前二項 once, with `para` as `"1~2"`. The old characters 條, 項, 號 and other
ways of writing numbers (第１条, 第二百條) are treated alike.

Output: `{"id":"R001","cites":[{"q":"第三条第一項","pre":"に規定する","kind":"article","quoted":false,"law":"this law","part":"main","art":"3","para":1,"item":null,"old":false}]}`
- `q`: the citation exactly as written (without the law name, only the article, paragraph and item). `pre`: about six characters just
  before `q` (empty at the start). `quoted`: `true` inside 「」 of a 読み替え or amending clause.

## Question file 3 (ids starting with A)

Write the **annex or form** that the text marked ⟦ ⟧ refers to.

Output: `{"id":"A001","law":"this law","part":"main","annex":"別表第一","old":false,"note":""}`
- `law`, `part` and `old` as above. For 「附則別表」 write `this suppl` (or `original suppl`) in `part`.
- `annex`: the name of the annex or form as written in the source (if a row of it is cited, as in 「法別表第一の三の項」, only the name of
  the annex: `別表第一`). Check it against the headings `별표「…」` in the law file.
- If 「様式」 is just the ordinary word for a format, write `not a citation` in `law`.

## How to write the answers

Write every id, in the order of the question file, one per line, in the answer file you were given. Do not produce answers in bulk with rules
or a program; read each sentence and decide. If a question is hard, give the reason briefly in `note`. If you need working files, make them only in
the folder you were given. When you have finished, check that the number of lines equals the number of questions.

---

## What earlier rounds did not have

- **Round 1**: nothing about tables, annexes or enacting clauses, and no question file 3. Law numbers were not asked for.
- **Rounds 1 and 2**: only the text of the citing law was sure to be in `laws/`; readers were not told to open the provision a quotation
  comes from. Readers shared one working folder.
- **Round 3**: the rule on 「旧法」「新法」 without an article, and the list of other laws that carry the same 附則, came in round 4.
