from pydantic_settings import SettingsConfigDict,BaseSettings
from pathlib import Path
class Settings(BaseSettings):
    model_config=SettingsConfigDict(env_file=Path(__file__).resolve().parent.parent / "key.env",env_file_encoding="utf-8-sig")
    deepseek_api_key: str
    siliconflow_api_key: str
    base_url:str="https://api.deepseek.com"
    timeout:int=30
    model:str="deepseek-flash" 
    rag_chunk_size:int=500
    rag_overlap:int=100
    rag_top_k:int=3
    rag_candidate_factor:int=5
    rag_min_z:float | None=None
    agent_max_tool_calls: int = 8
    agent_max_regen: int = 2
    agent_max_retries: int = 1
    checkpoint_db: str = "checkpoints.db"
    tool_timeout: float = 5.0
    checkpoint_backend: str = "sqlite"
    redis_url: str = "redis://localhost:6380"
    checkpoint_ttl_minutes: int = 1440      # checkpoint 保留 1 天；-1 表示不过期
    cache_ttl_minutes: int = 60
    kb_version: str = "v1"

    auth_secret: str

settings = Settings()