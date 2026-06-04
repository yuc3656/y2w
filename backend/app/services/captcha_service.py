"""图形验证码服务

生成随机算术验证码，服务端缓存验证码答案，5分钟过期。
"""

import random
import string
import time
import logging

logger = logging.getLogger(__name__)

# 验证码缓存：{captcha_id: {"answer": str, "expires_at": float}}
_captcha_store: dict = {}

CAPTCHA_EXPIRE_SECONDS = 300  # 5 分钟


def generate_captcha() -> tuple[str, str, str]:
    """
    生成图形验证码

    Returns:
        (captcha_id, question_text, answer)
        - captcha_id: 验证码唯一 ID，传给前端
        - question_text: 展示给用户的算术题，如 "3 + 7 = ?"
        - answer: 正确答案字符串
    """
    a = random.randint(1, 20)
    b = random.randint(1, 20)
    op = random.choice(["+", "-", "×"])

    if op == "+":
        answer = a + b
    elif op == "-":
        # 确保非负
        if a < b:
            a, b = b, a
        answer = a - b
    else:  # ×
        a = random.randint(1, 9)
        b = random.randint(1, 9)
        answer = a * b

    captcha_id = "".join(random.choices(string.ascii_lowercase + string.digits, k=16))
    question = f"{a} {op} {b} = ?"

    _captcha_store[captcha_id] = {
        "answer": str(answer),
        "expires_at": time.time() + CAPTCHA_EXPIRE_SECONDS,
    }

    # 清理过期验证码
    _cleanup_expired()

    return captcha_id, question, str(answer)


def verify_captcha(captcha_id: str, user_answer: str) -> bool:
    """
    验证验证码

    Args:
        captcha_id: 验证码 ID
        user_answer: 用户输入的答案

    Returns:
        是否正确
    """
    entry = _captcha_store.pop(captcha_id, None)
    if not entry:
        return False
    if time.time() > entry["expires_at"]:
        return False
    return entry["answer"] == user_answer.strip()


def _cleanup_expired():
    """清理过期的验证码"""
    now = time.time()
    expired = [k for k, v in _captcha_store.items() if now > v["expires_at"]]
    for k in expired:
        del _captcha_store[k]
