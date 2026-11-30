"""
The tool registry: each tool's name, description, input schema and handler.

A handler is ``async (api, **arguments) -> dict``; the server validates the arguments against
the schema first, so a handler sees only the properties its schema declares.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from client import Api

Handler = Callable[..., Awaitable[dict]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Handler


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, properties: dict[str, Any], required: tuple[str, ...] = ()):
    """Register a handler; its input schema refuses properties it does not declare."""

    def register(handler: Handler) -> Handler:
        if name in TOOLS:
            raise ValueError(f"tool {name} registered twice")
        schema: dict[str, Any] = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        if required:
            schema["required"] = list(required)
        TOOLS[name] = Tool(name, description, schema, handler)
        return handler

    return register


async def call(api: Api, name: str, arguments: dict[str, Any]) -> dict:
    return await TOOLS[name].handler(api, **arguments)


def uuid_property(description: str) -> dict[str, Any]:
    return {"type": "string", "format": "uuid", "description": description}


def paging(default_limit: int = 20) -> dict[str, Any]:
    return {
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 200,
            "default": default_limit,
            "description": "Max results to return.",
        },
        "offset": {
            "type": "integer",
            "minimum": 0,
            "default": 0,
            "description": "Pagination offset.",
        },
    }
