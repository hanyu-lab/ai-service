# 标题切分验证脚本：检查 split_by_heading 的分块边界与定长切分的差异
from pathlib import Path
from service.text_splitter import split_by_heading

if __name__ == "__main__":
    text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    print(len(text))
    #运行测试
    blocks=split_by_heading(text)
    print("块数：" ,len(blocks))
    for i in blocks:
      print(i["title"], len(i["content"]))
    # 按字符切在 1700 字符处劈开「三、启动」节：前块断在「交互式文档」，后块靠 overlap=100 保住完整句
    # 但 uvicorn 只落在前块，关键词检索命中它就只能拿到半截 ⇒ 按标题切才保证章节语义完整
    chars = []
    i = 0
    while i < len(text):
      chars.append(text[i:i+500])
      i += 400

    for n in range(len(chars)):
      if "三、启动" in chars[n]:
        print("标题在第", n, "块，尾部:", chars[n][-80:])
        print("下一块开头:", chars[n+1][:80])
