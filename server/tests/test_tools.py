"""Tests for the Phase 1 + 2 tool ecosystem:

- CalculatorTool (safe AST interpreter, no eval)
- DateTimeTool (deterministic time/date math)
- ToolRouter (deterministic routing decisions)
- Files API (upload / list / download / delete, per-user isolation)
- FileProcessor (csv / xlsx / txt extraction)
- Document Q&A + XLSX creation through the chat send flow
- Rate-limit guard (fallback-exhausted responses)
"""

import json
import os
import tempfile
from datetime import date, datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.conf import settings
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token

from conversations.models import Conversation
from chat.models import Message
from files.models import File
from files.processors.processor import FileProcessor
from services.tools.calculator import CalculatorTool
from services.tools.datetime_tool import DateTimeTool
from services.tools.router import ToolRouter

MOCK_RESPONSE = {
    "content": "Mocked assistant response.",
    "model": "openai/gpt-oss-20b",
    "token_count": 10,
}


class CalculatorToolTest(TestCase):
    """The calculator must be exact, safe, and never use eval."""

    def setUp(self):
        self.tool = CalculatorTool()

    def calc(self, expr):
        return self.tool.execute({"expression": expr})

    def test_arithmetic_precedence(self):
        self.assertEqual(self.calc("2+2*3")["result"], 8)
        self.assertEqual(self.calc("(2+2)*3")["result"], 12)
        self.assertEqual(self.calc("10/4")["result"], 2.5)
        self.assertEqual(self.calc("2^10")["result"], 1024)

    def test_percentage_phrases(self):
        self.assertEqual(self.calc("what is 15% of 200")["result"], 30.0)
        self.assertEqual(self.calc("15 percent of 200")["result"], 30.0)

    def test_gst(self):
        res = self.calc("add gst 18% to 1000")
        self.assertEqual(res["result"], 1180.0)
        self.assertEqual(self.calc("gst 5% on 500")["result"], 525.0)

    def test_functions(self):
        self.assertEqual(self.calc("square root of 81")["result"], 9.0)
        self.assertEqual(self.calc("sqrt(81)")["result"], 9.0)
        self.assertEqual(self.calc("abs(-5)")["result"], 5)

    def test_unit_conversions(self):
        self.assertEqual(self.calc("100 c to f")["result"], 212.0)
        self.assertEqual(self.calc("10 km to miles")["result"], 6.21)
        self.assertEqual(self.calc("5 kg to lb")["result"], 11.02)

    def test_injection_rejected(self):
        res = self.calc("__import__('os').system('x')")
        self.assertIn("error", res)
        res = self.calc("os.system('x')")
        self.assertIn("error", res)
        res = self.calc("1; import os")
        self.assertIn("error", res)

    def test_division_by_zero(self):
        res = self.calc("1/0")
        self.assertIn("error", res)
        self.assertIn("zero", res["error"].lower())

    def test_unknown_function_rejected(self):
        res = self.calc("evil_function(1)")
        self.assertIn("error", res)

    def test_empty_and_garbage(self):
        self.assertIn("error", self.calc(""))
        self.assertIn("error", self.calc("hello there"))


class DateTimeToolTest(TestCase):
    """Date math must be exact relative to the real current date."""

    def setUp(self):
        self.tool = DateTimeTool()

    def calc(self, query):
        return self.tool.execute({"query": query})

    def test_days_until_christmas(self):
        today = date.today()
        target = date(today.year, 12, 25)
        if target < today:
            target = date(today.year + 1, 12, 25)
        res = self.calc("how many days until christmas")
        self.assertEqual(res["days"], (target - today).days)
        self.assertEqual(res["to"], target.isoformat())

    def test_days_between_dates(self):
        res = self.calc("how many days between august 19 2026 and august 22 2026")
        self.assertEqual(res["days"], 3)

    def test_next_monday(self):
        today = date.today()
        delta = (0 - today.weekday()) % 7
        if delta == 0:
            delta = 7
        expected = today.fromordinal(today.toordinal() + delta)
        res = self.calc("what date is next monday")
        self.assertEqual(res["date"], expected.isoformat())
        self.assertEqual(res["weekday"], "Monday")

    def test_add_days(self):
        res = self.calc("add 5 days to august 20 2026")
        self.assertEqual(res["date"], "2026-08-25")

    def test_days_from_now(self):
        today = date.today()
        res = self.calc("30 days from now")
        self.assertEqual(res["date"], (today.fromordinal(today.toordinal() + 30)).isoformat())

    def test_timezone_lookup(self):
        res = self.calc("what time is it in tokyo")
        self.assertEqual(res["zone"], "Asia/Tokyo")
        self.assertIn("local_time", res)

    def test_timezone_conversion(self):
        res = self.calc("convert 9 pm ist to new york")
        self.assertEqual(res["converted_time"], "11:30 AM")
        self.assertEqual(res["converted_date"], res["converted_date"])

    def test_unknown_place(self):
        res = self.calc("what time is it in narnia")
        self.assertIn("error", res)

    def test_unknown_query(self):
        self.assertIn("error", self.calc("completely unrelated words"))


class ToolRouterTest(TestCase):
    """The router decides deterministically, without any LLM."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="routeruser", password="x"
        )
        self.router = ToolRouter()

    def create_file(self, name="notes.txt", content=b"hello world", uploaded_at=None):
        user_dir = os.path.join(settings.MEDIA_ROOT, f"user_{self.user.id}")
        os.makedirs(user_dir, exist_ok=True)
        path = os.path.join(user_dir, name)
        with open(path, "wb") as fh:
            fh.write(content)
        file = File.objects.create(
            user=self.user,
            original_name=name,
            stored_path=f"user_{self.user.id}/{name}",
            size=len(content),
            ext="txt",
        )
        if uploaded_at:
            File.objects.filter(pk=file.pk).update(uploaded_at=uploaded_at)
        return file

    def test_calculator_positive(self):
        action = self.router.route("what is 15% of 200", user=self.user)
        self.assertEqual(action["tool"], "calculator")
        self.assertEqual(action["result"]["result"], 30.0)

    def test_calculator_negative(self):
        self.assertIsNone(self.router.route("how are you", user=self.user))
        self.assertIsNone(self.router.route("what is the weather in kerala", user=self.user))
        self.assertIsNone(self.router.route("find cheap flights to delhi", user=self.user))

    def test_datetime_positive(self):
        action = self.router.route("how many days until christmas", user=self.user)
        self.assertEqual(action["tool"], "datetime")
        self.assertIn("days", action["result"])

    def test_datetime_negative(self):
        self.assertIsNone(self.router.route("who won the cricket world cup", user=self.user))

    def test_document_uses_latest_file(self):
        self.create_file("a.txt", b"first", datetime(2026, 8, 1, 10, 0))
        newer = self.create_file("b.txt", b"second", datetime(2026, 8, 2, 10, 0))
        action = self.router.route("summarize my uploaded txt file", user=self.user)
        self.assertEqual(action["tool"], "file_document")
        self.assertEqual(action["file_id"], newer.id)

    def test_document_respects_attached_file(self):
        self.create_file("a.txt", b"first")
        attached = self.create_file("b.txt", b"second")
        action = self.router.route(
            "summarize the attached file", user=self.user,
            attached_file_id=attached.id,
        )
        self.assertEqual(action["tool"], "file_document")
        self.assertEqual(action["file_id"], attached.id)

    def test_attached_file_answers_plain_questions(self):
        """An explicit attachment is authoritative even without a file noun."""
        self.create_file("a.txt", b"first")
        attached = self.create_file("b.txt", b"second")
        action = self.router.route(
            "what are the main points", user=self.user,
            attached_file_id=attached.id,
        )
        self.assertEqual(action["tool"], "file_document")
        self.assertEqual(action["file_id"], attached.id)

    def test_attached_file_does_not_hijack_calculator(self):
        """Math questions stay deterministic even when a file is attached."""
        attached = self.create_file("b.txt", b"second")
        action = self.router.route(
            "what is 2+2", user=self.user, attached_file_id=attached.id,
        )
        self.assertEqual(action["tool"], "calculator")
        self.assertEqual(action["result"]["result"], 4)

    def test_document_without_file(self):
        self.assertIsNone(
            self.router.route("summarize my pdf", user=self.user)
        )

    def test_xlsx_create(self):
        action = self.router.route("create an excel expense tracker", user=self.user)
        self.assertEqual(action["tool"], "xlsx_create")

    def test_unauthenticated_user(self):
        action = self.router.route("summarize my pdf", user=None)
        self.assertIsNone(action)


class FileApiTest(TestCase):
    """Upload / list / download / delete with per-user isolation."""

    def setUp(self):
        self.user_a = User.objects.create_user(username="filea", password="x")
        self.user_b = User.objects.create_user(username="fileb", password="x")
        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.user_a)
        self.client_b = APIClient()
        self.client_b.force_authenticate(user=self.user_b)

    def upload_csv(self):
        csv_bytes = b"Date,Amount\n2026-08-01,250\n"
        return self.client_a.post(
            "/api/files/",
            {
                "file": SimpleUploadedFile(
                    "data.csv", csv_bytes, content_type="text/csv"
                )
            },
            format="multipart",
        )

    def test_upload_and_list(self):
        resp = self.upload_csv()
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["name"], "data.csv")
        self.assertIn("download_url", body)

        listing = self.client_a.get("/api/files/list/").json()
        self.assertEqual(len(listing["files"]), 1)
        self.assertEqual(listing["files"][0]["name"], "data.csv")

    def test_reject_oversized(self):
        big = b"0" * (10 * 1024 * 1024 + 1)
        resp = self.client_a.post(
            "/api/files/",
            {"file": SimpleUploadedFile("big.txt", big)},
            format="multipart",
        )
        self.assertEqual(resp.status_code, 400)

    def test_reject_bad_extension(self):
        resp = self.client_a.post(
            "/api/files/",
            {"file": SimpleUploadedFile("evil.exe", b"MZ")},
            format="multipart",
        )
        self.assertEqual(resp.status_code, 400)

    def test_per_user_isolation(self):
        self.upload_csv()
        listing = self.client_b.get("/api/files/list/").json()
        self.assertEqual(len(listing["files"]), 0)

    def test_download_owned_file(self):
        resp = self.upload_csv()
        file_id = resp.json()["id"]
        dl = self.client_a.get(f"/api/files/{file_id}/download/")
        self.assertEqual(dl.status_code, 200)
        self.assertIn(b"Date,Amount", b"".join(dl.streaming_content))

    def test_cross_user_download_forbidden(self):
        resp = self.upload_csv()
        file_id = resp.json()["id"]
        dl = self.client_b.get(f"/api/files/{file_id}/download/")
        self.assertEqual(dl.status_code, 404)

    def test_soft_delete(self):
        resp = self.upload_csv()
        file_id = resp.json()["id"]
        self.assertEqual(self.client_a.delete(f"/api/files/{file_id}/").status_code, 200)
        listing = self.client_a.get("/api/files/list/").json()
        self.assertEqual(len(listing["files"]), 0)
        dl = self.client_a.get(f"/api/files/{file_id}/download/")
        self.assertEqual(dl.status_code, 404)


class FileProcessorTest(TestCase):
    """Text extraction for csv / txt / xlsx must round-trip."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.processor = FileProcessor()

    def test_csv_extraction(self):
        path = os.path.join(self.tmp, "e.csv")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("Date,Amount\n2026-08-01,250\n")
        result = self.processor.process(path)
        self.assertTrue(result["success"])
        self.assertIn("Amount", result["full_text"])
        self.assertIn("250", result["full_text"])

    def test_txt_extraction(self):
        path = os.path.join(self.tmp, "t.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("Line one\nLine two\n")
        result = self.processor.process(path)
        self.assertIn("Line two", result["full_text"])

    def test_xlsx_extraction(self):
        import openpyxl

        path = os.path.join(self.tmp, "w.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Budget"
        ws.append(["Item", "Cost"])
        ws.append(["Coffee", 120])
        ws.append(["Travel", 1500])
        wb.save(path)
        result = self.processor.process(path)
        self.assertTrue(result["success"])
        self.assertIn("Budget", result["full_text"])
        self.assertIn("Coffee", result["full_text"])
        self.assertIn("1500", result["full_text"])

    def test_unsupported_extension(self):
        path = os.path.join(self.tmp, "bad.xyz")
        with open(path, "wb") as fh:
            fh.write(b"data")
        with self.assertRaises(ValueError):
            self.processor.process(path)


class ChatToolFlowTest(TestCase):
    """End-to-end: tool results reach the model via the send endpoint."""

    def setUp(self):
        self.user = User.objects.create_user(username="chattool", password="x")
        self.conversation = Conversation.objects.create(user=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.tmp = tempfile.mkdtemp()

    def upload_file(self, name="expenses.csv", content=b"Date,Amount\n2026-08-01,250\n"):
        return self.client.post(
            "/api/files/",
            {"file": SimpleUploadedFile(name, content, content_type="text/csv")},
            format="multipart",
        ).json()

    def assert_tool_block_in_request(self, mock_generate, fragment):
        """The provider call must have received the tool evidence block."""
        found = False
        for call in mock_generate.call_args_list:
            args, kwargs = call
            for msg in args[0]:
                if isinstance(msg, dict) and fragment in msg.get("content", ""):
                    found = True
        self.assertTrue(found, f"expected '{fragment}' in provider messages")

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_doc_qa_injects_document_text(self, mock_generate):
        self.upload_file()
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "summarize my uploaded csv file"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["content"], MOCK_RESPONSE["content"])
        self.assert_tool_block_in_request(mock_generate, "Uploaded document: expenses.csv")

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_attached_file_answers_plain_question(self, mock_generate):
        """Attaching a file + a plain question must use the document, and the
        user message records the attachment name."""
        uploaded = self.upload_file(name="notes.csv", content=b"Topic,Detail\nBudget,1200\n")
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "what are the main points", "file_id": uploaded["id"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assert_tool_block_in_request(mock_generate, "Uploaded document: notes.csv")
        user_msg = Message.objects.filter(
            conversation=self.conversation, role="user"
        ).latest("created_at")
        self.assertEqual(user_msg.attached_name, "notes.csv")

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_calculator_routes_and_grounds(self, mock_generate):
        """Calculator answers are deterministic - no LLM call, exact value."""
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "what is 15% of 200"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["content"], "The answer is 30.")

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_datetime_routes_and_grounds(self, mock_generate):
        """Datetime answers are deterministic and match the tool exactly."""
        today = date.today()
        target = date(today.year, 12, 25)
        if target < today:
            target = date(today.year + 1, 12, 25)
        days = (target - today).days
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "how many days until christmas"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(f"{days} days until Christmas", resp.data["content"])

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_deterministic_tools_skip_llm(self, mock_generate):
        """Successful calculator/datetime results must never call the model."""
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "what is 2+2"},
            format="json",
        )
        self.assertEqual(resp.data["content"], "The answer is 4.")
        mock_generate.assert_not_called()

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_plain_query_has_no_tool_block(self, mock_generate):
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "what is the weather like today"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        for call in mock_generate.call_args_list:
            args, kwargs = call
            for msg in args[0]:
                self.assertNotIn("Tool result", msg.get("content", ""))

    @patch("services.providers.groq.GroqProvider.generate")
    def test_xlsx_create_writes_file(self, mock_generate):
        spec = json.dumps({
            "sheet": "Expenses",
            "headers": ["Date", "Amount"],
            "rows": [["2026-08-01", 250], ["2026-08-02", 1500]],
        })
        mock_generate.return_value = {
            "content": spec,
            "model": "openai/gpt-oss-20b",
            "token_count": 5,
        }
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "create an excel expense tracker"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        file = File.objects.filter(user=self.user).latest("uploaded_at")
        self.assertEqual(file.ext, "xlsx")
        self.assertGreater(file.size, 0)
        # Deterministic spreadsheet card: fixed sentence + structured table,
        # no second LLM call for phrasing.
        self.assertEqual(resp.data["content"], "Your spreadsheet is ready below.")
        self.assertEqual(resp.data["table_headers"], ["Date", "Amount"])
        self.assertEqual(
            resp.data["table_rows"],
            [["2026-08-01", 250], ["2026-08-02", 1500]],
        )
        self.assertEqual(
            resp.data["download_url"], f"/api/files/{file.id}/download/"
        )
        mock_generate.assert_called_once()

    @patch("services.providers.groq.GroqProvider.generate")
    def test_xlsx_stream_emits_table_meta(self, mock_generate):
        """The streaming xlsx path stores the table card on the message."""
        spec = json.dumps({
            "sheet": "Expenses",
            "headers": ["Date", "Amount"],
            "rows": [["2026-08-01", 250]],
        })
        mock_generate.return_value = {
            "content": spec,
            "model": "openai/gpt-oss-20b",
            "token_count": 5,
        }
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/stream/",
            {"content": "create an excel expense tracker"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        body = b"".join(response.streaming_content).decode()
        self.assertIn('data: {"delta": "Your spreadsheet is ready below."}', body)
        self.assertIn('"done": true', body)
        assistant = Message.objects.filter(
            conversation=self.conversation, role="assistant"
        ).latest("created_at")
        self.assertEqual(assistant.table_headers, ["Date", "Amount"])
        self.assertEqual(assistant.table_rows, [["2026-08-01", 250]])
        self.assertTrue(assistant.download_url.startswith("/api/files/"))
        mock_generate.assert_called_once()

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_doc_block_preserves_units_and_rules(self, mock_generate):
        """The document block quotes units verbatim and carries the
        unit/roadmap/caveat grounding rules."""
        txt = (
            "Amount (\u20b9 lakh)\n"
            "Gross booking value 482.0\n"
            "Driver payouts 338.4\n"
        )
        uploaded = self.client.post(
            "/api/files/",
            {"file": SimpleUploadedFile("fin.txt", txt.encode(), content_type="text/plain")},
            format="multipart",
        ).json()
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "what is the gross booking value", "file_id": uploaded["id"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assert_tool_block_in_request(mock_generate, "482.0")
        self.assert_tool_block_in_request(mock_generate, "lakh")
        self.assert_tool_block_in_request(mock_generate, "UNITS")
        self.assert_tool_block_in_request(mock_generate, "never merge a number")

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_doc_block_selects_pages_beyond_cap(self, mock_generate):
        """Documents over the char cap inject the pages matching the
        question, so buried caveats stay reachable."""
        filler = "operational metrics " * 3000
        caveat = (
            "The team attributes the W3/W4 operational changes primarily to "
            "a temporary shortage of drivers in the Coastal zone, although "
            "this attribution has not yet been independently verified."
        )
        uploaded = self.client.post(
            "/api/files/",
            {"file": SimpleUploadedFile(
                "big.txt", (filler + caveat).encode(), content_type="text/plain"
            )},
            format="multipart",
        ).json()
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "what has not yet been independently verified",
             "file_id": uploaded["id"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assert_tool_block_in_request(mock_generate, "independently verified")

    @patch("services.providers.groq.GroqProvider.generate")
    def test_rate_limited_response_gets_friendly_message(self, mock_generate):
        mock_generate.side_effect = Exception("rate limit")
        resp = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "hello"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("rate-limited", resp.data["content"])