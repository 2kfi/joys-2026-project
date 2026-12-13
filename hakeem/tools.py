from __future__ import annotations

import ast
import json
import math
import operator
import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .devices import DeviceHub


class ToolError(RuntimeError):
    pass


_SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _calculate_node(node: ast.AST, depth: int = 0):
    if depth > 20:
        raise ToolError("Expression is too complex")
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = node.value
    elif isinstance(node, ast.UnaryOp):
        function = _SAFE_OPERATORS.get(type(node.op))
        if function is None:
            raise ToolError("Unsupported operator")
        value = function(_calculate_node(node.operand, depth + 1))
    elif isinstance(node, ast.BinOp):
        function = _SAFE_OPERATORS.get(type(node.op))
        if function is None:
            raise ToolError("Unsupported operator")
        left = _calculate_node(node.left, depth + 1)
        right = _calculate_node(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and abs(right) > 8:
            raise ToolError("Exponent is too large")
        value = function(left, right)
    else:
        raise ToolError("Unsupported expression")
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)) or abs(value) > 1e15:
        raise ToolError("Calculation result is outside the supported range")
    return value


def safe_calculate(expression: str):
    if not isinstance(expression, str) or not expression.strip() or len(expression) > 200:
        raise ToolError("Provide a short arithmetic expression")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ToolError("Invalid arithmetic expression") from exc
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ToolError("Expression is too complex")
    try:
        return _calculate_node(tree.body)
    except (ArithmeticError, OverflowError) as exc:
        raise ToolError("Calculation could not be completed") from exc


BUILTIN_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_time",
            "description": "Get the current local time for an IANA timezone.",
            "parameters": {
                "type": "object",
                "properties": {"timezone": {"type": "string", "description": "IANA timezone, e.g. Asia/Amman"}},
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculator",
            "description": "Evaluate a basic arithmetic expression. Does not execute code.",
            "parameters": {
                "type": "object",
                "properties": {"expression": {"type": "string", "maxLength": 200}},
                "required": ["expression"],
                "additionalProperties": False,
            },
        },
    },
]


def build_tool_list(device_tools: list[dict]) -> tuple[list[dict], dict[str, dict]]:
    schemas = list(BUILTIN_TOOLS)
    mapping: dict[str, dict] = {}
    for item in device_tools:
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", item["name"])[:48]
        exposed_name = "phone_" + safe_name
        if any(existing["function"]["name"] == exposed_name for existing in schemas):
            continue
        parameters = item["input_schema"]
        properties = parameters.get("properties", {}) if isinstance(parameters, dict) else None
        required = parameters.get("required", []) if isinstance(parameters, dict) else None
        if (
            not isinstance(parameters, dict)
            or parameters.get("type") != "object"
            or not isinstance(properties, dict)
            or not isinstance(required, list)
            or any(not isinstance(value, str) or value not in properties for value in required)
            or len(json.dumps(parameters)) > 8000
        ):
            continue
        schemas.append({
            "type": "function",
            "function": {
                "name": exposed_name,
                "description": ("Phone capability: " + item["description"])[:500],
                "parameters": parameters,
            },
        })
        mapping[exposed_name] = item
    return schemas, mapping


async def execute_tool(
    name: str,
    arguments: dict,
    device_mapping: dict[str, dict],
    hub: DeviceHub | None,
    device_id: str,
    timeout: float,
):
    if not isinstance(arguments, dict):
        raise ToolError("Tool arguments must be an object")
    if name == "calculator":
        return {"expression": arguments["expression"], "result": safe_calculate(arguments["expression"])}
    if name == "get_time":
        timezone_name = arguments.get("timezone", "UTC")
        if not isinstance(timezone_name, str) or len(timezone_name) > 80:
            raise ToolError("Invalid timezone")
        try:
            current = datetime.now(ZoneInfo(timezone_name))
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ToolError("Unknown timezone") from exc
        return {"time": current.isoformat(), "timezone": timezone_name}
    item = device_mapping.get(name)
    if item is not None:
        if hub is None:
            raise ToolError("Device tool bridge is unavailable")
        return await hub.invoke(device_id, item["name"], arguments, timeout=timeout)
    raise ToolError("Tool is not available")
