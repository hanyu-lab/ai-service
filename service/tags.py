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

def update_tag(index: int, tag: str):
    before = get(index)
    if tag not in before:
      after = before + [tag] 
    else:
      after = before
    return {"index": index, "tag": tag, "before": before, "after":after,"summary":f"给第 {index} 块打上 {tag} 标签"}

def get_write_count():
    return _write_count