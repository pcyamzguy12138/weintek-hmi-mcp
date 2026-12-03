# Source: pcyamzguy12138/weintek-hmi-mcp
"""Public wrapper for extracted, reviewed generic official editor operations.

Every call starts a NEW process on a NEW copy. No attaching to, saving or
closing user editor windows. Modes are implemented but not presumed GUI
verified: see guiStatus in each receipt. Canvas insertion (#7) opens and closes
its own copy in one call; there is no external-session attachment API.
"""
import inspect
from pathlib import Path

if __package__:
    from . import vendor, editor_ops_guard as guard, interaction_io
else:
    import vendor, editor_ops_guard as guard, interaction_io


MODES={
    "features":"inspect_easybuilder_project_features",
    "history":"inspect_easybuilder_history_features",
    "objects":"list_easybuilder_screen_objects",
    "properties":"inspect_easybuilder_object_properties",
    "audit":"audit_easybuilder_windows",
    "edit":"modify_easybuilder_object_properties",
    "palette":"modify_easybuilder_image_palette",
    "clone-delete":"clone_or_delete_easybuilder_text_object",
    "macros-export":"export_easybuilder_macros",
    "macro-replace":"replace_easybuilder_macro_source",
    "addresses-find":"find_easybuilder_address_references",
    "addresses-replace":"replace_easybuilder_address_references",
    "text-edit":"modify_easybuilder_text_object",
    "windows":"inventory_easybuilder_windows",
    "text-edit-id":"modify_easybuilder_text_object_by_id",
    "canvas-insert":"insert",
}
FEATURE_IDS={7:"canvas-insert",52:"macros-export",53:"macro-replace",55:"addresses-find",
             56:"addresses-replace",59:"text-edit",64:"windows",67:"text-edit-id"}
LIMITATIONS=[
    "This migration has non-GUI contract tests, not new official editor acceptance.",
    "canvas-insert: only this call's new process/copy; no attach, external clipboard, groups, or unknown object types.",
    "canvas-insert: matching public layout index and source/index SHA pins required; TX/FK only.",
    "canvas-insert: expected_rect asserts EB paste placement; it does not auto-position or resize the object.",
    "canvas-insert: changed saved records/headers/descriptors are rejected; unknown official save variants are not normalized away.",
    "canvas-insert and clone-delete change the system clipboard only with allow_clipboard=true; restoration is not promised.",
    "macros-export exports compiled .ebm macros; uncompiled entries remain separately reported.",
    "macro/address replacement requires exact preconditions; missing devices, address types or matches are not inferred.",
    "OCR-dependent routes need optional installed RapidOCR and local models; no downloads or OCR success fallback.",
    "No device operations, user-window attachment, server registration or release packaging.",
]
SCHEMA=dict(type="object",required=["mode","project","dest"],properties={
    "mode":dict(enum=list(MODES)),"project":dict(type="string"),"dest":dict(type="string"),
    "expected_source_sha256":dict(type="string"),"executable_path":dict(type="string"),
    "options":dict(type="object"),"allow_clipboard":dict(type="boolean")},additionalProperties=False)
SCHEMA["properties"]["expected_source_sha256"]["pattern"]="^[a-fA-F0-9]{64}$"
SCHEMA["allOf"]=[
    {"if":{"properties":{"mode":{"const":"canvas-insert"}}},
     "then":{"required":["expected_source_sha256","allow_clipboard","options"],
             "properties":{"allow_clipboard":{"const":True}}}}]
EXAMPLES={
    "properties":dict(mode="properties",project="clean.cmtp",dest="new-properties",options=dict(window_id=10,object_id="SB_0",property_tab_index=0)),
    "audit":dict(mode="audit",project="clean.cmtp",dest="new-audit",options=dict(window_ids=[10,11],include_objects=True)),
    "features":dict(mode="features",project="clean.cmtp",dest="new-features"),
    "addresses-find":dict(mode="addresses-find",project="clean.cmtp",dest="new-find",
                          options=dict(device="Local HMI",address="100",address_type="LB")),
    "text-edit-id":dict(mode="text-edit-id",project="clean.cmtp",dest="new-text",
                        options=dict(window_id=10,object_id="TX_0",font_size=22)),
    "canvas-insert":dict(mode="canvas-insert",project="clean.cmtp",dest="new-canvas",
        expected_source_sha256="<CMTP sha256>",allow_clipboard=True,
        options=dict(index_path="layout-index.json",expected_index_sha256="<index sha256>",
            source_window=10,target_window=11,object_id="FK_5",expected_rect=[72,947,342,1015],transfer="cut")),
}


def implementation(mode):
    if mode=="canvas-insert":
        if __package__:from . import editor_ops_canvas as module
        else:import editor_ops_canvas as module
    else:
        if __package__:from . import editor_ops_native as module
        else:import editor_ops_native as module
    return getattr(module,MODES[mode])


def schemas():
    if __package__:from .editor_ops_specs import option_schemas
    else:from editor_ops_specs import option_schemas
    return dict(schema=SCHEMA,options={mode:str(inspect.signature(implementation(mode))) for mode in MODES},
                optionSchemas=option_schemas(),featureIds=FEATURE_IDS,examples=EXAMPLES,
                limitations=LIMITATIONS,
                notImplemented=["external live-session attachment", "arbitrary canvas object types beyond TX/FK",
                                "arbitrary non-text clone/delete in clone-delete mode"],
                dependencies=["Windows", "installed EasyBuilder Pro (discovered; no download)", "psutil", "pywin32", "pywinauto", "Pillow",
                              "optional RapidOCR + local models for OCR-dependent routes", "pycryptodome for canvas CMTP readback"],
                migratedButNotAutomaticallyVerified=list(MODES))


def run(args):
    if not isinstance(args,dict) or not {"mode","project","dest"}<=set(args) or set(args)-set(SCHEMA["properties"]):
        raise ValueError("Invalid editor operation arguments")
    mode=args["mode"]
    if mode not in MODES:raise ValueError("Editor mode is not implemented")
    source=Path(args["project"]).resolve(strict=True)
    digest=vendor.sha256(source)
    if "expected_source_sha256" in args and args["expected_source_sha256"].lower()!=digest:
        raise ValueError("Editor source hash pin differs")
    dest=Path(args["dest"]).resolve()
    executable=vendor.discover("EasyBuilder Pro.exe",args.get("executable_path"))
    if dest.exists() or dest.is_relative_to(executable.parent) or source.is_relative_to(dest):
        raise ValueError("Editor operation requires a new independent output directory")
    options=args.get("options",{})
    if not isinstance(options,dict) or set(options)&{"project_path","out_dir","executable_path","keep_open"}:
        raise ValueError("Use only this operation's declared options; no path overrides or keep-open")
    if mode in ("clone-delete","canvas-insert") and args.get("allow_clipboard") is not True:
        raise ValueError("Native transfer uses the system clipboard; explicit allow_clipboard is required")
    if mode=="canvas-insert" and "expected_source_sha256" not in args:
        raise ValueError("Canvas insertion requires an explicit source SHA256 pin")
    function=implementation(mode)
    inspect.signature(function).bind(source,dest,executable_path=executable,**options)
    if __package__:from .editor_ops_specs import validate_options
    else:from editor_ops_specs import validate_options
    validate_options(mode,options)
    if not guard.LOCK.acquire(blocking=False):raise ValueError("Another owned editor operation is active")
    report=dict(ok=False,operation=mode,source=str(source),sourceSha256=digest,
                guiStatus="migrated-not-yet-verified",fieldVerified=False,deviceActions=False)
    try:
        interaction_io.configure_dpi();guard.begin(executable,dest)
        report["nativeResult"]=function(source,dest,executable_path=executable,**options)
        report["ok"]=report["nativeResult"].get("ok") is True
        report["guiStatus"]="verified-for-this-call" if report["ok"] else "attempted-not-passed"
    except Exception as exc:report.update(error=f"{type(exc).__name__}: {exc}",guiStatus="attempted-not-passed")
    finally:
        errors=guard.end();guard.LOCK.release()
        if errors:report.update(ok=False,cleanupErrors=errors)
        report["sourceUnchanged"]=vendor.sha256(source)==digest
        if not report["sourceUnchanged"]:report.update(ok=False,error="Editor source changed")
    dest.mkdir(parents=True,exist_ok=True)
    return vendor.receipt(dest,"editor-operation",report)
