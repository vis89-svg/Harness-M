"""Integration tests for the full chat request flow.

Exercises: send -> title generation -> regenerate -> edit -> observability,
with the AI provider mocked so no external API calls are made.
"""

from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from conversations.models import Conversation
from chat.models import Message
from observability.models import UsageRecord
from rest_framework.authtoken.models import Token


MOCK_RESPONSE = {
    "content": "This is a mocked assistant response.",
    "model": "openai/gpt-oss-20b",
    "token_count": 12,
}


class AuthFlowTest(TestCase):
    """Test the auth API endpoints."""

    def setUp(self):
        self.client = APIClient()

    def test_register_login_logout_me(self):
        """Register, login, me, logout flow."""
        # Register
        response = self.client.post(
            "/api/auth/register/",
            {"username": "newuser", "email": "new@example.com", "password": "secret123"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        token = response.data["token"]
        self.assertTrue(token)

        # me with token
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["username"], "newuser")

        # Logout deletes token
        response = self.client.post("/api/auth/logout/")
        self.assertEqual(response.status_code, 200)

        # Token no longer valid
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, 401)

    def test_login_invalid_credentials(self):
        """Invalid login returns 401."""
        response = self.client.post(
            "/api/auth/login/",
            {"username": "nobody", "password": "wrong"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_login_valid_credentials(self):
        """Valid login returns a token."""
        user = User.objects.create_user(username="existing", password="secret123")
        response = self.client.post(
            "/api/auth/login/",
            {"username": "existing", "password": "secret123"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)


class FakeDelta:
    content = None

    def __init__(self, content):
        self.content = content


class FakeChoice:
    def __init__(self, delta):
        self.delta = delta


class FakeChunk:
    def __init__(self, text):
        self.choices = [FakeChoice(FakeDelta(text))]


class ChatFlowTest(TestCase):
    """Test the full chat request flow."""
    
    def setUp(self):
        self.user = User.objects.create_user(
            username="flowuser",
            email="flow@example.com",
            password="testpass"
        )
        self.conversation = Conversation.objects.create(
            user=self.user,
            title="New Chat"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
    
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_send_flow(self, mock_generate):
        """Send a message: user message saved, assistant reply saved, title generated."""
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "How do I build a Django chatbot?"},
            format="json",
        )
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["content"], MOCK_RESPONSE["content"])
        
        # Both messages exist
        messages = Message.objects.filter(conversation=self.conversation).order_by("created_at")
        self.assertEqual(messages.count(), 2)
        self.assertEqual(messages[0].role, "user")
        self.assertEqual(messages[1].role, "assistant")
        
        # Title generated (not "New Chat" anymore)
        self.conversation.refresh_from_db()
        self.assertNotEqual(self.conversation.title, "New Chat")
        
        # Usage record created
        self.assertEqual(UsageRecord.objects.filter(conversation=self.conversation).count(), 1)
    
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_regenerate_flow(self, mock_generate):
        """Regenerate replaces the last assistant response."""
        # First, create an exchange
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Hello"},
            format="json",
        )
        original = Message.objects.filter(role="assistant").latest("created_at")
        
        # Now regenerate with a different response
        mock_generate.return_value = dict(MOCK_RESPONSE, content="Regenerated answer.")
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/regenerate/",
            {},
            format="json",
        )
        
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["regenerated"])
        self.assertEqual(response.data["message"]["content"], "Regenerated answer.")
        
        # Still only one assistant message (updated in place)
        assistants = Message.objects.filter(conversation=self.conversation, role="assistant")
        self.assertEqual(assistants.count(), 1)
        self.assertEqual(assistants.first().content, "Regenerated answer.")
    
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_edit_flow(self, mock_generate):
        """Edit a user message, then verify regeneration from that point."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Original question"},
            format="json",
        )
        user_msg = Message.objects.filter(role="user").latest("created_at")
        
        mock_generate.return_value = dict(MOCK_RESPONSE, content="Edited answer.")
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/edit/",
            {
                "message_id": user_msg.id,
                "new_content": "Edited question",
            },
            format="json",
        )
        
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["edited"])
        self.assertEqual(response.data["message"]["content"], "Edited answer.")
        
        # User message updated
        user_msg.refresh_from_db()
        self.assertEqual(user_msg.content, "Edited question")
    
    @patch("services.providers.groq.GroqProvider.stream", return_value=[
        FakeChunk("Hello"),
        FakeChunk(" world"),
        FakeChunk("!"),
    ])
    def test_stream_flow(self, mock_stream):
        """Streaming endpoint emits SSE deltas and saves the assistant message."""
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/stream/",
            {"content": "Stream this"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        body = b"".join(response.streaming_content).decode()
        self.assertIn('data: {"delta": "Hello"}', body)
        self.assertIn('data: {"delta": " world"}', body)
        self.assertIn('"done": true', body)

        # Assistant message persisted with the full streamed content
        assistant = Message.objects.filter(
            conversation=self.conversation, role="assistant"
        ).latest("created_at")
        self.assertEqual(assistant.content, "Hello world!")

        # User message also persisted
        user_msg = Message.objects.filter(
            conversation=self.conversation, role="user"
        ).latest("created_at")
        self.assertEqual(user_msg.content, "Stream this")

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "weather in Kerala today",
            "results": [
                {
                    "title": "Kochi Weather",
                    "url": "https://example.com/weather",
                    "excerpt": "Rain expected in Kerala this week.",
                    "snippet": "Rain expected in Kerala this week.",
                    "source": "DuckDuckGo",
                    "type": "organic",
                }
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.stream", return_value=[FakeChunk("ok")])
    def test_stream_flow_injects_search_context(self, mock_stream, mock_search):
        """The streaming path injects search context for current-info questions."""
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/stream/",
            {"content": "What is the weather in Kerala today?"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        # Consume the stream so the event generator (and search) actually runs
        b"".join(response.streaming_content)
        mock_search.assert_called_once()
        sent_messages = mock_stream.call_args.args[0]
        system_messages = [m for m in sent_messages if m["role"] == "system"]
        self.assertTrue(
            any("search results" in m["content"] or "web search" in m["content"] for m in system_messages),
            "Expected search context in streamed provider messages",
        )

    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_observability_endpoints(self, mock_generate):
        """Observability stats/costs endpoints return data after usage."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Track this request"},
            format="json",
        )
        
        response = self.client.get("/api/observability/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        
        stats = self.client.get("/api/observability/stats/")
        self.assertEqual(stats.status_code, 200)
        
        costs = self.client.get("/api/observability/costs/")
        self.assertEqual(costs.status_code, 200)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "weather in Kerala today",
            "results": [
                {
                    "title": "Kochi Weather",
                    "url": "https://example.com/weather",
                    "excerpt": "Rain expected in Kerala this week.",
                    "snippet": "Rain expected in Kerala this week.",
                    "source": "DuckDuckGo",
                    "type": "organic",
                }
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_search_context_injected_for_current_info_question(self, mock_generate, mock_search):
        """A current-information question triggers web search and the
        search results are injected into the provider messages."""
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "What is the weather in Kerala today?"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        # Search must have been performed
        mock_search.assert_called_once()
# The provider must have received a system message with search context
        sent_messages = mock_generate.call_args.args[0]
        system_messages = [m for m in sent_messages if m["role"] == "system"]
        self.assertTrue(
            any("search results" in m["content"] or "web search" in m["content"] for m in system_messages),
            "Expected search context in provider messages",
        )

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "weather in Kerala today",
            "results": [
                {
                    "title": "Kochi Weather",
                    "url": "https://example.com/weather",
                    "excerpt": "Rain expected in Kerala this week.",
                    "snippet": "Rain expected in Kerala this week.",
                    "source": "DuckDuckGo",
                    "type": "organic",
                }
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_no_tool_mention_for_weather_question(self, mock_generate, mock_search):
        """Regression: a weather question must NOT receive a 'Available tools:'
        system message - mentioning tools without passing them makes the model
        emit tool calls, which Groq rejects ('Tool choice is none, but model
        called a tool')."""
        response = self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "WHAS THE WEATHER IN TRIVANDRUM TODAY"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertNotIn("Available tools", system_contents)
        # The defensive instruction must be present
        self.assertIn("Do not call tools", system_contents)
        # Search context must still be injected
        self.assertIn("web search", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "weather in Kerala today",
            "results": [
                {
                    "title": "Kochi Weather",
                    "url": "https://example.com/weather",
                    "excerpt": "Rain expected in Kerala this week.",
                    "snippet": "Rain expected in Kerala this week.",
                    "source": "DuckDuckGo",
                    "type": "organic",
                }
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_system_message_grounding_wording(self, mock_generate, mock_search):
        """The search system message must use 'freshness window' (not
        'cutoff'), contain the grounding rule, and avoid wording that makes
        the model claim it has no live feed."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "What is the weather in Kerala today?"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn("Freshness window", system_contents)
        self.assertIn("NOT a knowledge cutoff", system_contents)
        self.assertIn("GROUNDING RULE", system_contents)
        self.assertIn("never invent", system_contents)
        self.assertIn("TEMPORAL RULE", system_contents)
        self.assertIn("PRICE RULE", system_contents)
        self.assertIn("EVIDENCE TAGS", system_contents)
        self.assertIn("could not verify it applies", system_contents)
        self.assertIn("compare fares for those dates", system_contents)
        self.assertIn("UNKNOWN != FALSE", system_contents)
        self.assertIn("plausible-sounding", system_contents)
        self.assertIn("CONFLICT RULE", system_contents)
        self.assertIn("NEWS RANKING RULE", system_contents)

    def test_base_system_instructions_anti_fabrication(self):
        """The base system prompt (used even without search) must prevent
        confident fabrication about unverifiable entities."""
        from services.context.builder import ContextBuilder

        ai_service = object()
        builder = ContextBuilder(ai_service, None, None)
        prompt = builder._get_system_instructions()

        self.assertIn("could not verify", prompt)
        self.assertIn("Lack of verification is not proof", prompt)
        self.assertIn("Never invent", prompt)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "find the cheapest flight from kochi to delhi september 2026",
            "results": [
                {
                    "title": "IndiGo September fares",
                    "url": "https://indigo.example.com/1",
                    "excerpt": "Kochi to Delhi from Rs 10,211 in September",
                    "snippet": "Kochi to Delhi from Rs 10,211 in September",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
                {
                    "title": "Air India Kochi Delhi",
                    "url": "https://airindia.example.com/2",
                    "excerpt": "Fare Rs 9,808 on 17 Aug",
                    "snippet": "Fare Rs 9,808 on 17 Aug",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
                {
                    "title": "ixigo Kochi Delhi",
                    "url": "https://ixigo.example.com/3",
                    "excerpt": "Cheap flights from Rs 8,999",
                    "snippet": "Cheap flights from Rs 8,999",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_period_evidence_tagged_and_excluded(self, mock_generate, mock_search):
        """A 'next month' flight query: results dated outside the requested
        period are dropped from context, kept ones are tagged, and a note
        explains the exclusion."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Find the cheapest flight from Kochi to Delhi next month"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        # Requested period resolved to September 2026 and tagged correctly
        self.assertIn("[IN-PERIOD]", system_contents)
        self.assertIn("[UNDATED]", system_contents)
        self.assertIn("IndiGo September fares", system_contents)
        self.assertIn("ixigo Kochi Delhi", system_contents)
        # Out-of-period result excluded from the evidence
        self.assertNotIn("Air India Kochi Delhi", system_contents)
        self.assertNotIn("9,808", system_contents)
        self.assertIn(
            "1 search result(s) dated outside September 2026 were excluded",
            system_contents,
        )

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "find the cheapest flight from kochi to delhi september 2026",
            "results": [
                {
                    "title": "Air India Kochi Delhi",
                    "url": "https://airindia.example.com/1",
                    "excerpt": "Fare Rs 9,808 on 17 Aug",
                    "snippet": "Fare Rs 9,808 on 17 Aug",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
                {
                    "title": "EaseMyTrip Kochi Delhi",
                    "url": "https://easemytrip.example.com/2",
                    "excerpt": "Rs 12,672 on 18 Aug",
                    "snippet": "Rs 12,672 on 18 Aug",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_period_evidence_no_period_match(self, mock_generate, mock_search):
        """When no result is dated within the requested period, the context
        must force the honest 'no period-specific information' answer."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Find the cheapest flight from Kochi to Delhi next month"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertNotIn("Air India Kochi Delhi", system_contents)
        self.assertNotIn("EaseMyTrip Kochi Delhi", system_contents)
        self.assertNotIn("9,808", system_contents)
        self.assertIn(
            "NOTE: no search result is dated within September 2026",
            system_contents,
        )

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "cheapest flight kochi to delhi between august 19 and 21 2026",
            "results": [
                {
                    "title": "ixigo COK-DEL fares",
                    "url": "https://www.ixigo.com/search/flights",
                    "excerpt": "Cheap flights from Rs 8,999",
                    "snippet": "Cheap flights from Rs 8,999",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
                {
                    "title": "EaseMyTrip COK-DEL",
                    "url": "https://www.easemytrip.com/flights",
                    "excerpt": "Kochi to Delhi from Rs 9,500",
                    "snippet": "Kochi to Delhi from Rs 9,500",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch(
        "services.search.service.WebSearchService.fetch_page_fares",
        return_value=[
            {"date": "2026-08-19", "price": "10898"},
            {"date": "2026-08-20", "price": "11433"},
            {"date": "2026-08-25", "price": "9999"},
        ],
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_fare_enrichment_injects_dated_fares_in_period(
        self, mock_generate, mock_fetch, mock_search
    ):
        """A date-range fare query triggers the enrichment layer: dated fares
        extracted from source pages are injected as [IN-PERIOD] evidence, and
        fares outside the requested period are filtered out."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Cheapest flight from Kochi to Delhi between Aug 19 and 21?"},
            format="json",
        )

        self.assertEqual(mock_fetch.call_count, 2)
        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn("Dated fares from source pages:", system_contents)
        self.assertIn("[IN-PERIOD]", system_contents)
        self.assertIn("Date: 2026-08-19", system_contents)
        self.assertIn("Fare: Rs 10898", system_contents)
        self.assertIn("Date: 2026-08-20", system_contents)
        # Out-of-period fare filtered by the deterministic layer
        self.assertNotIn("2026-08-25", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "cheapest flight kochi to delhi between august 19 and 21 2026",
            "results": [
                {
                    "title": "ixigo COK-DEL fares",
                    "url": "https://www.ixigo.com/search/flights",
                    "excerpt": "Cheap flights from Rs 8,999",
                    "snippet": "Cheap flights from Rs 8,999",
                    "source": "DuckDuckGo",
                    "type": "organic",
                }
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch(
        "services.search.service.WebSearchService.fetch_page_fares",
        return_value=[],
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_fare_enrichment_graceful_fallback(self, mock_generate, mock_fetch, mock_search):
        """When the source pages yield no dated fares, no enrichment block is
        added and the existing honest grounding answer is unchanged."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Cheapest flight from Kochi to Delhi between Aug 19 and 21?"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertNotIn("Dated fares from source pages:", system_contents)
        # The normal search evidence is still present
        self.assertIn("ixigo COK-DEL fares", system_contents)

    @patch("services.search.service.WebSearchService.fetch_page_fares")
    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "weather in Kerala today",
            "results": [
                {
                    "title": "Kochi Weather",
                    "url": "https://example.com/weather",
                    "excerpt": "Rain expected in Kerala this week.",
                    "snippet": "Rain expected in Kerala this week.",
                    "source": "DuckDuckGo",
                    "type": "organic",
                }
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_fare_enrichment_not_triggered_for_non_fare_queries(
        self, mock_generate, mock_search, mock_fetch
    ):
        """The enrichment layer must not fetch pages for non-fare queries."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "What is the weather in Kerala today?"},
            format="json",
        )

        mock_fetch.assert_not_called()
        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertNotIn("Dated fares from source pages:", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "how much is the cheapest flight from kochi to delhi on august 19, 2026",
            "results": [
                {
                    "title": "ixigo Kochi Delhi",
                    "url": (
                        "https://www.bing.com/aclick?ld=e8HBmpSsJFsHpOyy4PuIw_7TVUCUwugp"
                        "&u=aHR0cHM6Ly93d3cuaXhpZ28uY29tL2ZsaWdodHM%2FdXRtX3NvdXJjZT1iaW5n"
                        "&rlid=4e5c26f566d412dbd52a4c7118a45cfc"
                    ),
                    "excerpt": "Cheap flights from Rs 8,999",
                    "snippet": "Cheap flights from Rs 8,999",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
                {
                    "title": "GoIndigo Kochi Delhi",
                    "url": (
                        "https://www.bing.com/aclick?ld=e8dgqS67qGyEfUcS2r_IyLUTVUCUzcgAday"
                        "&u=aHR0cHM6Ly93d3cuZ29pbmRpZ28uaW4vZmxpZ2h0cy5odG1s"
                        "&rlid=90faa65faed311482330ccdbd0a3c5de"
                    ),
                    "excerpt": "Book flights online",
                    "snippet": "Book flights online",
                    "source": "DuckDuckGo",
                    "type": "organic",
                },
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch(
        "services.search.service.WebSearchService.fetch_page_fares",
        return_value=[{"date": "2026-08-19", "price": "10898"}],
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_fare_enrichment_resolves_tracking_redirects(
        self, mock_generate, mock_fetch, mock_search
    ):
        """Tracking-only results (bing.com/aclick) must be unwrapped to the
        real destination before the deep fetch, so 'on August 19, 2026'
        queries still get dated fares."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "How much is the cheapest flight from Kochi to Delhi on August 19, 2026?"},
            format="json",
        )

        called_urls = [c.args[0] for c in mock_fetch.call_args_list]
        self.assertIn(
            "https://www.ixigo.com/flights?utm_source=bing", called_urls
        )
        self.assertIn(
            "https://www.goindigo.in/flights.html", called_urls
        )
        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn("Dated fares from source pages:", system_contents)
        self.assertIn("Date: 2026-08-19", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        side_effect=[
            {
                "query": "q1",
                "results": [
                    {"title": "Story A", "url": "https://a.com/1",
                     "excerpt": "First headline today", "snippet": "First headline today",
                     "source": "DuckDuckGo", "type": "organic"},
                    {"title": "Story B", "url": "https://b.com/2",
                     "excerpt": "Second headline", "snippet": "Second headline",
                     "source": "DuckDuckGo", "type": "organic"},
                ],
                "source": "DuckDuckGo",
            },
            {
                "query": "q2",
                "results": [
                    {"title": "Story C", "url": "https://c.com/3",
                     "excerpt": "Third headline", "snippet": "Third headline",
                     "source": "DuckDuckGo", "type": "organic"},
                    {"title": "Story B duplicate", "url": "https://b.com/other",
                     "excerpt": "Same story elsewhere", "snippet": "Same story elsewhere",
                     "source": "DuckDuckGo", "type": "organic"},
                ],
                "source": "DuckDuckGo",
            },
            {
                "query": "q3",
                "results": [
                    {"title": "Story D", "url": "https://d.com/4",
                     "excerpt": "Fourth headline", "snippet": "Fourth headline",
                     "source": "DuckDuckGo", "type": "organic"},
                ],
                "source": "DuckDuckGo",
            },
        ],
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_news_ranking_uses_multi_search_and_dedupes(self, mock_generate, mock_search):
        """'Biggest news stories' questions run several searches whose results
        are merged and deduped by domain for cross-source ranking."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "What are the three biggest news stories in India today?"},
            format="json",
        )

        self.assertEqual(mock_search.call_count, 3)
        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn("Story A", system_contents)
        self.assertIn("Story B", system_contents)
        self.assertIn("Story C", system_contents)
        self.assertIn("Story D", system_contents)
        # Same domain deduped: only one result from b.com
        self.assertNotIn("Story B duplicate", system_contents)
        self.assertIn("merged from multiple targeted searches", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "what is the capital of westlandia",
            "results": [
                {"title": "Westland municipality",
                 "url": "https://example.com/westland",
                 "excerpt": "Westland is a region in South Holland, Netherlands",
                 "snippet": "Westland is a region in South Holland, Netherlands",
                 "source": "DuckDuckGo", "type": "organic"},
                {"title": "Westland (Dutch municipality)",
                 "url": "https://example.com/westland2",
                 "excerpt": "The municipality of Westland includes Naaldwijk",
                 "snippet": "The municipality of Westland includes Naaldwijk",
                 "source": "DuckDuckGo", "type": "organic"},
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_entity_verification_no_name_match_blocks_claims(self, mock_generate, mock_search):
        """Regression: 'capital of Westlandia' search hits the Dutch region
        'Westland' - because no result mentions 'Westlandia' itself, the
        context must forbid using those results for claims about it."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "What is the capital of Westlandia?"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn(
            "NONE of the search results mention that exact name",
            system_contents,
        )
        self.assertIn("could not verify that 'Westlandia' exists", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "query": "what is the capital of westlandia",
            "results": [
                {"title": "Westland municipality",
                 "url": "https://example.com/westland",
                 "excerpt": "Westland is a region in South Holland, Netherlands",
                 "snippet": "Westland is a region in South Holland, Netherlands",
                 "source": "DuckDuckGo", "type": "organic"},
                {"title": "NationStates RP Factbook of Westlandia",
                 "url": "https://www.nationstates.net/page=dispatch/id=1234",
                 "excerpt": "The capital city Naaldwijk is located on Westlandia Major",
                 "snippet": "The capital city Naaldwijk is located on Westlandia Major",
                 "source": "DuckDuckGo", "type": "organic"},
            ],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_entity_verification_fiction_source_blocks_claims(self, mock_generate, mock_search):
        """Regression: a NationStates (user fiction) page that mentions the
        entity must NOT verify it as real - the context must forbid using
        fictional details about 'Westlandia'."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "What is the capital of Westlandia?"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn("user-generated", system_contents)
        self.assertIn("nationstates.net", system_contents)
        self.assertIn("fictional content cannot verify", system_contents)
        self.assertIn("could not verify that 'Westlandia' exists", system_contents)

    @patch(
        "services.search.service.WebSearchService.search",
        return_value={
            "error": "operation timed out",
            "query": "latest major news in India today",
            "results": [],
            "source": "DuckDuckGo",
        },
    )
    @patch("services.providers.groq.GroqProvider.generate", return_value=MOCK_RESPONSE)
    def test_system_message_reports_search_failure(self, mock_generate, mock_search):
        """When the live search fails, the system message must tell the model
        to report the outage instead of claiming it has no live feed."""
        self.client.post(
            f"/api/chat/chat/{self.conversation.id}/send/",
            {"content": "Latest major news in India today"},
            format="json",
        )

        sent_messages = mock_generate.call_args.args[0]
        system_contents = " ".join(
            m["content"] for m in sent_messages if m["role"] == "system"
        )
        self.assertIn("temporarily unavailable", system_contents)

class WeatherServiceTest(TestCase):
    """Unit tests for the live weather service (network mocked)."""

    def test_location_extraction(self):
        from services.weather.service import WeatherService

        cases = [
            ("What is the weather in Kerala today?", "Kerala"),
            ("weather in New York", "New York"),
            ("What's the forecast for Tokyo tomorrow?", "Tokyo"),
            ("How is the weather in Mumbai right now?", "Mumbai"),
            ("temperature in Kochi", "Kochi"),
            ("WHAS THE WEATHER IN TRIVANDRUM TODAY", "Thiruvananthapuram"),
            ("WHATS THE WEATHER IN COCHIN", "Kochi"),
            ("what is the weather in bangalore", "Bengaluru"),
        ]
        for question, expected in cases:
            self.assertEqual(WeatherService.extract_location(question), expected, msg=question)

    @patch("requests.get")
    def test_get_weather_formats_conditions(self, mock_get):
        from services.weather.service import WeatherService

# Geocoding response: Kerala, India
        geo_response = type("R", (), {})()
        geo_response.status_code = 200
        geo_response.json = lambda: {
            "results": [
                {"name": "Keralasseri", "country": "India", "admin1": "Kerala",
                 "latitude": 10.8, "longitude": 76.3, "timezone": "Asia/Kolkata"}
            ]
        }

        # Forecast response
        forecast_response = type("R", (), {})()
        forecast_response.status_code = 200
        forecast_response.json = lambda: {
            "current": {
                "temperature_2m": 29.4,
                "relative_humidity_2m": 71,
                "precipitation": 0.0,
                "wind_speed_10m": 17.7,
                "wind_direction_10m": 296,
                "weather_code": 3,
                "time": "2026-08-18T09:15",
            }
        }

        mock_get.side_effect = [geo_response, forecast_response]

        weather = WeatherService.get_weather("Kerala")
        self.assertNotIn("error", weather)
        self.assertEqual(weather["temperature_c"], 29.4)
        self.assertEqual(weather["humidity_percent"], 71)
        self.assertEqual(weather["condition"], "Overcast")
        self.assertEqual(weather["wind_direction"], "WNW")
        self.assertEqual(weather["weather_emoji"], "☁️")
        # 09:15 UTC -> 14:45 IST (Asia/Kolkata, UTC+5:30)
        self.assertEqual(weather["observed_local"], "2:45 PM IST")
        self.assertEqual(weather["local_date"], "Tuesday, August 18, 2026")
        self.assertIn("Kerala", weather["location"])

        formatted = WeatherService.format_for_ai(weather)
        self.assertIn("29.4", formatted)
        self.assertIn("Overcast", formatted)
        self.assertIn("from WNW", formatted)
        self.assertIn("☁️", formatted)
        self.assertIn("🕘 Observed: 2:45 PM IST", formatted)
        self.assertIn("📡 Source: Open-Meteo", formatted)

    def test_degrees_to_compass(self):
        from services.weather.service import WeatherService

        cases = [
            (0, "N"), (22.5, "NNE"), (45, "NE"), (90, "E"), (135, "SE"),
            (180, "S"), (225, "SW"), (270, "W"), (296, "WNW"), (360, "N"),
            (None, ""),
        ]
        for degrees, expected in cases:
            self.assertEqual(
                WeatherService.degrees_to_compass(degrees), expected, msg=degrees
            )

    def test_is_multi_location_query(self):
        from services.weather.service import WeatherService

        self.assertTrue(
            WeatherService.is_multi_location_query("whats the weathr of all disctricts of kerala")
        )
        self.assertTrue(WeatherService.is_multi_location_query("weather of every district"))
        self.assertFalse(WeatherService.is_multi_location_query("weather in Kochi"))

    def test_get_weather_many_handles_partial_failures(self):
        from services.weather.service import WeatherService

        ok_geo = type("R", (), {})()
        ok_geo.status_code = 200
        ok_geo.json = lambda: {
            "results": [
                {"name": "Kochi", "country": "India", "admin1": "Kerala",
                 "latitude": 9.93, "longitude": 76.27, "timezone": "Asia/Kolkata"}
            ]
        }
        ok_forecast = type("R", (), {})()
        ok_forecast.status_code = 200
        ok_forecast.json = lambda: {
            "current": {
                "temperature_2m": 28.5,
                "relative_humidity_2m": 75,
                "precipitation": 0.2,
                "wind_speed_10m": 12.0,
                "wind_direction_10m": 225,
                "weather_code": 2,
                "time": "2026-08-18T09:15",
            }
        }
        missing_geo = type("R", (), {})()
        missing_geo.status_code = 200
        missing_geo.json = lambda: {"results": []}

        with patch(
            "requests.get",
            side_effect=[ok_geo, ok_forecast, missing_geo],
        ):
            results = WeatherService.get_weather_many(["Kochi", "Nowhereland"], delay=0)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["temperature_c"], 28.5)
        self.assertEqual(results[0]["wind_direction"], "SW")
        self.assertIn("error", results[1])

        formatted = WeatherService.format_weather_many_for_ai(results)
        self.assertIn("Kochi", formatted)
        self.assertIn("28.5°C", formatted)
        self.assertIn("Nowhereland", formatted)

    def test_is_weather_query(self):
        from services.weather.service import WeatherService

        self.assertTrue(WeatherService.is_weather_query("What is the weather in Kerala?"))
        self.assertTrue(WeatherService.is_weather_query("Temperature in Kochi"))
        self.assertTrue(WeatherService.is_weather_query("whats the weathr of all disctricts of kerala"))
        self.assertFalse(WeatherService.is_weather_query("What is the capital of France?"))

    def test_get_weather_handles_missing_location(self):
        from services.weather.service import WeatherService

        with patch("requests.get", return_value=type("R", (), {"status_code": 200, "json": lambda: {"results": []}})()):
            weather = WeatherService.get_weather("Nowhereland")
            self.assertIn("error", weather)


class WebSearchServiceTest(TestCase):
    """Unit tests for search freshness filtering and date anchoring."""

    def test_is_stale_absolute_dates(self):
        from services.search.service import WebSearchService

        stale = "Kerala rains 2026: orange alert for seven districts on August 6"
        fresh = "Kerala weather today: Rain Alerts, Orange & Yellow Alert Districts"
        self.assertTrue(WebSearchService.is_stale(stale, "", freshness_days=7))
        self.assertFalse(WebSearchService.is_stale(fresh, "", freshness_days=7))

    def test_is_stale_relative_dates(self):
        from services.search.service import WebSearchService

        self.assertFalse(WebSearchService.is_stale("published 2 hours ago", "", 7))
        self.assertFalse(WebSearchService.is_stale("3 days ago", "", 7))
        self.assertTrue(WebSearchService.is_stale("2 weeks ago", "", 7))
        self.assertTrue(WebSearchService.is_stale("1 year ago", "", 7))

    def test_is_stale_future_dates_not_stale(self):
        from services.search.service import WebSearchService

        self.assertFalse(WebSearchService.is_stale("August 30, 2026", "", 7))

    def test_anchor_query_with_date(self):
        from datetime import date
        from services.search.service import WebSearchService

        anchored = WebSearchService.anchor_query_with_date("kerala weather today")
        self.assertIn(str(date.today().day), anchored)
        self.assertIn(str(date.today().year), anchored)

    def test_expand_relative_time(self):
        from datetime import date
        from services.search.service import WebSearchService

        # 'next month' resolves to the following calendar month + year
        expanded = WebSearchService.expand_relative_time(
            "cheapest flight from Kochi to Delhi next month"
        )
        self.assertNotIn("next month", expanded)
        expected_year = date.today().year + (1 if date.today().month == 12 else 0)
        self.assertIn(str(expected_year), expanded)

        # Unresolved queries pass through unchanged
        plain = WebSearchService.expand_relative_time("kerala weather")
        self.assertEqual(plain, "kerala weather")

    @patch("ddgs.DDGS")
    def test_search_drops_stale_results(self, mock_ddgs):
        from services.search.service import WebSearchService

        instance = mock_ddgs.return_value
        instance.text.return_value = [
            {"title": "Kerala news today", "href": "https://a.com/1", "body": "Fresh report about today"},
            {"title": "Kerala rain August 6", "href": "https://a.com/2", "body": "Old alert details from August 6"},
            {"title": "IMD June warnings", "href": "https://a.com/3", "body": "Warnings issued June 29, 2026"},
            {"title": "Kerala weather august 18 2026", "href": "https://a.com/4", "body": "Current forecast"},
        ]

        result = WebSearchService.search("kerala weather", max_results=3, freshness_days=7)

        self.assertEqual(result["stale_results_dropped"], 2)
        titles = [r["title"] for r in result["results"]]
        self.assertNotIn("Kerala rain August 6", titles)
        self.assertNotIn("IMD June warnings", titles)
        self.assertIn("Kerala news today", titles)

    def test_search_intent_tolerates_typos(self):
        """Regression: 'weathr' (typo) must still require web search."""
        from services.intents.detector import check_search_intent

        result = check_search_intent("whats the weathr of all disctricts of kerala")
        self.assertTrue(result["requires"])

        normal = check_search_intent("What is the weather in Kerala today?")
        self.assertTrue(normal["requires"])

        chat = check_search_intent("Can you help me write a poem?")
        self.assertFalse(chat["requires"])

    def test_search_intent_verification_questions(self):
        """Entity-verification questions must trigger search so the model
        cannot fabricate answers about entities it cannot verify."""
        from services.intents.detector import check_search_intent

        self.assertTrue(check_search_intent("What is the capital of Westlandia?")["requires"])
        self.assertTrue(check_search_intent("Does quantum_pickle actually exist?")["requires"])
        self.assertTrue(check_search_intent("Who created the quantum_pickle package?")["requires"])
        self.assertTrue(check_search_intent("What is the population of the country of Kobrana?")["requires"])
        self.assertTrue(check_search_intent("Is there a python library called zodialib?")["requires"])
        # Ordinary, non-factual questions must not trigger search
        self.assertFalse(check_search_intent("Explain what an API is")["requires"])

    def test_extract_entity_name(self):
        from services.intents.detector import SearchIntent

        self.assertEqual(
            SearchIntent.extract_entity_name("What is the capital of Westlandia?"),
            "Westlandia",
        )
        self.assertEqual(
            SearchIntent.extract_entity_name("How does the python quantum_pickle library work?"),
            "quantum_pickle",
        )
        self.assertEqual(
            SearchIntent.extract_entity_name("Does zodialib exist?"),
            "zodialib",
        )
        self.assertEqual(
            SearchIntent.extract_entity_name("Who created the quantum_pickle package?"),
            "quantum_pickle",
        )
        self.assertIsNone(SearchIntent.extract_entity_name("Explain what an API is"))

    def test_entity_mentioned_normalized(self):
        from services.intents.detector import SearchIntent

        westland_results = [
            {"title": "Westland municipality", "excerpt": "Westland is a region in South Holland"}
        ]
        # Similar-sounding but different name must NOT count as verification
        self.assertFalse(SearchIntent.entity_mentioned("Westlandia", westland_results))

        pickle_results = [
            {"title": "quantum pickle", "excerpt": "A Python package for quantum data"}
        ]
        # Normalization matches 'quantum_pickle' to 'quantum pickle'
        self.assertTrue(SearchIntent.entity_mentioned("quantum_pickle", pickle_results))

    def test_is_fiction_source(self):
        from services.intents.detector import SearchIntent

        self.assertTrue(
            SearchIntent.is_fiction_source("https://www.nationstates.net/page=dispatch")
        )
        self.assertTrue(
            SearchIntent.is_fiction_source("https://example.fandom.com/wiki/Foo")
        )
        self.assertFalse(
            SearchIntent.is_fiction_source("https://en.wikipedia.org/wiki/Westland")
        )
        self.assertFalse(
            SearchIntent.is_fiction_source("https://www.ixigo.com/flights")
        )

    def test_extract_fare_pairs(self):
        from services.search.service import WebSearchService

        # Stacked calendar layout: '19 / Wed / ₹10,898'
        stacked = """
        <html><body>
        19 Wed <span>₹10,898</span> 20 Thu <span>₹11,433</span> 21 Fri <span>₹12,210</span>
        </body></html>
        """
        pairs = WebSearchService.extract_fare_pairs(stacked)
        by_date = {p["date"]: p["price"] for p in pairs}
        self.assertEqual(by_date.get("2026-08-19"), "10898")
        self.assertEqual(by_date.get("2026-08-20"), "11433")
        self.assertEqual(by_date.get("2026-08-21"), "12210")

        # 'Rs 9,999' format and day-first '19 Aug' format
        mixed = "19 Aug Rs 9,999 and 20 Aug INR 10,100"
        pairs2 = WebSearchService.extract_fare_pairs(mixed)
        by_date2 = {p["date"]: p["price"] for p in pairs2}
        self.assertEqual(by_date2.get("2026-08-19"), "9999")

        # Garbage HTML produces nothing
        self.assertEqual(WebSearchService.extract_fare_pairs("<html>no fares here</html>"), [])

        # Date and price too far apart are not paired
        sparse = "Aug 19 is a date we mention here far away from any price text"
        self.assertEqual(WebSearchService.extract_fare_pairs(sparse), [])

    def test_extract_requested_period_day_range(self):
        from services.search.service import WebSearchService

        period = WebSearchService.extract_requested_period(
            "cheapest flight from kochi to delhi between august 19 and 21"
        )
        self.assertIsNotNone(period)
        self.assertEqual(period["kind"], "range")
        self.assertEqual(period["start"].day, 19)
        self.assertEqual(period["end"].day, 21)

        within = WebSearchService._date_in_period(
            __import__("datetime").date(2026, 8, 20), period
        )
        self.assertTrue(within)

    def test_extract_requested_period_comma_dates(self):
        from services.search.service import WebSearchService

        # 'August 19, 2026' (comma) must parse as a date period
        period = WebSearchService.extract_requested_period(
            "how much is the cheapest flight from kochi to delhi on august 19, 2026"
        )
        self.assertIsNotNone(period)
        self.assertEqual(period["kind"], "date")
        self.assertEqual(period["date"].isoformat(), "2026-08-19")

        # 'August 19th, 2026' ordinal form
        period2 = WebSearchService.extract_requested_period(
            "flight on August 19th, 2026"
        )
        self.assertIsNotNone(period2)
        self.assertEqual(period2["kind"], "date")

    def test_resolve_redirect_url(self):
        from services.search.service import WebSearchService

        # bing.com/aclick tracking link whose u= param is URL-encoded base64
        # (matches the real format captured from live search results)
        aclick = (
            "https://www.bing.com/aclick?ld=e8HBmpSsJFsHpOyy4PuIw_7TVUCUwugp"
            "&u=aHR0cHM6Ly93d3cuaXhpZ28uY29tL2ZsaWdodHM%2FdXRtX3NvdXJjZT1iaW5n"
            "&rlid=4e5c26f566d412dbd52a4c7118a45cfc"
        )
        self.assertEqual(
            WebSearchService.resolve_redirect_url(aclick),
            "https://www.ixigo.com/flights?utm_source=bing",
        )

        # google.com/url style redirect
        gurl = (
            "https://www.google.com/url?q=https%3A%2F%2Fwww.makemytrip.com"
            "%2Fflights%2F&sa=U&ved=2ahUKEw"
        )
        self.assertEqual(
            WebSearchService.resolve_redirect_url(gurl),
            "https://www.makemytrip.com/flights/",
        )

        # Normal URLs pass through untouched
        self.assertEqual(
            WebSearchService.resolve_redirect_url("https://www.ixigo.com/flights"),
            "https://www.ixigo.com/flights",
        )
        self.assertEqual(
            WebSearchService.resolve_redirect_url(
                "https://www.bing.com/aclick?ld=x&no=u_param"
            ),
            "https://www.bing.com/aclick?ld=x&no=u_param",
        )

    def test_extract_requested_period(self):
        from services.search.service import WebSearchService

        # 'september 2026' in the resolved query -> month period
        period = WebSearchService.extract_requested_period(
            "cheapest flight from kochi to delhi september 2026"
        )
        self.assertIsNotNone(period)
        self.assertEqual(period["kind"], "month")
        self.assertEqual(period["month"], 9)
        self.assertEqual(period["year"], 2026)

        # No period for generic queries
        self.assertIsNone(WebSearchService.extract_requested_period("kerala weather"))

        # Past dates are ignored so historical queries are never filtered
        self.assertIsNone(
            WebSearchService.extract_requested_period("september 11 2001 history")
        )

    def test_result_supports_period(self):
        from services.search.service import WebSearchService

        period = {"kind": "month", "month": 9, "year": 2026}

        # Explicit period word is the strongest signal
        self.assertEqual(
            WebSearchService.result_supports_period(
                "September flight fares",
                "Fares from Rs 8,999 in September",
                period,
            ),
            "in-period",
        )

        # Absolute date inside the period
        self.assertEqual(
            WebSearchService.result_supports_period(
                "IndiGo fares", "Lowest fare on 15 September 2026", period
            ),
            "in-period",
        )

        # Absolute date outside the period -> excluded as evidence
        self.assertEqual(
            WebSearchService.result_supports_period(
                "Air India", "Fare Rs 9,808 on 17 Aug", period
            ),
            "out-of-period",
        )

        # No date, no period word -> generic, undated
        self.assertEqual(
            WebSearchService.result_supports_period(
                "ixigo", "Cheap flights from Rs 8,999", period
            ),
            "undated",
        )

    def test_search_intent_detects_flights(self):
        """Regression: flight/fare queries must trigger web search so the
        model gets current prices instead of generic advice."""
        from services.intents.detector import check_search_intent

        result = check_search_intent("Find the cheapest flight from Kochi to Delhi next month")
        self.assertTrue(result["requires"])

        tickets = check_search_intent("flight ticket from Mumbai to Dubai")
        self.assertTrue(tickets["requires"])

    @patch("ddgs.DDGS")
    def test_search_falls_back_to_plain_query_when_anchored_empty(self, mock_ddgs):
        """Regression: date-anchored queries can kill results (e.g. flight
        prices); search must fall back to the plain query."""
        from services.search.service import WebSearchService

        instance = mock_ddgs.return_value
        plain_result = {"title": "Kochi to Delhi Flights", "href": "https://a.com/1", "body": "Fares from 10087"}
        instance.text.side_effect = [
            [],  # anchored query: no results
            [plain_result],  # plain query: results
        ]

        result = WebSearchService.search(
            "cheapest flight Kochi to Delhi", max_results=3, anchor_date=True
        )

        self.assertEqual(instance.text.call_count, 2)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0]["title"], "Kochi to Delhi Flights")
        self.assertIn("plain query", result.get("note", ""))

    @patch("ddgs.DDGS")
    def test_search_retries_on_transient_error(self, mock_ddgs):
        from services.search.service import WebSearchService

        instance = mock_ddgs.return_value
        good = {"title": "News", "href": "https://a.com/2", "body": "Headlines today"}
        instance.text.side_effect = [Exception("operation timed out"), [good]]

        result = WebSearchService.search("latest news", max_results=3)

        self.assertEqual(instance.text.call_count, 2)
        self.assertNotIn("error", result)
        self.assertEqual(len(result["results"]), 1)
