#模型可以不稳定，但经过 analyze 之后，出去的东西要么合格，要么是明确的失败
from service.prompts import PROMPTS
from service import llm_client
import json
from pydantic import ValidationError
from service.schemas import AnalysisResult
from utils.logger import logger

MAX_RETRY = 2
class AnalysisError(Exception):
    pass#pass 表示“类体是空的”，只需要它有个名字，不需要额外方法。
def analyze(code:str)->AnalysisResult:#规定返回值为AnalysisResult类型
    target=PROMPTS["code_review"]
    messages = [target[0], {"role": "user", "content": target[1]["content"].replace("{code}", code)}]
    for i in range(MAX_RETRY + 1):
      text=llm_client.chat(messages=messages,json_mode=True)
      if not text.strip():
         logger.warning(f"第 {i+1} 次拿到空内容, 重试")
         continue
      try:
         data=json.loads(text)
         return AnalysisResult.model_validate(data)
      except (json.JSONDecodeError, TypeError) as e:
         logger.warning(f"第 {i+1} 次 JSON 解析失败: {e}, text_len={len(text)}")
         continue
      except ValidationError as e:
         logger.warning(f"第 {i+1} 次校验失败: {type(e).__name__}, text_len={len(text)}")
         continue
    logger.error(f"{MAX_RETRY + 1} 次机会用完、恢复不了、需要人处理")
    raise AnalysisError(f"连续 {MAX_RETRY + 1} 次没拿到合规 JSON")