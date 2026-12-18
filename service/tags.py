"""文档块的标签存储。

单独一个文件，不写进 kb_meta.json —— 后者是建库产物（ingest 时整体重写），
标签是用户手工打的业务数据，混在一起会被重建冲掉。

结构：{"7": ["config"], "12": ["deploy"]}
JSON 的键只能是字符串，所以块号存成 "7"，读的时候要转。
"""
import json
from pathlib import Path

TAGS_FILE = Path(__file__).resolve().parent.parent / "out_readme" / "tags.json"
_write_count=0

def load() -> dict:
    if not TAGS_FILE.exists():
        return {}
    return json.loads(TAGS_FILE.read_text(encoding="utf-8"))


def save(d: dict) -> None:
    TAGS_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def get(index: int) -> list:
    return load().get(str(index), [])


def set(index: int, tags: list) -> None:
    global _write_count
    _write_count+=1
    d = load()
    d[str(index)] = tags
    save(d)

def update_tag(index: int, tag: str,action: str = "add"):
    before = get(index)
    if(action=="add"):
        if tag not in before:
            after = before + [tag] 
        else:
            after = before
        return {"index": index, "tag": tag,"action":action, "before": before, "after":after,"summary":f"给第 {index} 块打上 {tag} 标签"}
    elif(action=="remove"):
        after=[t for t in before if t != tag]
        return {"index": index, "tag": tag, "action":action,"before": before, "after":after,"summary":f"从第 {index} 块移除 {tag} 标签"}
    else:
        raise ValueError("不能进行该操作")

def shift_after_delete(index: int) -> None:
    """真删第 index 块后迁移标签键：移除该块键，块号更大的键减 1；须与 kb_meta.json 同步调用。"""
    old_d = load()
    new_d = {}
    for k,v in old_d.items():
        n=int(k)
        if(n==index):
            continue
        elif(n > index):
            new_d[str(n - 1)]=v
        else:
            new_d[k]=v
    save(new_d)    



def get_write_count():
    return _write_count