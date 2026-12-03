# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded reads of imported PLC symbol dictionaries, not caller-made JSON indexes.

Supported dialect: five byte-string root fields, 29/34-byte root trailers,
and typed member dictionaries in CMTP/CXOB respectively. Unknown variants fail.
No original project names, fixed table sizes or source-specific hashes are used.
"""
import re

if __package__:
    from .data_ops import source, sha, _module, page
else:
    from data_ops import source, sha, _module, page

ALIASES = dict(FLOAT32="REAL",FLOAT64="LREAL",INT16="INT",UINT16="UINT",INT32="DINT",UINT32="UDINT",
               INT8="SINT",UINT8="USINT",INT64="LINT",UINT64="ULINT")
PART = re.compile(r"([A-Za-z_]\w*)(?:\[(-?\d{1,10}(?:,-?\d{1,10})*)\])?",re.ASCII)
ARRAY = re.compile(r"(.+?)\[(-?\d+\.\.-?\d+(?:,-?\d+\.\.-?\d+)*)\]")


class Reader:
    def __init__(self,data,start,width):
        self.data,self.pos,self.width = data,start,width
        self.end = min(len(data),start+32*1024**2)

    def take(self,n):
        if not 0 <= n <= self.end-self.pos:
            raise ValueError("Symbol record exceeds bounded input")
        p = self.pos
        self.pos += n
        return self.data[p:self.pos]

    def num(self,n):
        return int.from_bytes(self.take(n),"little")

    def text(self):
        n = self.num(self.width)
        if n > 4096:
            raise ValueError("Oversize symbol string")
        return self.take(n).decode("ascii")


def parse(data,start,width):
    r = Reader(data,start,width)
    n = r.num(4)
    if not 1 <= n <= 10000:
        raise ValueError("Invalid root count")
    roots,groups,meta = {},{},{}
    for _ in range(n):
        tag,empty,name,comment,typ = (r.text() for _ in range(5))
        tail = r.take(29 if width == 1 else 34)
        if tag != "Tag" or empty or not name or not typ or name in roots or tail[:-4].strip(b"\0"):
            raise ValueError("Unsupported root fields/trailer")
        roots[name] = typ
        meta[name] = dict(comment=comment,rawTrailer=tail.hex())
    count = r.num(4)
    if not 1 <= count <= 10000:
        raise ValueError("Invalid type dictionary count")
    ref,total = None,0
    for _ in range(count):
        if width == 1:
            current = r.take(2)
            if current[1]<128 or ref is not None and current!=ref:
                raise ValueError("Unsupported type class reference")
            ref = current
        typ = r.text()
        if not typ or typ in groups or r.text() or width==2 and r.num(4):
            raise ValueError("Unsupported type header")
        fields = {}
        groups[typ] = fields
        n = r.num(4)
        total += n
        if n>50000 or total>200000:
            raise ValueError("Too many symbol members")
        for _ in range(n):
            classification = r.num(4) if width==2 else None
            name,decl,empty = r.text(),r.text(),r.text()
            raw = r.take(20)
            if not name or not decl or name in fields or empty:
                raise ValueError("Unsupported member fields")
            fields[name] = dict(declaredType=decl,rawMetadata=raw.hex(),classification=classification)
    if any(t not in groups for t in roots.values()):
        raise ValueError("Unresolved root type")
    return dict(roots=roots,groups=groups,rootMetadata=meta,offset=start,end=r.pos,encodingWidth=width)


def read(path):
    p = source(path)
    raw = p.read_bytes()
    if p.suffix.lower()==".cmtp":
        data = _module("native").decode(raw)[1]
        width,anchor = 1,b"\x03Tag\0"
    elif p.suffix.lower()==".cxob":
        data = _module("runtime_records").archive(p)[0]
        width,anchor = 2,b"\x03\0Tag\0\0"
    else:
        raise ValueError("Supply actual CMTP or CXOB, not a JSON symbol index")
    matches=[]
    at,attempts = 0,0
    while (at:=data.find(anchor,at))>=0:
        pos = at-4
        at += len(anchor)
        attempts += 1
        if attempts>10000:
            raise ValueError("Too many symbol candidates")
        if pos<0:
            continue
        try:
            matches.append(parse(data,pos,width))
        except (ValueError,UnicodeError):
            continue
    if len(matches)!=1:
        raise ValueError("Imported symbol layout unsupported/absent/ambiguous; validated dictionaries="+str(len(matches)))
    if p.read_bytes()!=raw:
        raise ValueError("Input changed during read")
    return dict(matches[0],sourceSha256=sha(raw),kind=p.suffix.lower(),
                evidence="actual imported binary symbol dictionary; structural validation only")


def canonical(index):
    return (index["roots"],{t:{n:v["declaredType"] for n,v in fields.items()} for t,fields in index["groups"].items()})


def resolve(index,address,expected=None):
    if not isinstance(address,str) or len(address)>512 or not 1<=len(parts:=address.split("."))<=32:
        raise ValueError("Invalid symbol path")
    current = index["roots"].get(parts[0])
    if current is None:
        return dict(ok=False,status="missing_root",address=address)
    decl=current
    for step,part in enumerate(parts[1:]):
        m = PART.fullmatch(part)
        if not m:
            return dict(ok=False,status="invalid_member_path",address=address)
        member = index["groups"].get(current,{}).get(m[1])
        if member is None:
            return dict(ok=False,status="missing_member_or_unsupported_type",address=address,containerType=current,member=m[1])
        decl = member["declaredType"]
        arr = ARRAY.fullmatch(decl)
        current=decl
        if m[2] is not None:
            if not arr:
                return dict(ok=False,status="not_array",address=address,declaredType=decl)
            bounds=[tuple(map(int,x.split(".."))) for x in arr[2].split(",")]
            values=list(map(int,m[2].split(",")))
            if len(bounds)!=len(values) or any(not lo<=v<=hi for (lo,hi),v in zip(bounds,values)):
                return dict(ok=False,status="array_bounds_mismatch",address=address,declaredType=decl)
            current=arr[1]
        elif arr and step<len(parts)-2:
            return dict(ok=False,status="array_index_required",address=address,declaredType=decl)
    target = ALIASES.get(expected,expected)
    ok = expected is None or target==current
    return dict(ok=ok,status="name_only" if expected is None else "type_match" if ok else "type_mismatch",
                address=address,declaredType=decl,resolvedType=current,expectedType=expected)


def run(args):
    if "address" in args and "type_name" in args or "expected_type" in args and "address" not in args:
        raise ValueError("Use address or type_name; expected_type requires address")
    if "address" in args and any(k in args for k in ("query","limit","offset")):
        raise ValueError("Single-address resolution does not accept filtering/pagination")
    index=read(args["path"])
    proof={k:index[k] for k in ("sourceSha256","kind","evidence","offset","end")}
    proof.update(rootCount=len(index["roots"]),typeCount=len(index["groups"]),
                 memberCount=sum(map(len,index["groups"].values())),writtenToCMTP=False,
                 livePLCVerified=False,accessRightsVerified=False,pairCompared=False)
    if "other" in args:
        other=read(args["other"])
        if other["kind"]==index["kind"]:
            raise ValueError("Pair evidence requires CMTP plus CXOB")
        proof.update(pairCompared=True,otherSha256=other["sourceSha256"],pairMatch=canonical(index)==canonical(other))
        if not proof["pairMatch"]:
            return dict(proof,ok=False,status="symbol_pair_mismatch")
    if "address" in args:
        resolution=resolve(index,args["address"],args.get("expected_type"))
        return dict(proof,ok=resolution["ok"],resolution=resolution)
    if "type_name" in args:
        typ=args["type_name"]
        if typ not in index["groups"]:
            raise ValueError("Type not found in imported dictionary")
        rows=[dict(name=n,**v) for n,v in index["groups"][typ].items()]
    else:
        rows=[dict(name=n,declaredType=t,**index["rootMetadata"][n]) for n,t in index["roots"].items()]
    return dict(proof,**page(rows,args))
