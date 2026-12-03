# Source: pcyamzguy12138/weintek-hmi-mcp
"""Page through a closed, exported EBPro event database; never opens a PLC connection."""
from contextlib import closing
from pathlib import Path
import sqlite3


def read(args):
    if "path" not in args or set(args)-{"path","limit","offset","text","active_only"}:raise ValueError("需指定导出的 event.db")
    p=Path(args["path"]).resolve(strict=True);limit=args.get("limit",50);offset=args.get("offset",0)
    msg=args.get("text","");active=args.get("active_only",False)
    if (p.suffix.lower()!=".db" or type(limit)!=int or not 1<=limit<=500 or type(offset)!=int or offset<0
            or not isinstance(msg,str) or type(active)!=bool):raise ValueError("历史文件或筛选条件无效")
    if p.with_name(p.name+"-wal").exists():raise ValueError("请先导出关闭并合并日志的完整事件库")
    with p.open("rb") as f:
        if f.read(16)!=b"SQLite format 3\0":raise ValueError("不是原生 SQLite 事件库")
    try:
        with closing(sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            types=dict(db.execute("SELECT name,type FROM sqlite_master WHERE name IN ('event','event_log')"))
            if types!={"event":"table","event_log":"table"}:raise ValueError("文件不是支持的事件库")
            db.row_factory=sqlite3.Row
            sql=('SELECT e.event_index AS id,d.language1 AS message,d.priority AS priority,'
                 'e."trigger_time@timestamp" AS triggered,e."recover_time@timestamp" AS recovered,'
                 'e.occurrence_count AS occurrences FROM event e JOIN event_log d USING(event_log_index) '
                 'WHERE instr(d.language1,?)>0 AND (?=0 OR e."recover_time@timestamp" IS NULL) '
                 'ORDER BY e.event_index DESC LIMIT ? OFFSET ?')
            rows=[dict(r) for r in db.execute(sql,(msg,int(active),limit+1,offset))]
    except sqlite3.Error as exc:raise ValueError("无法读取该版本的事件库："+str(exc)) from exc
    return dict(events=rows[:limit],nextOffset=offset+limit if len(rows)>limit else None,readOnly=True)
