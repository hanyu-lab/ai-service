# 外部调用层：「建唯一的 client、发请求、剥文本，配置来自 config.settings」
#请求发到哪个 URL？路径是什么？发到https://api.deepseek.com，路径chat/completions
#请求头里除了 Authorization 还有什么？为什么必须有 Content-Type？Content-Type: application/json ，因为要通过Content-Type标明请求内容类型
#请求体 JSON 里，messages 是个数组，每个元素有 role 和 content。三种 role 各自负责什么？user表达内容是用户输入，assistant表达内容是ai输出，system，表达给ai的限定词，限定其角色发言风格

from openai import OpenAI,AuthenticationError,RateLimitError,APIConnectionError

from config.settings import settings
from utils.logger import logger


client=OpenAI(api_key=settings.deepseek_api_key, base_url=settings.base_url,timeout=settings.timeout)

class LLMError(Exception):
    def __init__(self, msg:str):
        super().__init__(msg)
        
def chat(messages, json_mode=False, thinking=False, return_usage=False, tools=None, raw_message=False):
    try:
        params = {"model": settings.model, "messages": messages}
        if tools:
          params["tools"] = tools
        if json_mode:
            params["response_format"] = {"type": "json_object"}
        if not thinking:
            params["extra_body"] = {"thinking": {"type": "disabled"}}
        response = client.chat.completions.create(**params)#**params 是“拆包”,等于把字典拆开，键当参数名、值当参数值：
        logger.info(f"prompt={response.usage.prompt_tokens} completion={response.usage.completion_tokens} total={response.usage.total_tokens}")
        # 实测：1 汉字 ≈ 0.59 token（自然中文，100 字样本）；1 token ≈ 1.7 汉字
        # prompt_tokens 里约 30 token 是消息框架开销（role 标签 + 对话模板），与内容无关
        # 上下文上限 1M token，按 0.59 token/字 换算 ≈ 169 万汉字
        if raw_message:
          if return_usage:
            return response.choices[0], response.usage
          return response.choices[0]
        if return_usage:
          return response.choices[0].message.content, response.usage
        return response.choices[0].message.content


    except AuthenticationError as e:
        logger.warning(f"认证失败: {e}")
        raise LLMError("key 无效，请检查 key.env")
    except RateLimitError as e:
        logger.warning(f"限流或余额不足: {e}")
        raise LLMError("请求过于频繁或余额不足")
    except APIConnectionError as e:
        logger.warning(f"连接失败: {e}")
        raise LLMError("无法连接模型服务，请检查网络")
    except Exception as e:
        logger.warning(f"未知异常: {e}")
        raise LLMError("模型服务异常")

def ask(question):
    messages=[{"role":"system","content":"你是一个乐于助人的助手，回答简洁"},{"role":"user","content":question}]
    return chat(messages)
    

    
