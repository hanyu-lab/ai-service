# 路由层：只负责“有哪些 URL、收什么参数、交给谁处理”，不做业务判断
from service import chat_service,chat_session
from fastapi import APIRouter
from service.schemas import ChatRequest,ChatResponse


routerchat=APIRouter()
#这个字典在进程内存，重启 uvicorn 就清空
#生产环境该存 Redis（user-center 里存 token 就是 Redis）
#所以想每次重启项目后ai还能记住之前的对话就需要把session字典存到redis缓存中，
sessions = {}


@routerchat.get("/ping")
def ping():
  return{"answer": chat_service.chat("连接测试")}

#路径参数(匹配按声明顺序，第一个命中生效)(固定路径优先于路径参数)
@routerchat.get("/pingtest/1")
def pingtest1():
  return{"user_id":"root user"}

@routerchat.get("/pingtest/{id}")
def pingtest(id:int):
  
  return{"answer":id}

@routerchat.get("/history/{session_id}")
def history(session_id,limit: int = 5):
  sess = sessions.get(session_id)
  if sess is None:
    return {"session": session_id, "limit": limit,"messages": []}
  return {"session": session_id, "limit": limit,"messages": sess.messages[1:][-limit:]}

##aichat
@routerchat.post("/chat",response_model=ChatResponse)#看起来更明显
def chat(req:ChatRequest):#req相当于实例对象
  
  if(req.session_id not in sessions):
    sessions[req.session_id]=chat_session.ChatSession()
  return {"answer":sessions[req.session_id].ask(req.question)}#后续有校验+剪裁的功能
  
