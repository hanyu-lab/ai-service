# 对话路由层：负责参数绑定与请求转发
from fastapi import APIRouter
from service import chat_session
from service.schemas import ChatRequest, ChatResponse


routerchat = APIRouter()
# 进程内会话存储；服务重启后清空，多实例部署时可替换为外部缓存
sessions = {}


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
  
