# Source: pcyamzguy12138/weintek-hmi-mcp
"""Full literal-cell comparison of independently selected export files."""
import csv
import io

if __package__:
    from .field_exports import Cells, digest, file, module, pairing, pair_level, unchanged
else:
    from field_exports import Cells, digest, file, module, pairing, pair_level, unchanged

MAX_CELLS=250000


def read(path,sheet=None):
    p=file(path);raw=p.read_bytes()
    if len(raw)>32*1024**2:raise ValueError("Table export exceeds 32 MiB")
    ext=p.suffix.lower();sheets={};unsupported=[]
    tables=module("file_audit_tables")
    if ext in (".csv",".tsv"):
        text,encoding=tables._decode(raw)
        if encoding=="utf-8-replacement" or "\0" in text:raise ValueError("Export text encoding not reliably decoded")
        if ext==".tsv":dialect=csv.excel_tab
        else:
            try:dialect=csv.Sniffer().sniff(text[:4096],delimiters=",;\t|")
            except csv.Error:dialect=csv.excel
        values={};width=0;count=0
        for count,row in enumerate(csv.reader(io.StringIO(text,newline=""),dialect,strict=True),1):
            width=max(width,len(row))
            if width>128 or count*width>MAX_CELLS:raise ValueError("Export exceeds 128 columns/250000 cell bounds")
            for col,v in enumerate(row,1):values[count,col]=v
        sheets["table"]=dict(rows=count,columns=width,cells=values)
        if sheet not in (None,"table"):raise ValueError("Delimited exports have a single sheet named table")
    elif ext==".xlsx":
        def sink(name,row,headers,cells,first):
            t=sheets.setdefault(name,dict(rows=0,columns=0,cells={}))
            t["rows"]=max(t["rows"],row);t["columns"]=max(t["columns"],len(cells))
            if row*t["columns"]>MAX_CELLS:raise ValueError("Worksheet extent exceeds 250000 cells")
            for col,v in enumerate(cells,1):t["cells"][row,col]=v
        meta=tables._xlsx(raw,p.name,0,row_sink=sink)
        for s in meta:
            sheets.setdefault(s["sheet"],dict(rows=0,columns=0,cells={}))
            if s["formula_count"]:raise ValueError("Formula cells are not independent literal export evidence")
            if s["external_workbook_relationships"]:raise ValueError("External workbook relationships unsupported")
        encoding="OOXML stored cell text; raw numeric/date serials, no display formatting"
    elif ext==".xls":
        try:import xlrd
        except ImportError as exc:raise ValueError("Legacy XLS requires optional xlrd; no string-candidate fallback") from exc
        book=xlrd.open_workbook(file_contents=raw,on_demand=True)
        try:
            for s in book.sheets():
                if s.ncols>128 or s.nrows*s.ncols>MAX_CELLS:raise ValueError("XLS exceeds cell bounds")
                values={}
                for r in range(s.nrows):
                    for c in range(s.ncols):
                        cell=s.cell(r,c)
                        values[r+1,c+1]=str(cell.value) if cell.ctype not in (xlrd.XL_CELL_EMPTY,xlrd.XL_CELL_BLANK) else ""
                sheets[s.name]=dict(rows=s.nrows,columns=s.ncols,cells=values)
        finally:book.release_resources()
        encoding="xlrd cached cell values"
        unsupported.append("XLS cached values do not prove absence of formulas; full literal-cell acceptance withheld")
    else:raise ValueError("Select CSV, TSV, XLSX or optional XLS export")
    if sheet is not None:
        if sheet not in sheets:raise ValueError("Selected sheet absent")
        sheets={"selected":sheets[sheet]}
    if sum(t["rows"]*t["columns"] for t in sheets.values())>MAX_CELLS:
        raise ValueError("Workbook exceeds total 250000 cells; no partial pass")
    return sheets,dict(encoding=encoding,unsupported=unsupported,selectedSheet=sheet,
                       scope="all selected stored cell text and rectangular extents; no style, formatting or merged-cell visual equivalence")


def compare(args):
    a,b=file(args["path"]),file(args["other"])
    if a.samefile(b):raise ValueError("Choose two independent export files")
    proofs={str(p):digest(p) for p in (a,b)}
    pairs=[pairing(p,args.get(k),args.get("source"),args.get("runtime")) for p,k in ((a,"left_receipt"),(b,"right_receipt"))]
    for pair in pairs:proofs.update(pair["files"])
    level=pair_level(pairs)
    if ("sheet" in args)!=("other_sheet" in args):raise ValueError("Specify both sheet selectors or neither")
    left,lmeta=read(a,args.get("sheet"));right,rmeta=read(b,args.get("other_sheet"))
    check=Cells(args.get("limit",100))
    check.check("workbook/sheets",list(left),list(right))
    union_cells=sum(max(left.get(n,{}).get("rows",0),right.get(n,{}).get("rows",0))*
                    max(left.get(n,{}).get("columns",0),right.get(n,{}).get("columns",0)) for n in left.keys()|right.keys())
    if union_cells>2*MAX_CELLS:raise ValueError("Combined comparison rectangle exceeds 500000 cells")
    for name in sorted(left.keys()|right.keys()):
        x=left.get(name,dict(rows=0,columns=0,cells={}))
        y=right.get(name,dict(rows=0,columns=0,cells={}))
        for k in ("rows","columns"):check.check(name+"/"+k,x[k],y[k])
        for r in range(1,max(x["rows"],y["rows"])+1):
            for c in range(1,max(x["columns"],y["columns"])+1):
                av=x["cells"].get((r,c),"") if r<=x["rows"] and c<=x["columns"] else None
                bv=y["cells"].get((r,c),"") if r<=y["rows"] and c<=y["columns"] else None
                check.check(dict(sheet=name,row=r,column=c),av,bv)
    unchanged(proofs)
    result=check.result();unsupported=lmeta["unsupported"]+rmeta["unsupported"]
    return dict(result,ok=result["ok"] and not unsupported and level["ok"],
                files=proofs,contentMatched=result["ok"],sourceUnchanged=True,independentFiles=True,
                kind=args.get("kind","general"),pairing=pairs,pairingLevel=level,unsupported=unsupported,
                formats=[lmeta,rmeta],nativeConfigurationCoverageVerified=False,
                officialExportOriginVerified=False,
                note="Cell equality is not proof of official export, same compiled build, sampling behavior or alarm execution")
