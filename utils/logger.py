from logging.handlers import RotatingFileHandler
from pathlib import Path
import logging


root=Path(__file__).resolve().parent.parent#把项目根存进 root
log_dir = root / "logs"#拼装：拼出目录存进 log_dir
log_dir.mkdir(exist_ok=True)# 对 log_dir 调 mkdir(exist_ok=True)，把日志文件的父目录准备好
logger=logging.getLogger("ai-service")# 对ai-service拿一个模块级 logger
logger.setLevel(logging.INFO)#给这个 logger 设一道门槛：级别值 ≥ 20 的才放行
handler=RotatingFileHandler(log_dir / "ai-service.log",maxBytes=1024*1024,backupCount=3,encoding="utf-8")
#：logger下面挂一个handler，造一个「负责把日志写进文件、并按大小轮转」的对象
#log_dir / "ai-service.log" 是写到哪个文件；
# maxBytes=1024*1024 是单文件涨到 1MB 就轮转；
# backupCount=3 是最多留 3 个旧文件（.1、.2、.3），再老的删掉；
# encoding="utf-8" 让中文不乱码。
#轮转发生在写每一条之前：先算「当前大小 + 这条日志」会不会超过 1MB，超了就把现有文件改名成 .1、原来的 .1 顺延成 .2……然后开一个新文件写。
#时机：这行在模块 import 时执行一次，构造当场就打开文件（delay=False），所以第 6 行 mkdir 必须排在它前面。
logger.addHandler(handler)#把这个 handler 登记到 logger 内部有个 handlers 列表上
formatter=logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")#封装格式
handler.setFormatter(formatter)#挂在handler上面，一个logger可以挂载多个handler