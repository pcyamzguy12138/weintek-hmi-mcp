# Source: pcyamzguy12138/weintek-hmi-mcp
"""Compare embedded macro sources and exercise generated scalar macros in isolated memory."""
import ast
import operator
import re
from pathlib import Path
from tempfile import TemporaryDirectory
if __package__:from . import engine,handoff,runtime_records,source_view
else:import engine,handoff,runtime_records,source_view

ID=r"[a-zA-Z_][a-zA-Z_0-9]{0,63}"
BINARY={ast.Add:operator.add,ast.Sub:operator.sub,ast.Gt:operator.gt,ast.GtE:operator.ge,ast.Lt:operator.lt,ast.LtE:operator.le,ast.Eq:operator.eq,ast.NotEq:operator.ne}
RANGES={"short":(-32768,32767),"unsigned short":(0,65535),"int":(-2147483648,2147483647),"unsigned int":(0,4294967295)}


def expr(s):
    n=ast.parse(s.replace("<>","!=").strip(),mode="eval");nodes=list(ast.walk(n))
    allowed=(ast.Expression,ast.Constant,ast.Name,ast.Load,ast.BoolOp,ast.And,ast.Or,ast.UnaryOp,ast.USub,ast.Compare,ast.BinOp,*BINARY)
    if len(nodes)>100 or any(not isinstance(i,allowed) or isinstance(i,ast.Constant) and type(i.value)!=int or isinstance(i,ast.Compare) and len(i.ops)!=1 for i in nodes):
        raise ValueError("不是受支持的整数/布尔表达式："+s)
    return n.body


def evaluate(n,env):
    if isinstance(n,ast.Name):return {"true":True,"false":False}[n.id] if n.id in ("true","false") else env[n.id]
    if isinstance(n,ast.Constant):return n.value
    if isinstance(n,ast.UnaryOp):
        a=evaluate(n.operand,env)
        if type(a)!=int:raise ValueError("负号只可用于整数")
        return -a
    if isinstance(n,ast.BoolOp):
        vals=[evaluate(x,env) for x in n.values]
        if any(type(x)!=bool for x in vals):raise ValueError("逻辑表达式要求布尔量")
        return all(vals) if isinstance(n.op,ast.And) else any(vals)
    a=evaluate(n.left,env)
    if isinstance(n,ast.Compare):
        b=evaluate(n.comparators[0],env)
        if type(a)!=type(b):raise ValueError("模型不执行隐式类型转换")
        return BINARY[type(n.ops[0])](a,b)
    b=evaluate(n.right,env)
    if type(a)!=int or type(b)!=int:raise ValueError("加减法只接受整数")
    return BINARY[type(n.op)](a,b)


def checked(dtype,v):
    if dtype=="bool" and type(v) is bool:return v
    if dtype in RANGES and type(v) is int and RANGES[dtype][0]<=v<=RANGES[dtype][1]:return v
    raise ValueError(f"{dtype} 值越界或类型不符：{v}")


def parse(body):
    lines=[s.strip() for s in body.splitlines() if s.strip()]
    if not 2<=len(lines)<=512 or lines[0]!="macro_command main()" or lines[-1]!="end macro_command":raise ValueError("非受支持的宏体")
    ops=[];stack=[]
    for l in lines[1:-1]:
        if m:=re.fullmatch(rf'(bool|(?:unsigned )?(?:short|int)) ({ID}) = (.+)',l):ops.append(("decl",m[1],m[2],expr(m[3])))
        elif m:=re.fullmatch(rf'(GetData|SetData)\(\s*({ID}),\s*"([^"\r\n]+)",\s*(LW|LB|[0134]x),\s*(\d+),\s*1\)',l):
            ops.append(("io",m[1],m[2],"/".join(m.groups()[2:])))
        elif m:=re.fullmatch(rf'({ID}) = RecipeGetData\(({ID}),\s*"({ID})\.({ID})",\s*({ID})\)',l):ops.append(("recipe",*m.groups()))
        elif m:=re.fullmatch(r'if (.+) then',l):ops.append(["if",expr(m[1]),None]);stack.append([len(ops)-1,[],False])
        elif l=="else" or (m:=re.fullmatch(r'else if (.+) then',l)):
            if not stack or stack[-1][2]:raise ValueError("无匹配的 if 分支")
            frame=stack[-1];frame[1].append(len(ops));ops.append(["jump",None]);ops[frame[0]][2]=len(ops)
            if l=="else":frame[2]=True
            else:frame[0]=len(ops);ops.append(["if",expr(m[1]),None])
        elif l=="end if":
            if not stack:raise ValueError("无匹配的 if")
            n,jumps,has_else=stack.pop()
            if not has_else:ops[n][2]=len(ops)
            for j in jumps:ops[j][1]=len(ops)
        elif m:=re.fullmatch(rf'({ID}) = (.+)',l):ops.append(("set",m[1],expr(m[2])))
        else:raise ValueError("该语句不在公共整数宏模型范围："+l)
    if stack:raise ValueError("未关闭的条件")
    return ops


def execute(ops,mem,streams,tables):
    env={};types={};trace=[];writes={};i=0
    def assign(key,v):env[key]=checked(types[key],v)
    while i<len(ops):
        op,*a=ops[i];i+=1
        if op=="decl":
            dt,k,n=a
            if k in env:raise ValueError("重复声明变量："+k)
            types[k]=dt;assign(k,evaluate(n,env))
        elif op=="if":
            value=evaluate(a[0],env)
            if type(value)!=bool:raise ValueError("if 条件须为布尔量")
            if not value:i=a[1]
        elif op=="jump":i=a[0]
        elif op=="set":assign(a[0],evaluate(a[1],env))
        elif op=="recipe":
            ok,key,table,field,index=a;idx=env[index];rows=tables[table]
            valid=type(idx)==int and 0<=idx<len(rows) and field in rows[idx]
            assign(ok,valid)
            if valid:assign(key,rows[idx][field])
            trace.append(dict(action="RecipeGetData",table=table,field=field,index=idx,ok=valid))
        else:
            action,k,ref=a
            if action=="GetData":
                if ref in streams:
                    if not streams[ref]:raise ValueError("顺序读取样本已用尽："+ref)
                    mem[ref]=streams[ref].pop(0)
                if ref not in mem:raise ValueError("缺少显式内存输入："+ref)
                assign(k,mem[ref])
            else:mem[ref]=writes[ref]=env[k]
            trace.append(dict(action=action,address=ref,value=env[k]))
    return dict(writes=writes,trace=trace)


def run(args):
    engine.keys(args,("project","runtime","compile_receipt"),("index","mode","macro","dest","cases"))
    v=source_view.inspect(args["project"],args.get("index"))
    pair=handoff.compile_pair(args["project"],args["runtime"],args["compile_receipt"])
    raw,meta=runtime_records.archive(args["runtime"])
    if meta["runtimeSha256"]!=pair["runtimeSha256"] or v["sourceSha256"]!=pair["sourceSha256"]:raise ValueError("读取时源文件或运行包发生变化")
    src={m["name"]:m for m in v["macros"]};rt={m["name"]:m for m in runtime_records.macros(raw)}
    norm=lambda s:s.replace("\r\n","\n").strip()
    if set(src)!=set(rt) or any(m["id"]!=rt[k]["id"] or norm(m["body"])!=norm(rt[k]["sourceText"]) for k,m in src.items()):raise ValueError("源文件与运行包的宏源码或序号不同")
    proof=dict(sourceSha256=pair["sourceSha256"],runtimeSha256=pair["runtimeSha256"],comparedMacros=len(rt),deviceActions=False,vendorExecution=False)
    if args.get("mode","sources")=="sources":
        if "cases" in args:raise ValueError("cases 用于 model 模式")
        if "macro" in args and args["macro"] not in rt:raise ValueError("宏不存在")
        rows=[x for k,x in rt.items() if "macro" not in args or k==args["macro"]]
        if "dest" in args:
            out=Path(args["dest"]).resolve()
            if out.exists():raise ValueError("导出须为新目录")
            out.parent.mkdir(parents=True,exist_ok=True)
            with TemporaryDirectory(dir=out.parent) as temp:
                d=Path(temp)/"macros";d.mkdir()
                for x in rows:(d/f"macro-{x['id']:03d}.txt").write_bytes(x["sourceText"].encode())
                d.rename(out)
        return dict(proof,items=rows)
    if args["mode"]!="model" or "macro" in args or "dest" in args:raise ValueError("model 接受 cases；每一步用 macro 指定宏")
    cases=args.get("cases")
    if not isinstance(cases,list) or not 1<=len(cases)<=32:raise ValueError("需要 1~32 个内存用例")
    result=[];programs={};tables={t["name"]:t["records"] for t in v["recipes"]}
    for c in cases:
        engine.keys(c,("inputs","steps"),("expected","streams"))
        mem=dict(c["inputs"]);streams={k:list(a) for k,a in c.get("streams",{}).items()};steps=[]
        if not isinstance(c["steps"],list) or not 1<=len(c["steps"])<=32:raise ValueError("每个用例需要 1~32 步")
        for step in c["steps"]:
            engine.keys(step,("macro","expectedWrites"));name=step["macro"]
            if name not in programs:programs[name]=parse(rt[name]["sourceText"])
            got=execute(programs[name],mem,streams,tables)
            got.update(macro=name,ok=type(step["expectedWrites"])==dict and sorted((k,type(y),y) for k,y in got["writes"].items())==sorted((k,type(y),y) for k,y in step["expectedWrites"].items()))
            steps.append(got)
        final={k:mem[k] for k in c.get("expected",{}) if k in mem}
        result.append(dict(steps=steps,final=final,ok=all(s["ok"] for s in steps) and set(final)==set(c.get("expected",{})) and all(type(y)==type(c["expected"][k]) and y==c["expected"][k] for k,y in final.items())))
    return dict(proof,ok=all(c["ok"] for c in result),cases=result,scope="in-memory scalar integer/boolean macros only; no PLC, file writes or official macro execution")
