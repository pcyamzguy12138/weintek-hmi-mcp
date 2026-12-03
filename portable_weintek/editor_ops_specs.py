# Source: pcyamzguy12138/weintek-hmi-mcp
"""Portable option schemas and pre-GUI validation; no GUI or private imports."""
import inspect
import math
from pathlib import Path
import re
import types
import typing


def type_schema(annotation):
    origin=typing.get_origin(annotation)
    args=typing.get_args(annotation)
    if origin in (typing.Union,types.UnionType):return dict(anyOf=[type_schema(a) for a in args])
    if origin in (list,tuple):return dict(type="array",items=type_schema(args[0]) if args else {})
    if origin is dict:return dict(type="object")
    return {str:dict(type="string"),Path:dict(type="string"),int:dict(type="integer"),float:dict(type="number"),
            bool:dict(type="boolean"),type(None):dict(type="null")}.get(annotation,{})


def option_schemas():
    if __package__:from .editor_ops import MODES,implementation
    else:from editor_ops import MODES,implementation
    result={}
    for mode in MODES:
        function=implementation(mode);sig=inspect.signature(function)
        annotations=inspect.get_annotations(function,eval_str=True)
        props={};required=[]
        for name,parameter in sig.parameters.items():
            if name in ("project_path","out_dir","executable_path"):continue
            spec=type_schema(annotations.get(name,inspect.Parameter.empty))
            if parameter.default is inspect.Parameter.empty:required.append(name)
            elif isinstance(parameter.default,(str,int,float,bool)) or parameter.default is None:spec["default"]=parameter.default
            props[name]=spec
        if mode=="canvas-insert":
            props.update(index_path=dict(type="string",minLength=1),
                expected_index_sha256=dict(type="string",pattern="^[a-fA-F0-9]{64}$"),
                source_window=dict(type="integer",minimum=0,maximum=1999),target_window=dict(type="integer",minimum=0,maximum=1999),
                object_id=dict(type="string",pattern="^(TX|FK)_[0-9]+$"),
                expected_rect=dict(type="array",minItems=4,maxItems=4,items=dict(type="integer",minimum=0)),
                transfer=dict(enum=["copy","cut"],default="copy"),
                load_timeout=dict(type="number",exclusiveMinimum=0,maximum=300),
                dialog_timeout=dict(type="number",exclusiveMinimum=0,maximum=120))
        for name in ("expected_match_count",):
            if name in props:props[name].update(minimum=1)
        result[mode]=dict(type="object",properties=props,required=required,additionalProperties=False)
    return result


def check(value,spec,label):
    if "anyOf" in spec:
        for choice in spec["anyOf"]:
            try:check(value,choice,label);return
            except ValueError:pass
        raise ValueError("Invalid option type: "+label)
    kind=spec.get("type")
    valid={"string":isinstance(value,str),"integer":type(value) is int,
           "number":type(value) in (int,float) and math.isfinite(value),"boolean":type(value) is bool,
           "array":isinstance(value,(list,tuple)),"object":isinstance(value,dict),"null":value is None}
    if kind and not valid[kind]:raise ValueError("Invalid option type: "+label)
    if "enum" in spec and value not in spec["enum"]:raise ValueError("Unsupported option: "+label)
    if kind=="object":
        if not set(spec.get("required",[]))<=set(value):raise ValueError("Missing required options: "+label)
        properties=spec.get("properties",{})
        if spec.get("additionalProperties") is False and set(value)-set(properties):raise ValueError("Unknown options: "+label)
        for key,item in value.items():
            if key in properties:check(item,properties[key],label+"."+key)
    if kind=="array":
        if not spec.get("minItems",0)<=len(value)<=spec.get("maxItems",10**9):raise ValueError("Invalid option item count: "+label)
        for item in value:check(item,spec.get("items",{}),label+"[]")
    if kind=="string" and (len(value)<spec.get("minLength",0) or "pattern" in spec and not re.fullmatch(spec["pattern"],value)):
        raise ValueError("Invalid option text: "+label)
    if kind in ("integer","number") and (value<spec.get("minimum",-math.inf) or value>spec.get("maximum",math.inf)
            or "exclusiveMinimum" in spec and value<=spec["exclusiveMinimum"]):raise ValueError("Option outside range: "+label)


def validate_options(mode,options):
    check(options,option_schemas()[mode],mode)
