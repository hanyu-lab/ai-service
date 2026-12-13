"""C 块四组越权验证。跑法（项目根）：
.venv/Scripts/python.exe tests/perm_probe.py

前置：out_readme/kb_meta.json 里第 7 块 acl = ["finance"]，第 2 块 = ["tech","hr"]。
"""
import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from service.auth import sign_token

TAGS = Path("out_readme/tags.json")

EDITOR = sign_token({"user_id": 21, "name": "emma", "role": "editor", "dept": "tech"})
ADMIN = sign_token({"user_id": 1, "name": "nike", "role": "admin", "dept": "tech"})
USER = sign_token({"user_id": 12, "name": "john", "role": "user", "dept": "tech"})

client = TestClient(app)


def md5():
    return hashlib.md5(TAGS.read_bytes()).hexdigest()[:8] if TAGS.exists() else "no-file"


def start(token, question, thread, key):
    return client.post(
        "/agent/write",
        json={"question": question, "thread_id": thread, "idempotency_key": key},
        headers={"X-User-Token": token},
    )


def resume(token, thread, answer):
    return client.post(
        "/agent/write",
        json={"question": "", "thread_id": thread, "confirm": answer, "idempotency_key": "x"},
        headers={"X-User-Token": token},
    )


print("=== 1  editor(tech) -> 第2块(tech)  期望 pending 后 done ===")
b = md5()
r = start(EDITOR, "给第 2 块打上 permtest 标签", "p1", "k-p1")
print("  start:", r.status_code, r.json())
if r.json().get("status") == "pending":
    r2 = resume(EDITOR, "p1", True)
    print("  resume:", r2.status_code, r2.json())
print("  tags md5:", b, "->", md5())

print("=== 2  editor(tech) -> 第7块(finance)  期望不是 pending 且 md5 不变 ===")
b = md5()
r = start(EDITOR, "给第 7 块打上 permtest 标签", "p2", "k-p2")
print("  start:", r.status_code, r.json())
print("  tags md5:", b, "->", md5(), " 不变:", b == md5())

print("=== 3  admin -> 第7块(finance)  期望 pending 后 done ===")
b = md5()
r = start(ADMIN, "给第 7 块打上 admintest 标签", "p3", "k-p3")
print("  start:", r.status_code, r.json())
if r.json().get("status") == "pending":
    r2 = resume(ADMIN, "p3", True)
    print("  resume:", r2.status_code, r2.json())
print("  tags md5:", b, "->", md5())

print("=== 4  user -> 任意块  期望 403 ===")
r = start(USER, "给第 2 块打上 x 标签", "p4", "k-p4")
print("  start:", r.status_code, r.json())
