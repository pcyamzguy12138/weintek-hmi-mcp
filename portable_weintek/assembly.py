# Source: pcyamzguy12138/weintek-hmi-mcp
"""One routing contract for public and explicitly installed site-local adapters."""
if __package__:
    from . import engine
else:
    import engine


class Assembler:
    def __init__(self, site_builders=None):
        self.site_builders=dict(site_builders or {})

    def build(self,args):
        engine.keys(args,("dest",),("request","request_path","template_path"))
        if ("request" in args)==("request_path" in args):
            raise ValueError("request 与 request_path 二选一")
        req=args["request"] if "request" in args else engine.load(args["request_path"])
        if not isinstance(req,dict) or not isinstance(req.get("母版"),str):
            raise ValueError("需求须指定母版")
        options={k:v for k,v in args.items() if k not in ("request","request_path")}
        key=req["母版"]
        if key in self.site_builders:
            if key in engine.profiles():
                raise ValueError("本地适配器与公共模板重名")
            return self.site_builders[key](req,**options)
        return engine.build({"request":req,**options})
