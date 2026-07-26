"""请求级日志上下文

通过 contextvars + LoggingFilter 实现每条日志自动携带 request_id 和 user_no，
现有 logger 调用无需任何修改。
"""

import contextvars
import logging

# 请求级上下文变量
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
user_no_var: contextvars.ContextVar[str] = contextvars.ContextVar("user_no", default="-")


class RequestContextFilter(logging.Filter):
    """自动将 request_id 和 user_no 注入到每条日志记录"""

    def filter(self, record):
        record.request_id = request_id_var.get("-")
        record.user_no = user_no_var.get("-")
        return True
