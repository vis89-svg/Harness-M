"""Deterministic tool router.

Decides, without any LLM involvement, whether the current user message
should be answered with a deterministic tool (calculator, datetime, or a
document/file operation). Returns None when no tool applies - the normal
search/weather/grounded-LLM path then handles the message as before.

The router deliberately runs BEFORE the search intent check for its own
patterns so exact computations and time answers are never left to the
model or diluted by web snippets.
"""

import re
from typing import Dict, Any, Optional

from services.tools import Tool
from services.tools.calculator import CalculatorTool
from services.tools.datetime_tool import DateTimeTool


class ToolRouter:
    """Routes user messages to the deterministic tool layer."""

    # Order matters: calculator patterns are very specific.
    CALCULATOR_PATTERNS = [
        # bare arithmetic with operators between digits
        re.compile(r"\d\s*[+\-*/%^]\s*\d"),
        # percentage phrases
        re.compile(r"\d+(?:\.\d+)?\s*%?\s*percent\s+of\s+\d"),
        re.compile(r"\d+(?:\.\d+)?\s*%\s+of\s+\d"),
        # gst
        re.compile(r"\bgst\b"),
        # unit conversions
        re.compile(r"\d+(?:\.\d+)?\s*(?:°?\s*c|°?\s*f|km|kg|lb|lbs?|miles?)\s*(?:to|in)\s"),
        # roots
        re.compile(r"\b(square root|sqrt)\b"),
        # verb triggers must have a digit very close to the verb, so
        # natural-language queries like "how much is the cheapest flight
        # from Kochi to Delhi on August 19, 2026?" never route here
        re.compile(r"\b(calculate|compute|evaluate|solve|how much is|what is the value of)\b[^a-z]{0,12}?\d"),
    ]

    DATETIME_PATTERNS = [
        re.compile(r"\bwhat time is it in\b|\bcurrent time in\b|\btime in [a-z ]+\b"),
        re.compile(r"\bwhat date is it in\b|\btoday's date in\b"),
        re.compile(r"\bconvert\b.*\b(to|in)\b"),
        re.compile(r"\bdays? (until|before|from|between)\b"),
        re.compile(r"\bhow many days\b"),
        re.compile(r"\bnext (monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"),
        re.compile(r"\badd\s+\d+\s+days?\s+to\b"),
        re.compile(r"\b\d+\s+days?\s+from\s+now\b"),
        re.compile(r"\bwhat date is\b"),
    ]

    # Document operations routed to the file layer (Phase 2)
    # (my|this|the) may be followed by an optional adjective ("uploaded csv")
    _FILE_NOUNS = r"file|pdf|document|excel|xlsx|spreadsheet|csv|sheet|attachment|uploaded"
    DOCUMENT_PATTERNS = [
        re.compile(
            r"\b(summarize|analyse|analyze|read|extract|compare|inspect|look at)\b"
            r".*\b(my|this|the)(\s+\w+)?\s*(" + _FILE_NOUNS + r")\b"
        ),
        re.compile(
            r"\b(my|this|the)(\s+\w+)?\s*(" + _FILE_NOUNS + r")\b"
            r".*\b(summarize|analyse|analyze|read|extract|compare|inspect|"
            r"explain|about|tell me)\b"
        ),
        re.compile(r"\bcreate\b.*\b(excel|xlsx|spreadsheet|sheet)\b"),
        re.compile(r"\bmake\b.*\b(excel|xlsx|spreadsheet|sheet)\b"),
    ]

    def route(self, user_content: str, user=None, attached_file_id=None) -> Optional[Dict[str, Any]]:
        """Return a tool action dict, or None when no tool applies.

        Action dicts:
          {"tool": "calculator", "result": {...}, "block": "..."}
          {"tool": "datetime", "result": {...}, "block": "..."}
          {"tool": "file_document", "file": <File>, "block": "..."}
          {"tool": "xlsx_create", "query": <text>, ...}

        attached_file_id: when the caller explicitly attached a file to the
        message, it takes precedence over the user's most recent file.
        """
        if not user_content:
            return None
        text = user_content.strip()
        lower = text.lower()

        # An explicitly attached file is authoritative: any question that is
        # not a calculator/datetime query is answered from that document.
        if attached_file_id:
            is_calc = any(p.search(lower) for p in self.CALCULATOR_PATTERNS)
            is_dt = any(p.search(lower) for p in self.DATETIME_PATTERNS)
            if not is_calc and not is_dt:
                action = self._route_document(text, user, attached_file_id)
                if action:
                    return action
            if not is_calc and is_dt:
                pass  # datetime wins over document for time questions
            # fall through to normal pattern routing below

        # Document questions first (they are unambiguous and authoritative)
        if any(p.search(lower) for p in self.DOCUMENT_PATTERNS):
            action = self._route_document(text, user, attached_file_id)
            if action:
                return action

        if any(p.search(lower) for p in self.CALCULATOR_PATTERNS):
            tool = Tool.get_tool("calculator")
            if tool:
                result = tool.execute({"expression": text})
                block = self._format_block(
                    "calculator", result, "The calculation below is exact - "
                    "present its value as-is and never recompute it."
                )
                return {"tool": "calculator", "result": result, "block": block}

        if any(p.search(lower) for p in self.DATETIME_PATTERNS):
            tool = Tool.get_tool("datetime")
            if tool:
                result = tool.execute({"query": text})
                block = self._format_block(
                    "datetime", result, "The values below are tool-computed "
                    "and exact. If an 'answer' sentence is provided, use it "
                    "verbatim as the core of your reply - do not re-derive "
                    "or adjust any number or date in it."
                )
                return {"tool": "datetime", "result": result, "block": block}

        return None

    def _route_document(self, text: str, user, attached_file_id=None) -> Optional[Dict[str, Any]]:
        """Route document questions to the user's files."""
        from files.models import File

        if not user or not user.is_authenticated:
            return None
        lower = text.lower()
        is_create = bool(
            re.search(r"\b(create|make)\b.*\b(excel|xlsx|spreadsheet|sheet)\b", lower)
        )
        if is_create:
            return {
                "tool": "xlsx_create",
                "query": text,
            }
        if attached_file_id:
            try:
                file = File.objects.get(
                    pk=attached_file_id, user=user, deleted=False
                )
            except File.DoesNotExist:
                file = None
            if file:
                return {
                    "tool": "file_document",
                    "file_id": file.id,
                    "file": file,
                    "query": text,
                }
            return None
        file = File.objects.filter(user=user, deleted=False).order_by(
            "-uploaded_at", "-id"
        ).first()
        if not file:
            return None
        return {
            "tool": "file_document",
            "file_id": file.id,
            "file": file,
            "query": text,
        }

    @staticmethod
    def _format_block(tool_name: str, result: Dict[str, Any], rule: str) -> str:
        """Format the tool result as a grounded evidence block."""
        lines = [f"Tool result ({tool_name}):"]
        for key, value in result.items():
            lines.append(f"{key}: {value}")
        lines.append(rule)
        lines.append(
            "GROUNDING RULE: every number, date and time in your answer must "
            "match this tool result exactly. Do not invent, round, or "
            "recompute anything. UNKNOWN != FALSE: if the tool returned an "
            "error, say you could not compute it and do not guess."
        )
        return "\n".join(lines)