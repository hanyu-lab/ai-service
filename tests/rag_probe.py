from service import llm_client
from pathlib import Path

readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")

question = "我的 ai-service 项目有哪些 HTTP 接口，各自什么作用？"
prompt = f"下面是这个项目的资料，请只依据资料回答问题。\n\n--- 资料开始 ---\n{readme}\n--- 资料结束 ---\n\n问题:{question}"

print("=== 第一次：裸问 ===")
print(llm_client.ask(question))
print("=== 第二次：塞全文 ===")
print(llm_client.ask(prompt))