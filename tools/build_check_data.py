"""Data for check/index.html: names.json (laws, names, provision shapes), incoming.json (who cites an article), pending.json,
meta.json (dates).

    python tools/build_check_data.py SEARCH_DB PENDING.json check/data

PENDING.json comes from tools/build_check_pending.py. The date of the law data is read from data/release_stats.json."""
import sys,json,sqlite3,re,gzip,time
from pathlib import Path
from collections import defaultdict
db,pend,out=sys.argv[1],sys.argv[2],Path(sys.argv[3]); t0=time.time()
c=sqlite3.connect(db); c.execute("pragma query_only=1")
laws=c.execute("select law_id,title,promulgation_no,is_active,enforcement_date,law_type from laws order by law_id").fetchall()
ix={l[0]:i for i,l in enumerate(laws)}
K={"canonical":0,"abbrev":1,"alias":1,"old_name":2,"promulgation":3}
names=sorted({(n,ix[l],K[k]) for n,l,k in c.execute("select name,law_id,kind from law_names") if l in ix and n})
shape=defaultdict(dict); dele=defaultdict(set); rng=defaultdict(list)
kan={x:i for i,x in enumerate("〇一二三四五六七八九")}
def num(s):
    n=cur=0
    for ch in s:
        if ch in kan: cur=kan[ch]
        elif ch in "十百千": n+=(cur or 1)*{"十":10,"百":100,"千":1000}[ch]; cur=0
    return n+cur
for law,ty,a,p,i,title,txt in c.execute("select law_id,type,article_path,paragraph_num,item_path,title,substr(trim(text),1,3) from nodes where section='main' and type in('Article','Paragraph','Item') order by law_id,seq"):
    s=shape[law].setdefault(a,{})
    if ty=="Paragraph":
        s.setdefault(p,0)
        if txt=="削除":
            dele[law].add((a,p))
            m=re.fullmatch(r"第([一二三四五六七八九十百千]+)条から第([一二三四五六七八九十百千]+)条まで",title or "")
            if m: rng[law].append((num(m[1]),num(m[2])))
    elif ty=="Item" and i and p is not None: s[p]=max(s.get(p,0),int(i.split("-")[0]))
# 附則 whose article numbers go on from the main provisions (労働基準法 第122条-): 「労働基準法第136条」 means the article there
last={l:max((int(a.split("-")[0]) for a in s if a[0].isdigit()),default=0) for l,s in shape.items()}; grp=defaultdict(list)
for law,tag,a in c.execute("select law_id,suppl_tag,article_path from nodes where section='suppl' and type in('SupplArticle','SupplParagraph') and coalesce(suppl_amend_law_num,'')='' order by law_id,seq"):
    if a and a!="0" and a[0].isdigit(): grp[law,tag].append(a)
suppl=defaultdict(list)
for (law,_),a in grp.items():
    if 0<last.get(law,0)<int(a[0].split("-")[0]): suppl[law]+=a
def enc(law):
    o=[]
    for a,ps in shape[law].items():
        n=max(ps,default=0) or 0; d=[p for p in ps if (a,p) in dele[law]]
        o.append(a+":"+("x" if ps and len(d)==len(ps) else f"{n}:"+",".join(str(ps.get(q,0) or "") for q in range(1,n+1)).rstrip(",")+(":"+",".join(map(str,d)) if d else "")))
    return ";".join(o)+("|"+",".join(f"{a}-{b}" for a,b in rng[law]) if rng[law] else "")
json.dump({"laws":[[l[0],l[1],l[2] or "",l[3],l[4],l[5]] for l in laws],"names":[list(n) for n in names],"shape":[enc(l[0]) for l in laws],"suppl":{ix[l]:",".join(dict.fromkeys(a)) for l,a in sorted(suppl.items()) if l in ix}},open(out/"names.json","w",encoding="utf-8"),ensure_ascii=False,separators=(",",":"))
print("names",len(names),"suppl",len(suppl),round(time.time()-t0,1),"s",flush=True)
inc=defaultdict(lambda:defaultdict(set)); art=re.compile(r"^([^_]+)_a([0-9][0-9-]*)(?:_|$)")
for s,t in c.execute("select source,target from edges where rel='CITES' and confidence>=0.7"):
    if "_asup" in s or "_asup" in t: continue
    a,b=art.match(s),art.match(t)
    if a and b and (a[1],a[2])!=(b[1],b[2]) and a[1] in ix and b[1] in ix: inc[ix[b[1]]][b[2]].add((ix[a[1]],a[2]))
key=lambda a:[int(x) for x in a.split("-") if x]
J={}
for l,arts in inc.items():
    J[l]={}
    for a,S in arts.items():
        g=defaultdict(list)
        for s,x in S: g[s].append(x)
        J[l][a]=";".join(f"{s}:"+",".join(sorted(v,key=key)) for s,v in sorted(g.items()))
json.dump(J,open(out/"incoming.json","w",encoding="utf-8"),ensure_ascii=False,separators=(",",":"))
P=json.load(open(pend,encoding="utf-8")); json.dump({ix[l]:v for l,v in P["laws"].items() if l in ix and any(x[5] for x in v)},open(out/"pending.json","w",encoding="utf-8"),ensure_ascii=False,separators=(",",":"))
stats=json.loads((Path(__file__).resolve().parent.parent/"data"/"release_stats.json").read_text(encoding="utf-8"))
json.dump({"current":stats["egov_snapshot"],"pending":P["snapshot"]},open(out/"meta.json","w",encoding="utf-8"))
for f in sorted(out.glob("*.json")): b=f.read_bytes(); print(f.name,len(b)//1024,"KB, gzip",len(gzip.compress(b,6))//1024,"KB")
print("pairs",sum(len(x) for a in inc.values() for x in a.values()),round(time.time()-t0,1),"s")
