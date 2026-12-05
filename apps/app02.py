from fastapi import APIRouter
from typing import Union,Optional
#Optional[str]相当于Union[str,None]
router02=APIRouter()

#路径函数中如果声明了不属于路径参数的其他函数参数时，他们将被自动解释为"查询字符串参数"
#就是url？之后用&分割的key-value键值对
@router02.get("/jobs/{kd}")#kd作为路径参数，xl和gj作为查询参数
def getjobs(kd,xl:Union[str,None]=None,gj:Optional[str]=None):#有默认参数即：可以填，可以不填
    #基于kd,xl,gj数据库查询返回
    return {"kd":kd,"xl":xl,"gj":gj}