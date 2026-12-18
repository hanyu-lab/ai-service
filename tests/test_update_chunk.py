import json
import pytest
from service import tools
from service.tools import ToolError


@pytest.fixture
def kb(monkeypatch, tmp_path):
    meta = [
        {"index": 0, "text": "一、开头\n\n内容A", "source": "README.md", "page": None, "acl": ["tech"]},
        {"index": 1, "text": "二、配置\n\n内容B", "source": "README.md", "page": None, "acl": ["tech", "hr"]},
        {"index": 2, "text": "三、启动\n\n内容C", "source": "README.md", "page": None, "acl": ["hr"]},
    ]
    (tmp_path / "kb_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(tools, "OUT_DIR", tmp_path)
    return tmp_path

ADMIN = {"role": "admin", "dept": "tech"}
EDITOR_TECH = {"role": "editor", "dept": "tech"}
EDITOR_HR = {"role": "editor", "dept": "hr"}

def test_missing_both_fields_rejected(kb):
   with pytest.raises(ToolError) as e:
    tools._propose_update_chunk({"index": 0}, ADMIN)
   assert e.value.code == "BAD_ARGS"

def test_delete_with_acl_rejected(kb):
   with pytest.raises(ToolError) as e:
      tools._propose_update_chunk({"index": 0, "text": "", "acl": []}, ADMIN)
   assert e.value.code == "BAD_ARGS"

def test_edit_text_diff(kb):
   args = {"index": 0, "text": "新正文"}
   diff = tools._propose_update_chunk(args, EDITOR_TECH)
   assert diff["changes"]["text"] == {"before": "一、开头\n\n内容A", "after": "新正文"}
   assert "acl" not in diff["changes"]
   assert diff["summary"] == "修改第 0 块正文"

def test_acl_change_admin_only(kb):
   args = {"index": 1, "acl": ["tech"]}
   with pytest.raises(ToolError) as e:
      tools._propose_update_chunk(args,EDITOR_TECH)
   assert e.value.code == "FORBIDDEN"
   diff = tools._propose_update_chunk(args, ADMIN)
   assert diff["changes"]["acl"]["before"] == ["tech", "hr"]
   assert diff["changes"]["acl"]["after"] == ["tech"]
   assert diff["summary"] == "修改第 1 块权限为 ['tech']"

def test_editor_dept_boundary(kb):
    with pytest.raises(ToolError) as e:
        tools._propose_update_chunk({"index": 0, "text": "x"}, EDITOR_HR)
    assert e.value.code == "FORBIDDEN"

    diff = tools._propose_update_chunk({"index": 2, "text": "x"}, EDITOR_HR)
    assert diff["index"] == 2
    assert "text" in diff["changes"]

def test_both_fields_and_delete(kb):
    diff = tools._propose_update_chunk({"index": 2, "text": "改", "acl": ["tech"]}, ADMIN)
    assert "text" in diff["changes"]
    assert "acl" in diff["changes"]
    assert diff["summary"] == "修改第 2 块正文并修改权限为 ['tech']"

    diff = tools._propose_update_chunk({"index": 2, "text": ""}, ADMIN)
    assert diff["changes"]["text"]["after"] == ""
    assert "acl" not in diff["changes"]
    assert diff["summary"] == "删除第 2 块"




import numpy as np
from service import kb_store, tags


def _fake_embed_factory(calls):
    def fake_embed(texts):
        calls.append(texts)
        dim = kb_store.EMBED_DIM
        out = []
        for t in texts:
            v = [0.0] * dim
            v[sum(ord(c) for c in t) % dim] = 1.0
            out.append(v)
        return out
    return fake_embed


@pytest.fixture
def built(monkeypatch, tmp_path):
    meta = [
        {"index": 0, "text": "一、开头\n\n内容A", "source": "README.md", "page": None, "acl": ["tech"]},
        {"index": 1, "text": "二、配置\n\n内容B", "source": "README.md", "page": None, "acl": ["tech", "hr"]},
        {"index": 2, "text": "三、启动\n\n内容C", "source": "README.md", "page": None, "acl": ["hr"]},
    ]
    monkeypatch.setattr(tools, "OUT_DIR", tmp_path)
    monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")
    calls = []
    monkeypatch.setattr(kb_store, "embed", _fake_embed_factory(calls))
    kb_store.build(meta, tmp_path)      # 生成 kb.faiss + kb_meta.json
    return tmp_path, calls

def test_commit_edit_text_updates_meta_and_vector(built):
    tmp_path, calls = built
    calls.clear()

    args = {"index": 0, "text": "新正文"}
    diff = tools._propose_update_chunk(args, EDITOR_TECH)
    ret = tools._commit_update_chunk(args, EDITOR_TECH, diff)

    assert ret == "修改第 0 块正文"

    meta = json.loads((tmp_path / "kb_meta.json").read_text(encoding="utf-8"))
    assert meta[0]["text"] == "新正文"
    assert meta[0]["acl"] == ["tech"]
    assert [x["index"] for x in meta] == [0, 1, 2]

    idx, _ = kb_store.load(tmp_path)
    expected = np.zeros(kb_store.EMBED_DIM, dtype="float32")
    expected[sum(ord(c) for c in "新正文") % kb_store.EMBED_DIM] = 1.0
    assert np.allclose(idx.reconstruct(0), expected)

    assert calls == [["新正文"]]

def test_commit_acl_only_no_vector_change(built):
   tmp_path, calls = built
   calls.clear()
   args = {"index": 1, "acl": ["tech"]}
   before = (tmp_path / "kb.faiss").read_bytes()
   diff = tools._propose_update_chunk(args, ADMIN)
   ret = tools._commit_update_chunk(args, ADMIN, diff)
   assert ret == "修改第 1 块权限为 ['tech']"
   meta = json.loads((tmp_path / "kb_meta.json").read_text(encoding="utf-8"))
   assert meta[1]["acl"] == ["tech"] 
   assert meta[1]["text"] == "二、配置\n\n内容B"
   assert (tmp_path / "kb.faiss").read_bytes() == before
   assert calls == []

def test_commit_delete_syncs_meta_faiss_tags(built):
    tmp_path, calls = built
    calls.clear()
    (tmp_path / "tags.json").write_text(
        json.dumps({"0": ["z"], "1": ["a"], "2": ["b"]}, ensure_ascii=False),
        encoding="utf-8",
    )

    args = {"index": 1, "text": ""}
    diff = tools._propose_update_chunk(args, ADMIN)
    ret = tools._commit_update_chunk(args, ADMIN, diff)

    assert ret == "删除第 1 块"

    meta = json.loads((tmp_path / "kb_meta.json").read_text(encoding="utf-8"))
    assert [x["text"] for x in meta] == ["一、开头\n\n内容A", "三、启动\n\n内容C"]
    assert [x["index"] for x in meta] == [0, 1]

    idx, _ = kb_store.load(tmp_path)
    assert idx.ntotal == 2
    expected = np.zeros(kb_store.EMBED_DIM, dtype="float32")
    expected[sum(ord(c) for c in "三、启动\n\n内容C") % kb_store.EMBED_DIM] = 1.0
    assert np.allclose(idx.reconstruct(1), expected)

    assert json.loads((tmp_path / "tags.json").read_text(encoding="utf-8")) == {"0": ["z"], "1": ["b"]}
    assert calls == []
