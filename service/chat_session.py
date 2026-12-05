# 会话对象：一个实例替一个 session_id 攒对话历史，每轮把整个历史发给模型
from service import llm_client

class ChatSession:
    def __init__(self):  # 构造方法：对象一建出来就自动执行，先放入 system 首条
        self.messages=[{"role": "system", "content": "你是一个简洁的中文助手"}]
    def ask(self,question):
        self.messages.append({"role": "user", "content": question})
        
        answer=llm_client.chat(self.messages)
        self.messages.append({"role": "assistant","content":answer})
        return answer
        

