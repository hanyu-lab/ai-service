"""ai-service 主启动文件(当前唯一入口).

作用: 创建 FastAPI 应用, 把 controller/ 和 apps/ 里的路由装配上来, 再启动 uvicorn.

启动: uvicorn app.main:app --reload  ->  http://127.0.0.1:8000/docs 逐个试接口, 共 10 条:

1. GET  /health                     健康检查, 返回 {"status":"ok"}
2. GET  /ping                       路由分层演示: 路由 -> service 层 -> 模型
3. GET  /pingtest/1                 固定路径, 必须写在 {id} 之前, 否则被通配吞掉
4. GET  /pingtest/{id}              路径参数 + int 校验(传 abc 返回 422)
5. GET  /history/{session_id}       路径参数 + 查询参数 limit(默认 5)
6. POST /chat                       请求体 ChatRequest + 响应模型 ChatResponse
7. POST /analyze                    代码分析, 返回结构化 JSON
8. GET  /jobs/{kd}?xl=&gj=          来自 apps/app02.py, 路径参数 + 两个可选查询参数
9. POST /agent                      只读 Agent; 需要 X-User-Token
10. POST /agent/write               写操作两阶段; 需要 X-User-Token, 当前仅 admin

身份来源: /agent 与 /agent/write 从 X-User-Token 验签取用户,
不再接受请求体里的 dept. 401 = 没带或签名不对; 403 = 已认证但角色不够.

注意: include_router 没有传 prefix, 所以路径全平铺在根上, 不是 /chat/ping.

分层: app/main.py(装配) -> controller/chat.py(路由) -> service/chat_service.py(业务)
      -> service/llm_client.py(外部调用)
练习代码已迁到 D:/PythonProjects/practices, 与本服务无关.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.logger import logger
from fastapi import FastAPI,Request
from controller import chat,analyze
from apps.app02 import router02
import uvicorn
import time
from fastapi.responses import JSONResponse
from service import llm_client,analyzer,embed_client
from service.rag_pipeline import RagError
from controller import agent
from service.tools import ToolError
from service.auth import AuthError,ForbiddenError

app=FastAPI()
app.include_router(chat.routerchat,tags=["01 路径参数+chat"])#读routerchat这张表
app.include_router(router02,tags=["02 查询参数"])
app.include_router(analyze.routeranalyze, tags=["03 代码分析"])
app.include_router(agent.routeragent, tags=["04 Agent"])
#中间件计算耗时
@app.middleware("http")
async def log_request_timing(request,call_next):
   start=time.perf_counter()
   
   response = await call_next(request)
   cost_ms = round((time.perf_counter() - start) * 1000, 1)
   logger.info(f"method={request.method} path={request.url.path} status={response.status_code} cost_ms={cost_ms}")
   return response

@app.exception_handler(llm_client.LLMError)
async def llm_error_handler(request: Request, exc):
   logger.warning(f"LLMError on {request.url.path}: {exc}")
   return JSONResponse(status_code=503, content={"detail": "模型服务暂时不可用", "code": "LLM_ERROR"})
  
@app.exception_handler(analyzer.AnalysisError)
async def analysis_error_handler(request: Request, exc):
   return JSONResponse(status_code=503, content={"detail": "模型返回格式异常，请稍后重试", "code": "ANALYSIS_ERROR"})

@app.exception_handler(RagError)
async def rag_error_handler(request: Request, exc):
   logger.warning(f"RagError on {request.url.path}: {exc.code} {exc.message}")
   return JSONResponse(status_code=400, content={"detail": exc.message, "code": exc.code})

@app.exception_handler(embed_client.EmbedError)
async def embed_error_handler(request: Request, exc):
   logger.warning(f"EmbedError on {request.url.path}: {exc}")
   return JSONResponse(status_code=503, content={"detail": "向量服务暂时不可用", "code": "EMBED_ERROR"})

@app.exception_handler(ToolError)
async def tool_error_handler(request: Request, exc):
    logger.warning(f"ToolError on {request.url.path}: {exc.code} {exc.message}")
    return JSONResponse(status_code=400, content={"detail": exc.message, "code": exc.code})

@app.exception_handler(AuthError)
async def auth_error_handler(request: Request, exc):
    logger.warning(f"AuthError on {request.url.path}: {exc.code} {exc.message}")
    return JSONResponse(status_code=401, content={"detail": exc.message, "code": exc.code})

@app.exception_handler(ForbiddenError)
async def forbidden_error_handler(request: Request, exc):
    logger.warning(f"ForbiddenError on {request.url.path}: {exc.code} {exc.message}")
    return JSONResponse(status_code=403, content={"detail": exc.message, "code": exc.code})

@app.get("/health")
def health():
    return{"status": "ok"}


if __name__ =='__main__':
  uvicorn.run(app, host="127.0.0.1", port=8000)
