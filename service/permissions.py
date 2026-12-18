"""工具级权限判断。身份只取已验签的 user，不取模型参数。"""


def can_use_tool(user: dict, tool_name: str) -> bool:
    """user 只拿到 3 个只读工具；editor / admin 多一个 update_tag。"""
    from service.tools import TOOLS, WRITE_TOOLS

    onlyreadtoools=TOOLS
    writetools=WRITE_TOOLS

    role=user.get("role")
    if tool_name in TOOLS:
         return role in ("user", "editor", "admin")
    if tool_name in WRITE_TOOLS:
        return role in ("editor", "admin")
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