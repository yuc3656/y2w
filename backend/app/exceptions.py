"""自定义业务异常，消息可安全展示给用户"""


class BusinessException(Exception):
    """业务异常 —— 消息会正常返回给前端展示"""

    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)
