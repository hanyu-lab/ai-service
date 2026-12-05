import pytest
from service.rag_pipeline import ingest, RagError
from service import kb_store
from service.rag_pipeline import ask


def test_empty_file_raises(tmp_path):
    md_file=tmp_path/ "test.md"
    md_file.write_text("")
    with pytest.raises(RagError) as e:
        ingest(md_file, tmp_path / "out")
    assert e.value.code == "EMPTY_DOC"

def test_unsupported_format(tmp_path):
    md_file=tmp_path/ "test.xyz"
    md_file.write_text("")
    with pytest.raises(RagError) as e:
        ingest(md_file, tmp_path / "out")
    assert e.value.code == "UNSUPPORTED"

# 第 3 条：越权返回空
# 不用 ingest，直接造块建库：

# tmp_path / "kb" 当库目录
# 造 2–3 个块，每个形如 {"text": ..., "source": ..., "page": None, "index": i, "acl": ["hr"]}
# kb_store.build(chunks, 那个目录)，这里会调用 embed，所以要在 build 之前 patch
# 调 ask(问题, 那个目录, {"dept": "unknown"})
# 断言两件事：result["answer"] == "资料中没有相关内容"、result["sources"] == []

# 这条不用 patch chat，因为 ask 里 if not hits: 在调模型之前就返回了，unknown 身份筛完 0 条，根本走不到模型。省一次打桩。
def test_unknown_dept_returns_empty(tmp_path,monkeypatch):
    # 1 造 3 个块，acl 只给 hr，跟"越权用户"正好错开
    chunks = [
        {"text": f"人力资源制度第{i}条：员工请假需提前一天在系统提交申请。",
         "source": "hr.md", "page": None, "index": i, "acl": ["hr"]}
        for i in range(3)
    ]
    # 2 把 embed 换成假的：不联网，进来几个文本就吐几个全 1 向量
    def fake_embed(texts):
      return [[1.0] * 1024 for _ in texts]
# 列表乘整数意思是「把这个列表重复 N 次」。→ 一个长度 1024、全是 1.0 的列表
    monkeypatch.setattr(kb_store, "embed", fake_embed)
    #monkeypatch.setattr(要改的模块对象, "名字", 换成什么)


    
     # 3 建库（本来这步要联网，现在走假 embed）
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    #mkdir = make directory = 建目录。kb_dir 是 tmp_path / "kb" 这个路径对象，还没真的存在，这行让它在磁盘上出现。
    kb_store.build(chunks, kb_dir)
    # 4 拿一个库里不存在的部门去问
    result = ask("怎么请假", kb_dir, {"dept": "unknown"})
    # 5 断言：平静返回空，不是抛 500
# assert 某个表达式, "失败时补一句人话"
# 表达式为 真 → 什么都没发生，下一行继续
# 表达式为 假 → 抛 AssertionError，测试当场判失败
    assert result["answer"] == "资料中没有相关内容"
    assert result["sources"] == []

def test_acl_filter(tmp_path, monkeypatch):
    chunks = [
        {"text": "服务器申请需要走运维工单，附上用途和时长。",
         "source": "it.md", "page": None, "index": 0, "acl": ["tech"]},
        {"text": "员工请假需提前一天在系统提交申请，主管审批。",
         "source": "hr.md", "page": None, "index": 1, "acl": ["hr"]},
        {"text": "考勤打卡规则：每天九点前打卡，迟到计入异常。",
         "source": "common.md", "page": None, "index": 2, "acl": ["tech", "hr"]},
        {"text": "差旅报销标准：住宿每晚不超过四百元，需附发票。",
         "source": "fin.md", "page": None, "index": 3, "acl": ["finance"]},
    ]

    def fake_embed(texts):
          return [[1.0] * 1024 for _ in texts]
    monkeypatch.setattr(kb_store, "embed", fake_embed)
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    
    kb_store.build(chunks, kb_dir)
    
    tech_hits = kb_store.search("服务器怎么申请", 3, kb_dir, {"dept": "tech"})
    hr_hits   = kb_store.search("员工请假要提前多久", 3, kb_dir, {"dept": "hr"})

    assert {h["index"] for h in tech_hits} == {0, 2}
    #断言必须是「集合相等」，一箭双雕：
    #h["index"] for h in tech_hits集合推导式，无序、自动去重
    #== {0, 2} 的左半边：不该有的一个都没混进来（安全）
    #== {0, 2} 的右半边：该有的一个都没丢（功能）
    #assert got == {0, 2} 之后，返回 []、返回 {0,1,2}、返回 {0} 全都红
    assert {h["index"] for h in hr_hits}   == {1, 2}

  
