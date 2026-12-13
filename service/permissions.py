"""工具级权限判断。身份只取已验签的 user，不取模型参数。"""


def can_use_tool(user: dict, tool_name: str) -> bool:
    """user 只拿到 3 个只读工具；editor / admin 多一个 update_tag。"""
    onlyreadtoools={"search_kb","now",'read_section'}
    writetools={"update_tag"}
    role=user.get("role")
    if(role=="user"):
        if(tool_name in onlyreadtoools):
            return True
        else:
            return False
    elif(role in ("editor", "admin")):
        if(tool_name in onlyreadtoools):
            return True
        elif(tool_name in writetools):
            return True
        else:
            return False
    else:
        return False


def can_write_chunk(user: dict, chunk: dict) -> bool:
    """admin 永远可写；editor 只能写本部门可见块；信息不全一律拒绝。"""
    role=user.get("role")
    dept=user.get("dept")
    acl=chunk.get("acl")
    
    if(role=="admin"):
        return True
    if(dept is None or acl is None):
            return False
    if(role=="editor"):
        if(dept in acl):
            return True
        else:
            return False
    return False