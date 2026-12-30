"""Provision-level effect of amendments that are promulgated but not yet in force (main provisions only).

    python tools/build_check_pending.py RAW_XML_DIR YYYYMMDD OUT.json

Effect codes: x = the number disappears, d = becomes 「削除」, c = the text changes,
m:<new number> = (nearly) the same text moves to another number."""
import sys,json,re,time
from pathlib import Path
from difflib import SequenceMatcher
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict,Counter
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"src"))
from jlawcite.parser import list_law_versions,parse_law_xml,split_current_pending
RAW=Path(sys.argv[1]); ASOF=sys.argv[2]
ID=re.compile(r"_a([0-9][0-9-]*)(?:_p(\d+)(?:_i(\d+(?:-\d+)*))?)?$")
def state(p):
    recs,_,_=parse_law_xml(p); A=defaultdict(list); P=defaultdict(list); I={}
    for r in recs:
        if r.section!="main" or r.type not in("Paragraph","Item"): continue
        m=ID.search(r.id)
        if not m: continue
        a,p_,i=m.groups(); t=re.sub(r"\s+","",r.text or "")
        A[a].append(t); P[a+"."+p_].append(t)
        if i: I[f"{a}.{p_}.{i}"]=t
    return {k:"".join(v) for k,v in A.items()},{k:"".join(v) for k,v in P.items()},I
def sim(a,b):
    if a==b: return 1.0
    if not a or not b or min(len(a),len(b))/max(len(a),len(b))<.6: return 0.0
    a,b=a[:600],b[:600]; s=SequenceMatcher(None,a,b,autojunk=False)
    return s.ratio() if s.real_quick_ratio()>=.85 and s.quick_ratio()>=.85 else 0.0
def diff(O,N,scope):
    out={}
    dif=[k for k in O if O[k]!=N.get(k)]
    if not dif: return out
    cand=defaultdict(list)
    for k in N:
        if O.get(k)!=N[k]: cand[scope(k)].append(k)
    for k in dif:
        n=N.get(k)
        if n=="削除": out[k]="d"; continue
        if O[k]=="削除" or not O[k]: continue
        same=sim(O[k],n) if n else 0.0
        if same<.85 and len(O[k])>=20:
            best=max(((sim(O[k],N[c]),c) for c in cand[scope(k)] if c!=k),default=(0,None))
            if best[0]>=.85 and best[0]>same+.1: out[k]="m:"+best[1]; continue
        out[k]="x" if n is None else "c"
    return out
def job(a):
    law,cur,pend=a; prev=state(cur); out=[]
    for path,date,note,amend,num,url in pend:
        n=state(path); ch=diff(prev[0],n[0],lambda k:0)
        ch|=diff(prev[1],n[1],lambda k:k.split(".")[0]); ch|={k:"x" if k not in n[2] else "c" for k,t in prev[2].items() if n[2].get(k)!=t}
        out.append([date,note,amend,num,url,ch]); prev=n
    return law,out
if __name__=="__main__":
    t=time.time(); jobs=[]
    for law,vs in list_law_versions(RAW,RAW/"all_law_list.csv").items():
        c,p,ok=split_current_pending(vs,ASOF)
        if p and ok: jobs.append((law,c.xml_path,[(v.xml_path,v.enforcement_date,v.enforcement_note,v.amend_law_name,v.amend_law_num,v.url) for v in p]))
    jobs.sort(key=lambda j:-j[1].stat().st_size*(1+len(j[2])))
    with ProcessPoolExecutor(8) as ex: res=dict(ex.map(job,jobs))
    snap=json.loads((RAW/"_snapshot.json").read_text(encoding="utf-8"))["zip_csv_timestamp"][:10]
    json.dump({"snapshot":snap,"laws":dict(sorted(res.items()))},open(sys.argv[3],"w",encoding="utf-8"),ensure_ascii=False,separators=(",",":"))
    C=Counter((("para" if k.count(".")==1 else "item" if k.count(".")==2 else "article"),v[0]) for L in res.values() for x in L for k,v in x[5].items())
    print(len(res),"laws",sorted(C.items()),round(time.time()-t,1),"s")
