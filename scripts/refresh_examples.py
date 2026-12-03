# Source: pcyamzguy12138/weintek-hmi-mcp
"""Re-export the checked-in classified workbooks and pixel previews from their JSON inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from portable_weintek import engine,engineering_flow,xlsx_input

def main():
    root=Path(__file__).resolve().parents[1]/"examples"
    for workbook in sorted(root.rglob("*.xlsx")):
        d=workbook.parent;src=d/("input.json" if (d/"pack.json").exists() else "request.json")
        q=engine.load(src)
        with TemporaryDirectory(dir=d) as tmp:
            tmp=Path(tmp);out=tmp/"export.xlsx"
            xlsx_input.write(q,out,engineering_tables=True,feature_tables=True)
            if xlsx_input.read(out)!=q:raise ValueError("Workbook round-trip failed: "+str(src))
            out.replace(workbook)
            if (d/"preview.html").exists():
                args=dict(mode="prepare",workbook=str(workbook),dest=str(tmp/"review"))
                if (d/"pack.json").exists():args["pack_path"]=str(d/"pack.json")
                result=engineering_flow.run(args)
                if not result["ok"]:raise ValueError(result.get("blockers") or result.get("feasibility"))
                (d/"preview.html").write_bytes(Path(result["preview"]).read_bytes())
if __name__=="__main__":main()
