# 接口契约：规定请求体要哪些字段、响应回哪些字段。FastAPI 靠它做校验，/docs 也靠它生成
from pydantic import BaseModel
from typing import Literal

class ChatRequest(BaseModel):
    question:str
    session_id:str


class ChatResponse(BaseModel):
    answer: str

class AnalyzeRequest(BaseModel):
    code:str

class Issue(BaseModel):
    line:str
    problem:str
    severity:Literal["高","中","低"]
    suggestion:str

class AnalysisResult(BaseModel):
    issues: list[Issue]  

class AgentRequest(BaseModel):
    question: str
    

class AgentResponse(BaseModel):
    answer: str
    tools_used: list[str]
    steps: int
    trace_id: str

class AgentWriteRequest(BaseModel):
    question: str=""
    
    thread_id: str
    confirm: bool | None = None
    idempotency_key: str        # 必填，客户端生成 UUID
