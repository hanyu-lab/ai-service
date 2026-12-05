# 自测：三组参数切 README，看块数 / 重叠 / 尾对齐
# 函数本体已搬到 service/text_splitter.py（11-19），这里只留验证
from pathlib import Path
from service.text_splitter import split_text

if __name__ == "__main__":
    text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    print(len(text))
    params = [(500, 0), (500, 100), (200, 50)]
    for size, ov in params:
      print(f"--- chunk_size={size}, overlap={ov} ---")
      chunks = split_text(text, size, ov)
      print("块数:", len(chunks))
      print("首块前 50 字:", chunks[0][:50])
      print("末块后 50 字:", chunks[-1][-50:])
      if ov > 0:
        print("重叠自检:", chunks[0][-ov:] == chunks[1][:ov])
      print("尾对齐:", chunks[-1][-50:] == text[-50:])
