"""AI assistant / agent harness for Trade Game (PLT-006).

The package wraps local services as read-only tools, exposes an OpenAI-compatible
chat/tool loop, a skill library (SKILL.md + zip import) and an MCP endpoint.
All data stays on this machine; API keys are never returned to the renderer.
"""

from .service import AiService

__all__ = ["AiService"]
