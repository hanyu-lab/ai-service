# 业务层：路由和模型之间的中间层。以后加缓存、加日志、改多轮都动这里，路由不用改
from service import llm_client
#业务层
def chat(question):
    return llm_client.ask(question)