"""Deterministic calculator tool with a safe ast-based evaluator.

No eval() is ever used. Only whitelisted AST nodes, names and functions
are evaluated; anything else returns a structured error.
"""

import ast
import math
import re
from typing import Dict, Any

from services.tools import Tool


class CalculatorTool(Tool):
    """Calculate mathematical expressions and financial helpers."""

    name = "calculator"
    description = (
        "Calculate arithmetic expressions, percentages, GST, unit "
        "conversions and financial calculations exactly."
    )

    ALLOWED_FUNCS = {
        "sqrt": math.sqrt,
        "abs": abs,
        "round": round,
        "min": min,
        "max": max,
        "floor": math.floor,
        "ceil": math.ceil,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "pow": pow,
        "gst": lambda amount, rate: round(amount * (1 + rate / 100), 2),
        "percent": lambda total, pct: round(total * pct / 100, 2),
        "c_to_f": lambda c: round(c * 9 / 5 + 32, 2),
        "f_to_c": lambda f: round((f - 32) * 5 / 9, 2),
        "km_to_miles": lambda km: round(km * 0.621371, 2),
        "miles_to_km": lambda miles: round(miles * 1.609344, 2),
        "kg_to_lb": lambda kg: round(kg * 2.20462, 2),
        "lb_to_kg": lambda lb: round(lb / 2.20462, 2),
    }

    ALLOWED_NAMES = {
        "pi": math.pi,
        "e": math.e,
    }

    ALLOWED_NODES = (
        ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
        ast.Name, ast.Call, ast.Load, ast.operator, ast.unaryop,
        ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
        ast.Pow, ast.USub, ast.UAdd,
    )

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Mathematical expression to evaluate",
                }
            },
            "required": ["expression"],
        }

    @classmethod
    def _eval_node(cls, node, env: Dict[str, Any]) -> Any:
        """Recursive evaluator over the whitelisted AST nodes."""
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise ValueError(f"unknown name: {node.id}")
            return env[node.id]
        if isinstance(node, ast.UnaryOp):
            val = cls._eval_node(node.operand, env)
            if isinstance(node.op, ast.UAdd):
                return +val
            if isinstance(node.op, ast.USub):
                return -val
            raise ValueError("unsupported unary operator")
        if isinstance(node, ast.BinOp):
            left = cls._eval_node(node.left, env)
            right = cls._eval_node(node.right, env)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.FloorDiv):
                return left // right
            if isinstance(node.op, ast.Mod):
                return left % right
            if isinstance(node.op, ast.Pow):
                return left ** right
            raise ValueError("unsupported binary operator")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("only named functions are allowed")
            func = env.get(node.func.id)
            if not callable(func):
                raise ValueError(f"unknown function: {node.func.id}")
            args = [cls._eval_node(a, env) for a in node.args]
            return func(*args)
        raise ValueError(f"unsupported construct: {type(node).__name__}")

    @classmethod
    def safe_eval(cls, expression: str) -> float:
        """Evaluate a whitelisted mathematical expression safely (no eval)."""
        if not expression or len(expression) > 200:
            raise ValueError("expression too long or empty")
        tree = ast.parse(expression, mode="eval")
        env = dict(cls.ALLOWED_NAMES, **cls.ALLOWED_FUNCS)
        result = cls._eval_node(tree.body, env)
        return result

    @classmethod
    def clean_expression(cls, text: str) -> str:
        """Strip question words/punctuation to leave a bare expression."""
        expr = text.strip()
        expr = re.sub(r"^what(\x27s| is|s)?\s*", "", expr, flags=re.IGNORECASE)
        expr = re.sub(r"^(calculate|compute|solve|evaluate|find|how much is|what is the value of|value of)\s*",
                      "", expr, flags=re.IGNORECASE)
        expr = re.sub(r"\^", "**", expr)
        expr = re.sub(r"[?=.\s]+$", "", expr)
        return expr.strip()

    @classmethod
    def phrase_to_expression(cls, text: str) -> str:
        """Convert natural-language math phrases into a safe expression."""
        t = text.lower().strip()
        # '15% of 200' / '15 percent of 200'
        m = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s+(\d+(?:\.\d+)?)", t)
        if m:
            return f"percent({m.group(1)}, {m.group(2)})"
        m = re.search(r"(\d+(?:\.\d+)?)\s*percent\s+of\s+(\d+(?:\.\d+)?)", t)
        if m:
            return f"percent({m.group(1)}, {m.group(2)})"
        # 'add gst 18% to 1000' / 'gst of 18% on 1000'
        m = re.search(r"gst(?: of)?\s+(\d+(?:\.\d+)?)\s*%\s*(?:to|on|for)?\s*(\d+(?:\.\d+)?)", t)
        if m:
            return f"gst({m.group(2)}, {m.group(1)})"
        # 'square root of 81' / 'sqrt of 81'
        m = re.search(r"(?:square root|sqrt)\s+of\s+(\d+(?:\.\d+)?)", t)
        if m:
            return f"sqrt({m.group(1)})"
        # unit conversions: '100 c to f', 'c to f 100', '10 km to miles'
        conv = [
            (r"([\d.]+)\s*(?:°?\s*c)\s*(?:to|in)\s*(?:°?\s*f)", "c_to_f"),
            (r"([\d.]+)\s*(?:°?\s*f)\s*(?:to|in)\s*(?:°?\s*c)", "f_to_c"),
            (r"([\d.]+)\s*km\s*(?:to|in)\s*miles?", "km_to_miles"),
            (r"([\d.]+)\s*miles?\s*(?:to|in)\s*km", "miles_to_km"),
            (r"([\d.]+)\s*kg\s*(?:to|in)\s*(?:lb|lbs?)", "kg_to_lb"),
            (r"([\d.]+)\s*(?:lb|lbs?)\s*(?:to|in)\s*kg", "lb_to_kg"),
        ]
        for pattern, fn in conv:
            m = re.search(pattern, t)
            if m:
                return f"{fn}({m.group(1)})"
        return cls.clean_expression(text)

    def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the calculator tool."""
        expression = (arguments.get("expression") or "").strip()
        if not expression:
            return {"error": "no expression provided"}
        expr = self.phrase_to_expression(expression)
        try:
            result = self.safe_eval(expr)
            return {
                "expression": expr,
                "result": result,
                "formatted": f"{result:,.4f}".rstrip("0").rstrip(".") if isinstance(result, float) else str(result),
            }
        except Exception as e:
            return {"error": str(e), "expression": expr}