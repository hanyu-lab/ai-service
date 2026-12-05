from fastapi import APIRouter
from service.schemas import AgentRequest,AgentResponse
from service import agent as agent_service
from service import agent, agent_graph                      # 加 agent_graph
from service.schemas import AgentRequest, AgentResponse, AgentWriteRequest   # 加 AgentWriteRequest

routeragent = APIRouter()

@routeragent.post("/agent", response_model=AgentResponse)
def agent_api(req: AgentRequest):
        return agent_service.run(req.question, {"dept": req.dept})
   

@routeragent.post("/agent/write")
def agent_write_api(req: AgentWriteRequest):
   if(req.confirm is None):
         return agent_graph.start(req.question, {"dept": req.dept}, req.thread_id,req.idempotency_key)
   
   return agent_graph.resume(req.thread_id, req.confirm)

