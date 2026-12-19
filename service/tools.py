from datetime import datetime 
from pathlib import Path 
from service import kb_store,answer_cache
import json
from service import tags
from service.permissions import can_write_chunk


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_kb",
            "description": "在项目文档里检索相关段落。问到项目结构、代码、部署、配置时才用；问时间、寒暄、通用知识不要用。已知具体章节标题、要读整节全文时不要用这个，改用 read_section",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "检索关键词，一句话，别带标点"}},   
                "required": [ "query"]     
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "now",
            "description": "这个工具用来查当前时间,问到现在几点，今天几号才用，其它不要调。",
            "parameters": {
                "type": "object",
                "properties": { },   
                "required": []       
            }
        }
    },
      {
            "type": "function",
            "function": {
                "name": "read_section",
                "description": "已知章节标题、要读整节全文时用。不知道标题、只模糊找相关内容时用 search_kb。",
                "parameters": {
                    "type": "object",
                    "properties": {  "title": {"type": "string", "description": "章节标题原文，例如「三、启动」。只写标题，不要带问题或标点"}},   
                    "required": ["title"]       
                }
            }
        }
    
]

class ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code=code
        self.message=message


OUT_DIR = Path(__file__).resolve().parent.parent / "out_readme"
def now(_: str = "",user=None) -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def search_kb(query: str,user=None) -> str:
    dept = (user or {}).get("dept", "tech")
    hits = kb_store.search(query, 3, OUT_DIR, {"dept": dept})
    if not hits:
        return("知识库没有检索到相关内容")
    text="\n\n".join(f"[#{h['index']}] {h['text']}" for h in hits)
    if(len(text)>300):
        return (text[:300]+"已截断...")
    return text

def read_section(title:str,user=None)-> str:
    meta = json.loads((OUT_DIR / "kb_meta.json").read_text(encoding="utf-8"))#meta是13 个块
    head0 = meta[0]["text"].split("\n", 1)[0]#head0是第一行
    if len(head0) > 60 or "。" in head0:
      return "这个库没有章节结构（可能是 pdf 按页切的），请改用 search_kb"
    hits=[]
    for b in meta:
      head = b["text"].split("\n", 1)[0]       # 第一行就是标题
      if title in head or head in title:      # 两个方向都要试
        hits.append(b) 
    if not hits:
      return f"没有找到标题包含「{title}」的章节"
    return "\n\n".join(f"[#{b['index']}] {b['text']}" for b in hits)
#这行一个 join 就把「命中一条」和「命中多条」都处理了：一条就是它自己，多条会用两个换行隔开，
#每条前面带 [#块号]，模型能看出这是哪几块


TOOLS = {"search_kb": search_kb, "now": now,"read_section":read_section}

def _propose_update_tag(args, user):
   index=args["index"]
   tag=args["tag"]
   action=args.get("action")
   if action not in ("add","remove"):
      raise ToolError("BAD_ARGS", "action只能为add或remove")
   meta = json.loads((OUT_DIR / "kb_meta.json").read_text(encoding="utf-8"))
   chunk = None
   for b in meta:
     if b["index"] == index:
        chunk = b
   if chunk is None or not can_write_chunk(user,chunk):
      raise ToolError("FORBIDDEN", "无权修改该块，本次操作未执行，请勿重试。")
   return tags.update_tag(index,tag,action)
def _commit_update_tag(args, user, diff):
   tags.set(diff["index"], diff["after"])
   return diff["summary"]

def _propose_update_chunk(args, user):
   """写前预检：校验参数组合与字段级权限，返回待确认 diff，不写盘。"""
   index = args["index"]
   text = args.get("text")
   acl = args.get("acl")
   if text is None and acl is None:
      raise ToolError("BAD_ARGS", "text 和 acl 至少传一个")
   if text == "" and acl is not None:
      raise ToolError("BAD_ARGS", "删除不能同时修改 acl")
   meta = json.loads((OUT_DIR / "kb_meta.json").read_text(encoding="utf-8"))
   chunk = None
   for b in meta:
        if b["index"] == index:
            chunk = b
   if chunk is None:
      raise ToolError("FORBIDDEN", "无权修改该块，本次操作未执行，请勿重试。")
   if text is not None and not can_write_chunk(user, chunk):
      raise ToolError("FORBIDDEN", "无权修改该块，本次操作未执行，请勿重试。")
   if acl is not None and user.get("role") != "admin":
      raise ToolError("FORBIDDEN", "无权修改该块，本次操作未执行，请勿重试。")
   changes = {}
   if text is not None:
      changes["text"] = {"before": chunk["text"], "after": text}
   if acl is not None:
      changes["acl"] = {"before": chunk["acl"], "after": acl}
   if text == "": 
      summary = f"删除第 {index} 块"
   elif acl is None:
      summary = f"修改第 {index} 块正文"
   elif text is None:
      summary = f"修改第 {index} 块权限为 {acl}"
   else:
      summary = f"修改第 {index} 块正文并修改权限为 {acl}"
   return {"index": index, "changes": changes, "summary": summary}

def _commit_update_chunk(args, user, diff):
   """确认后落盘：改正文同步单块向量，改 acl 只写元数据，删除块同步重排元数据 / 索引 / 标签键。"""
   index = diff["index"]
   changes = diff["changes"]
   meta = json.loads((OUT_DIR / "kb_meta.json").read_text(encoding="utf-8"))
   if "text" in changes and changes["text"]["after"] == "":
      meta = [b for b in meta if b["index"] != index]
      for i, b in enumerate(meta):
         b["index"] = i
      kb_store.delete_vector(OUT_DIR, index)
      (OUT_DIR / "kb_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
      
      tags.shift_after_delete(index)
   else:
        chunk = None
        for b in meta:
            if b["index"] == index:
                chunk = b
        if "text" in changes:
           chunk["text"] = changes["text"]["after"]
        if "acl" in changes:
           chunk["acl"] = changes["acl"]["after"]
        (OUT_DIR / "kb_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        if "text" in changes:
           kb_store.replace_vector(OUT_DIR, index, changes["text"]["after"])
   answer_cache.bump_kb_version()
   return diff["summary"]
      
      

WRITE_TOOLS = {
    "update_tag": {
        "schema": { "type": "function",
                    "function": {
                        "name": "update_tag",
                        "description": "给指定文档块添加或移除一个标签。这是写操作，执行前会让人确认，不要重复调用同一个块",
                        "parameters": {
                            "type": "object",
                            "properties": {  "index": {"type": "integer", "description": "指定文档的索引标志"},
                                           "tag": {"type": "string", "description": "要打的标签"},
                                           "action":{"type": "string","enum": ["add", "remove"],"description":"add=打标签，remove=移除标签"}},   
                            "required": ["index","tag","action"]       
                        }
                    }},
        "propose": _propose_update_tag,
        "commit": _commit_update_tag,
    },
        "update_chunk": {
        "schema": { "type": "function",
                    "function": {
                        "name": "update_chunk",
                        "description": "修改指定文档块的正文或可见权限。text 非空=改正文，text 为空串=删除该块（删除不能同时传 acl）；acl 传新的可见部门列表（[] 表示归档、无人可见），仅 admin 可用；text 和 acl 可同时传。这是写操作，执行前会让人确认，不要重复调用同一个块",
                        "parameters": {
                            "type": "object",
                            "properties": { "index": {"type": "integer", "description": "指定文档的索引标志"},
                                            "text": {"type": "string", "description": "新的正文内容；空串表示删除该块"},
                                            "acl": {"type": "array", "items": {"type": "string"}, "description": "新的可见部门列表，如 [\"tech\"]；[] 表示归档，仅 admin 可用"}},
                            "required": ["index"]
                        }
                    }},
        "propose": _propose_update_chunk,
        "commit": _commit_update_chunk,
    },
}


TOOLS_SCHEMA = TOOLS_SCHEMA + [v["schema"] for v in WRITE_TOOLS.values()]


SCHEMA_BY_NAME = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS_SCHEMA}

TYPE_MAP = {"string": str, "integer": int, "number": (int, float), "boolean": bool}

def execute(name: str, args: dict,user=None) -> str:
    
    if name not in TOOLS or name not in SCHEMA_BY_NAME:
      raise ToolError("UNKNOWN_TOOL", f"没有这个工具：{name}")
    params=SCHEMA_BY_NAME[name]
    for key in params["required"]:
        if key not in args:
            raise ToolError("BAD_ARGS", f"缺少必填参数：{key}")
    for key in args:
        if key not in params["properties"]:
            raise ToolError("BAD_ARGS", f"参数非法：{key}")
    for key,value in args.items():
        expect=params["properties"][key]["type"]
        if not isinstance (value,TYPE_MAP[expect]):
          raise ToolError("BAD_ARGS", f"参数类型错误：{key}")
    return TOOLS[name](**args,user=user)

