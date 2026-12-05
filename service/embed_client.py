from openai import OpenAI, AuthenticationError, RateLimitError, APIConnectionError
from utils.logger import logger
from config.settings import settings

EMBED_MODEL = "BAAI/bge-m3"
EMBED_DIM = 1024
client = OpenAI(api_key=settings.siliconflow_api_key, base_url="https://api.siliconflow.cn/v1")

def embed(texts: list[str]) -> list[list[float]]:
    try:
      response=client.embeddings.create(model=EMBED_MODEL, input=texts)
      vectors=[]
      for item in response.data:
          vectors.append(item.embedding)
      return vectors
    # 把 texts 原样放进 client.embeddings.create(model=EMBED_MODEL, input=texts) 发给硅基流动；
    # 服务端跑 bge-m3，每条文本各算一个 1024 维向量，按输入顺序返回。
    # 原始响应是 CreateEmbeddingResponse，里面 data 是列表，每个元素 Embedding 对象带 index（第几条）
    # embedding（1024 个 float）。模型返回的不是文字、不是答案，就是这串数字
    # 把 5 个 .embedding 抽出来，组成 list[list[float]] 返回
    except AuthenticationError as e:
        logger.warning(f"认证失败: {e}")
        raise EmbedError("Embedding key 无效，请检查 key.env")
    except RateLimitError as e:
        logger.warning(f"限流或额度不足: {e}")	
        raise EmbedError("Embedding 请求过于频繁或额度不足")
    except APIConnectionError as e:	
        logger.warning(f"连接失败: {e}")	
        raise EmbedError("无法连接 Embedding 服务，请检查网络")
    except Exception as e:	
        logger.warning(f"未知异常: {e}")	
        raise EmbedError("Embedding 服务异常")

class EmbedError(Exception):
    def __init__(self, msg: str):
        super().__init__(msg)
