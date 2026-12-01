"""站内助手（agent）子系统。

对外只暴露 `stream_agent`——换引擎（pydantic-ai / 自研 / 其它）只需替换 engine.py。
"""

from app.services.agent.engine import stream_agent
from app.services.agent.tool_registry import get_registry

__all__ = ["stream_agent", "get_registry"]
