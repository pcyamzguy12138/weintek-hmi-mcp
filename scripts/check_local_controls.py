# Source: pcyamzguy12138/weintek-hmi-mcp
"""Check that preview is independent of native assets and invalid local assets cannot be used."""
import os
from pathlib import Path
from unittest.mock import patch
from portable_weintek import engine,review,local_controls as lc

def check(folder):
    folder.mkdir();sample=Path(__file__).resolve().parents[1]/"examples/six-zone/request.json"
    with patch.dict(os.environ,WEINTEK_NATIVE_ASSET_DIR=str(folder)):
        design,_=review.prepare(engine.load(sample))
        kinds={o["kind"] for p in design["pages"] for o in p["objects"]}
        assert {"事件列表","趋势图"}<=kinds
        for kind,(name,_,size,*_) in lc.SPECS.items():
            dest=folder/name
            for bad in (None,bytes(size)):
                if bad is not None:dest.write_bytes(bad)
                try:lc.read(kind)
                except ValueError as ex:assert f"import {kind}" in str(ex)
                else:raise AssertionError(f"{kind} accepted a missing or invalid donor")
            try:lc.install(dest,kind)
            except ValueError:pass
            else:raise AssertionError(f"{kind} imported an unsupported record")
            assert dest.read_bytes()==bytes(size)
    print("通过：无原型可预览；缺失或损坏的原型仅在使用相应资源时被拒绝。")
