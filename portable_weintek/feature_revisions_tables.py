# Source: pcyamzguy12138/weintek-hmi-mcp
"""Source-derived transport artifacts and literal vendor-export comparisons.

Version-4 sampling layout follows the established single-channel transport.
The optional BIFF8 alarm sheet uses an explicitly selected public 29-column
vendor template. Neither format claims target-editor import acceptance.
"""
import csv
import io
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZipFile, ZIP_DEFLATED

if __package__:
    from .feature_revisions import managed, source, digest, stable, module
else:
    from feature_revisions import managed, source, digest, stable, module

ALARM_HEADER=["Category","Priority level","Address type","PLC name","Device type","System tag","User-defined tag",
              "Address","Index","Data Format","Enable","Set On","PLC name","Device type","System tag","User-defined tag",
              "Address","Index","Trigger condition","","Content","Label lib. enable","label lib. name","Font","Color",
              "Write Value","Sound lib. enable","Sound lib.","Item index"]
SAMPLE_HEADER=["Name","Device","Area","Address","Channel","DataType","PeriodMs","HistoryFile","Retention"]


def tsv(rows):
    for row in rows:
        for x in row:
            if isinstance(x,str) and (any(ord(c)<32 for c in x) or x.startswith(("=","+","-","@"))):
                raise ValueError("Unsafe TSV text; no spreadsheet formula interpretation allowed")
    buf=io.StringIO(newline="");csv.writer(buf,delimiter="\t",lineterminator="\r\n").writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def xlsx(rows):
    ns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    root=Element("worksheet",xmlns=ns);data=SubElement(root,"sheetData")
    for i,row in enumerate(rows,1):
        node=SubElement(data,"row",r=str(i))
        for j,v in enumerate(row):
            n=j+1;col=""
            while n:n,a=divmod(n-1,26);col=chr(65+a)+col
            cell=SubElement(node,"c",r=col+str(i),t="inlineStr")
            text=SubElement(SubElement(cell,"is"),"t");text.text=str(v)
            text.set("{http://www.w3.org/XML/1998/namespace}space","preserve")
    buf=io.BytesIO()
    with ZipFile(buf,"w",ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr("_rels/.rels",'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="book" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="sheet1" sheetId="1" r:id="sheet"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="sheet" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml",tostring(root,encoding="utf-8",xml_declaration=True))
    return buf.getvalue()


def v4(groups):
    rows=[["Version: 4"]]
    for g in groups:
        if (g["device"],g["area"])!=("Local HMI","LW"):
            raise ValueError("Version-4 transport is qualified only for direct Local HMI LW; use review-tsv for Modbus")
        binding=[g["device"],g["area"],"System Tag: Off","User-defined Tag: Off",str(g["address"]),"IDX: null"]
        rows.extend([["Data Sampling",g["name"]],["","Sample Mode","Time-based",str(g["periodMs"])+" ms"],
                     ["","","High Priority: Off"],["","Read Address",*binding],["","Data Record"],
                     ["","",g["channel"],"16-bit Unsigned","Left of decimal Pt. 4","Right of decimal Pt. 0","Leading zero Off",*binding],
                     ["","History File","USB Disk"],["","","Sync Status Address: Off"],["","","File Name",g["historyFile"]]])
    return rows


def sampling_rows(groups):
    return [SAMPLE_HEADER,*[[g[k] for k in ("name","device","area","address","channel","dataType","periodMs","historyFile","retention")] for g in groups]]


def literal_matrix(path):
    # Reuse the public full-cell reader, not its limited preview summaries.
    sheets,meta=module("field_exports_tables").read(path)
    if len(sheets)!=1:raise ValueError("Expected a single-sheet sampling export")
    s=next(iter(sheets.values()))
    rows=[]
    for r in range(1,s["rows"]+1):
        row=[s["cells"].get((r,c),"") for c in range(1,s["columns"]+1)]
        while row and row[-1]=="":row.pop()
        rows.append(row)
    if meta["unsupported"]:raise ValueError("Export reader has unsupported cells")
    return rows


def sample_check(args,groups,proofs):
    p=source(args["export_path"]);proofs[str(p)]=digest(p)
    expected=v4(groups);actual=literal_matrix(p)
    if not actual or actual[0]!=["Version: 4"]:
        raise ValueError("Independent sampling export is not the supported Version: 4 layout")
    checks=module("field_exports").Cells(200)
    checks.check("rows",len(expected),len(actual))
    for i in range(max(len(expected),len(actual))):
        a=expected[i] if i<len(expected) else [];b=actual[i] if i<len(actual) else []
        checks.check(f"row/{i+1}/columns",len(a),len(b))
        for j in range(max(len(a),len(b))):
            checks.check(dict(row=i+1,column=j+1),str(a[j]) if j<len(a) else None,b[j] if j<len(b) else None)
    # Check only actual source-decoded fields as native evidence. Default-only
    # transport settings must not acquire native authority from a matching XLSX.
    core=module("field_exports").Cells(200)
    starts=[i for i,r in enumerate(actual) if r[:1]==["Data Sampling"]]
    core.check("group-count",len(groups),len(starts))
    for g,i in zip(groups,starts):
        end=next((j for j in starts if j>i),len(actual));block=actual[i:end]
        def val(r,c):return block[r][c] if r<len(block) and c<len(block[r]) else None
        for location,want,r,c in (("name",g["name"],0,1),("periodMs",str(g["periodMs"])+" ms",1,3),
                                  ("device",g["device"],3,2),("area",g["area"],3,3),("address",str(g["address"]),3,6),
                                  ("channel",g["channel"],5,2),("dataType","16-bit Unsigned",5,3),
                                  ("historyFile",g["historyFile"],8,3)):
            core.check(g["name"]+"/"+location,want,val(r,c))
    stable(proofs)
    return dict(ok=False,status="partial" if core.result()["ok"] else "mismatch",files=proofs,
                coreNativeFieldsMatch=core.result()["ok"],nativeFieldComparison=core.result(),
                transportCellComparison=checks.result(),allExportCellsCompared=True,
                officialExportOriginVerified=False,independentProductionVerified=False,
                unsupportedSourceFields=["history storage selection","high priority flag","numeric display digits","sync-status setting"],
                note="Core source fields are decoded. Remaining transport defaults are not independently decoded or authenticated.",
                writtenToCMTP=False)


def alarm_rows(alarms,seed=None):
    rows=[ALARM_HEADER]
    for i,a in enumerate(alarms):
        row=list(seed) if seed else [""]*29
        row[:10]=[a["category"],("Low","Middle","High","Emergency")[a["level"]],"Word",a["device"],a["area"],"False","False",a["address"],"null","16-bit Unsigned"]
        row[10:]=["False","True","Local HMI","LB","False","False",0,"null","wd: "+a["condition"],a["threshold"],a["message"],"False","","Arial","0:0:0",0,"False","",i]
        rows.append(row)
    return rows


def run(args):
    _,_,view,proofs=managed(args);mode=args["mode"]
    if mode.startswith("sampling"):
        groups=view["sampling"]
        if "group" in args:groups=[g for g in groups if g["name"]==args["group"]]
        if not groups:raise ValueError("No matching native sampling groups")
        if mode=="sampling-check":return sample_check(args,groups,proofs)
        fmt=args["format"]
        if fmt=="review-tsv":rows=sampling_rows(groups);raw=tsv(rows);suffix=".tsv"
        elif fmt=="vendor-v4-xlsx":rows=v4(groups);raw=xlsx(rows);suffix=".xlsx"
        else:raise ValueError("Sampling supports review-tsv or vendor-v4-xlsx")
        details=dict(kind="sampling",groups=len(groups),nativeFieldsDecoded=True,
                     officialExportProduced=False,transportDefaultsNotNativeVerified=fmt=="vendor-v4-xlsx")
    else:
        if not view["alarms"]:raise ValueError("No native alarms to export")
        fmt=args["format"]
        if fmt=="review-tsv":
            if "vendor_template" in args:raise ValueError("vendor_template is only used with vendor-xls")
            rows=alarm_rows(view["alarms"]);raw=tsv(rows);suffix=".tsv"
        elif fmt=="vendor-xls":
            if "vendor_template" not in args:raise ValueError("Select an explicit public vendor XLS template")
            try:import xlrd,xlwt
            except ImportError as exc:raise ValueError("vendor-xls requires optional xlrd and xlwt") from exc
            template=source(args["vendor_template"]);proofs[str(template)]=digest(template)
            book=xlrd.open_workbook(file_contents=template.read_bytes(),on_demand=True)
            try:
                sheet=book.sheet_by_index(0)
                if sheet.ncols!=29 or sheet.nrows<2 or sheet.row_values(0)!=ALARM_HEADER:
                    raise ValueError("Only the public 29-column EventLogExample XLS profile is supported; not newer 179-column exports")
                rows=alarm_rows(view["alarms"],sheet.row_values(1))
            finally:book.release_resources()
            output=xlwt.Workbook();sheet=output.add_sheet("Sheet1")
            for r,row in enumerate(rows):
                for c,v in enumerate(row):sheet.write(r,c,v)
            buf=io.BytesIO();output.save(buf);raw=buf.getvalue();suffix=".xls"
            reread=xlrd.open_workbook(file_contents=raw)
            if [reread.sheet_by_index(0).row_values(i) for i in range(len(rows))]!=rows:
                raise ValueError("BIFF8 artifact cell reread mismatch")
        else:raise ValueError("Alarms support review-tsv or vendor-xls")
        details=dict(kind="alarms",alarms=len(view["alarms"]),nativeFieldsDecoded=True,
                     sourceComparedColumns=[0,1,2,3,4,7,9,18,19,20],
                     templateDefaultColumns=[5,6,8,10,11,12,13,14,15,16,17,21,22,23,24,25,26,27,28],
                     targetEditorFormatCompatibilityVerified=False,
                     note="29-column transport profile only; notification/label/font/sound defaults are not decoded native fields")
    dest=Path(args["dest"]).resolve()
    if dest.suffix.lower()!=suffix:raise ValueError("Use output suffix "+suffix)
    stable(proofs)
    with dest.open("xb") as f:f.write(raw)
    try:
        if suffix==".xlsx" and literal_matrix(dest)!=[[str(v) for v in row] for row in rows]:
            raise ValueError("Sampling XLSX reread mismatch")
        stable(proofs)
    except BaseException:
        dest.unlink(missing_ok=True);raise
    return dict(ok=True,path=str(dest),artifactSha256=digest(dest),format=fmt,files=proofs,
                writtenToCMTP=False,officialImportVerified=False,officialExportOriginVerified=False,
                sourceUnchanged=True,**details)
