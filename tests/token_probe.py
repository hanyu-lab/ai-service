import sys

sys.path.insert(0, ".")

from service.auth import sign_token


if __name__ == "__main__":
    # 普通用户：只读；dept 由 token 提供，不接受请求体 dept。
    normal_user = {
        "user_id": 12,
        "name": "john",
        "role": "user",
        "dept": "tech",
    }
    # 系统管理员：跨部门权限，用于验证写接口权限边界。
    admin_user = {
        "user_id": 1,
        "name": "nike",
        "role": "admin",
        "dept": "tech",
    }
    editor_user = {
    "user_id": 21,
    "name": "emma",
    "role": "editor",
    "dept": "tech",
}


    print("NORMAL_TOKEN=" + sign_token(normal_user))
    print("ADMIN_TOKEN=" + sign_token(admin_user))
    print("EDITOR_TOKEN=" + sign_token(editor_user))
