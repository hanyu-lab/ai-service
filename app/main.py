"""ai-service 应用启动入口。

装配 FastAPI 路由、请求耗时日志中间件以及统一异常处理。

核心接口：
- GET  /health               健康检查
- GET  /history/{session_id} 查询多轮对话历史
- POST /chat                 多轮问答
- POST /analyze              代码缺陷分析（结构化 JSON 输出）
- POST /agent                只读问答 Agent（需携带 X-User-Token）
- POST /agent/write          两阶段写操作 Agent（需携带 X-User-Token）
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.logger import logger
from fastapi import FastAPI,Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from controller import chat, analyze, agent
import uvicorn
import time
from fastapi.responses import JSONResponse
from service import llm_client,analyzer,embed_client
from service.rag_pipeline import RagError
from service.tools import ToolError
from service.auth import AuthError,ForbiddenError

app = FastAPI(title="ai-service", description="RAG 与 Agent 问答服务")
app.include_router(chat.routerchat, tags=["对话问答"])
app.include_router(analyze.routeranalyze, tags=["代码分析"])
app.include_router(agent.routeragent, tags=["智能体"])

# demo/index.html 从 file:// 或其它源调用前端时浏览器会先发 OPTIONS 预检；
# 不加 CORS 中间件会被拦。生产环境把 allow_origins 收紧到实际接入方域名。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 接入示例页：http://localhost:8000/demo/
app.mount(
    "/demo",
    StaticFiles(directory=Path(__file__).resolve().parent.parent / "demo", html=True),
    name="demo",
)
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
