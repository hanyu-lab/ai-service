from fastapi import APIRouter, Depends

from service import agent as agent_service, agent_graph
from service.auth import ForbiddenError, get_current_user
from service.schemas import AgentRequest, AgentResponse, AgentWriteRequest

routeragent = APIRouter()


@routeragent.post("/agent", response_model=AgentResponse)
def agent_api(req: AgentRequest, user: dict = Depends(get_current_user)):
    return agent_service.run(req.question, user)


@routeragent.post("/agent/write")
def agent_write_api(req: AgentWriteRequest, user: dict = Depends(get_current_user)):
    # 路由层只做角色粗判：挡住完全没有写资格的人。
# 块级判断在 confirm_node 里——块号要等模型解析完才知道，这里拿不到。

    if user.get("role") not in ("editor", "admin"):
      raise ForbiddenError("FORBIDDEN_WRITE", "写操作需要编辑或管理员权限")

    if req.confirm is None:
        return agent_graph.start(req.question, user, req.thread_id, req.idempotency_key)

    return agent_graph.resume(req.thread_id, req.confirm)

