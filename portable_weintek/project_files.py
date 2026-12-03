# Source: pcyamzguy12138/weintek-hmi-mcp
"""Offline inventory of explicitly selected engineering files; never opens a device."""
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import struct

if __package__:from . import engine,native,runtime_records
else:import engine,native,runtime_records

SUFFIXES=set(".cmtp .cxob .emtp .exob .flbx .plb .db .sqlite .csv .xlsx .ebm .json".split())
MAX=64*1024*1024


def content(p):
    if not p.is_file() or p.stat().st_size>MAX:raise ValueError("选择单个不超过 64 MiB 的工程文件")
    return p.read_bytes()


def managed_bytes(p):
    if p.suffix.lower()==".cxob":return runtime_records.archive(p)[0],"runtime project"
    b=content(p)
    if p.suffix.lower()==".cmtp":return native.decode(b)[1],"supported CMTP payload"
    return b,"raw file"


def read(args):
    mode=args.get("mode");req=("mode","path")
    opts={"inventory":("offset","limit"),"structure":(),"diff":("other","limit"),
          "texts":("query","offset","limit"),"runtime-text":("query",),"csv":("limit","offset"),"database":("table","offset","limit")}
    if mode not in opts:raise ValueError("未知文件检查模式")
    engine.keys(args,req,opts[mode]);p=Path(args["path"]).resolve(strict=True)
    limit=args.get("limit",50);offset=args.get("offset",0)
    if type(limit)!=int or not 1<=limit<=500 or type(offset)!=int or offset<0:raise ValueError("无效分页")
    def page(rows):
        return dict(total=len(rows),items=rows[offset:offset+limit],nextOffset=offset+limit if offset+limit<len(rows) else None)
    if mode=="inventory":
        if not p.is_dir():raise ValueError("inventory 需要文件夹")
        rows=[]
        for path in p.rglob("*"):
            if path.is_file() and path.suffix.lower() in SUFFIXES and path.resolve().is_relative_to(p):
                if len(rows)>=20000:raise ValueError("文件数过多，请缩小工程目录")
                rows.append(dict(file=path.relative_to(p).as_posix(),kind=path.suffix.lower(),bytes=path.stat().st_size))
        return page(sorted(rows,key=lambda x:x["file"]))
    if mode=="csv":
        raw=content(p)
        try:s=raw.decode("utf-8-sig")
        except UnicodeDecodeError:s=raw.decode("gb18030")
        import io
        rows=csv.reader(io.StringIO(s,newline=""));headers=next(rows,[]);items=[];n=0
        for n,row in enumerate(rows,1):
            if len(row)!=len(headers):raise ValueError(f"第 {n+1} 行列数不符")
            if offset<n<=offset+limit:items.append(row)
        return dict(columns=headers,total=n,items=items,nextOffset=offset+limit if offset+limit<n else None)
    if mode=="database":
        if not p.is_file() or p.stat().st_size>512*1024**2:raise ValueError("需要本地已导出的小型 SQLite 库")
        if any(Path(str(p)+s).exists() for s in ("-wal","-journal")):raise ValueError("请使用已关闭且已完成检查点的数据库副本")
        db=sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            # Skip views, virtual tables and their shadow tables.
            names=sorted(r[1] for r in db.execute("PRAGMA main.table_list") if r[2]=="table" and not r[1].startswith("sqlite_"))
            if "table" not in args:return dict(tables=names)
            t=args["table"]
            if t not in names:raise ValueError("表不存在或不是普通实体表")
            quoted='"'+t.replace('"','""')+'"'
            cur=db.execute("SELECT * FROM "+quoted+" LIMIT ? OFFSET ?",(limit+1,offset))
            rows=cur.fetchall();fmt=lambda x:{"blobBytes":len(x),"sha256":hashlib.sha256(x).hexdigest()} if isinstance(x,bytes) else x
            return dict(table=t,columns=[v[0] for v in cur.description],items=[[fmt(v) for v in r] for r in rows[:limit]],nextOffset=offset+limit if len(rows)>limit else None)
        finally:db.close()
    b,scope=managed_bytes(p);proof=dict(scope=scope,bytes=len(b),sha256=native.digest(b))
    if mode=="structure":return dict(proof,fileBytes=p.stat().st_size,headerHex=b[:32].hex())
    if mode=="diff":
        other,other_scope=managed_bytes(Path(args["other"]).resolve(strict=True))
        if scope!=other_scope:raise ValueError("两个文件的比较层次不同")
        spans=[];count=0;start=None
        for i in range(max(len(b),len(other))+1):
            changed=i<max(len(b),len(other)) and (i>=min(len(b),len(other)) or b[i]!=other[i])
            if changed and start is None:start=i
            elif not changed and start is not None:
                count+=1
                if len(spans)<limit:spans.append(dict(offset=start,length=i-start))
                start=None
        return dict(proof,afterSha256=native.digest(other),afterBytes=len(other),differentRanges=count,ranges=spans,comparison="same offsets, not semantic object alignment")
    q=args.get("query","")
    if type(q)!=str or len(q)>1024:raise ValueError("搜索词格式错误")
    if mode=="runtime-text":
        if not q or scope!="runtime project":raise ValueError("请指定 CXOB 和非空的搜索文本")
        counts={enc:b.count(q.encode(enc)) for enc in ("utf-8","utf-16le")}
        return dict(proof,query=q,counts=counts,found=any(counts.values()),screenVerified=False)
    if scope!="supported CMTP payload":raise ValueError("texts 目前支持公开 CMTP 字符串记录")
    items=[];total=0;pos=0
    while (at:=b.find(native.MARK,pos))>=0:
        pos=at+3
        if pos>=len(b):break
        n=b[pos];pos+=1
        if n==255:
            if pos+2>len(b):break
            n=struct.unpack_from("<H",b,pos)[0];pos+=2
        end=pos+2*n
        try:s=b[pos:end].decode("utf-16le") if end<=len(b) else ""
        except UnicodeDecodeError:s=""
        if not s or not s.isprintable():continue
        pos=end
        if q.casefold() not in s.casefold():continue
        if offset<=total<offset+limit:items.append(dict(offset=at,text=s))
        total+=1
    return dict(proof,total=total,items=items,nextOffset=offset+limit if offset+limit<total else None,screenVerified=False)
