# Source: pcyamzguy12138/weintek-hmi-mcp
"""Optional engineer JSON sheet for native background drawings; legacy forms stay unchanged."""
import copy

SHEET="页面图元"
COLS=("窗口","顺序","名称","类型","X","Y","终点X","终点Y","宽","高","线宽","线色","填充")


def project(q):
    q=copy.deepcopy(q);rows=[]
    for p in q["页面"]:
        if not p.get("图元"):continue
        for j,s in enumerate(p.pop("图元"),1):
            line=s["类型"]=="直线";x,y=s["起点" if line else "位置"];u,v=s["终点" if line else "尺寸"]
            cells=dict(窗口=p["窗口"],顺序=j,名称=s["名称"],类型=s["类型"],X=x,Y=y)
            cells.update({"终点X":u,"终点Y":v} if line else {"宽":u,"高":v})
            for k in ("线宽","线色","填充"):
                if k in s:cells[k]=s[k]
            rows.append(cells)
    return q,rows


def restore(q,rows):
    if not isinstance(rows,list) or len(rows)>64*len(q["页面"]):raise ValueError("页面图元表行数无效")
    pages={p["窗口"]:p for p in q["页面"]};groups={}
    for r in rows:
        if not isinstance(r,dict) or r.keys()-set(COLS) or not {"窗口","顺序","名称","类型","X","Y"}<=r.keys():raise ValueError("图元表字段不符")
        r={k:v for k,v in r.items() if v!=""}
        w=r.get("窗口");j=r.get("顺序");k=r.get("类型");line=k=="直线"
        if w not in pages or "图元" in pages[w] or k not in ("直线","矩形") or type(j)!=int or not 1<=j<=64 or j in groups.setdefault(w,{}):
            raise ValueError("图元表窗口、顺序或类别无效")
        which=("终点X","终点Y") if line else ("宽","高")
        if not all(type(r.get(a))==int for a in ("X","Y",*which)) or set(r)&({"宽","高","填充"} if line else {"终点X","终点Y"}):raise ValueError("图元表几何字段不符")
        s={key:r[key] for key in ("名称","类型","线宽","线色","填充") if key in r}
        s["起点" if line else "位置"]=[r["X"],r["Y"]];s["终点" if line else "尺寸"]=[r[a] for a in which]
        groups[w][j]=s
    for w,g in groups.items():
        if set(g)!=set(range(1,len(g)+1)):raise ValueError("图元表顺序不连续")
        pages[w]["图元"]=[g[i+1] for i in range(len(g))]
    return q
