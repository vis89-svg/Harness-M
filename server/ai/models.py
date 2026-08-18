from django.db import models
from services.providers.groq import GroqProvider
from services.providers.openrouter import OpenRouterProvider
from services.providers.ollama import OllamaProvider
from services.routing.ModelRouter import ModelRouter
from services.model_selection.Classifier import ModelClassifier
from services.context.builder import ContextBuilder
from services.summarization.summarizer import ConversationSummarizer
from services.reliability.timeout import timeout, TimeoutError
from services.reliability.retry import retry
from services.reliability.fallback import ProviderFallback
from services.tools import get_available_tools
from services.search.service import WebSearchService
from files.uploaders import validate_file, get_allowed_file_types, get_max_file_size, upload_file_to_supabase
from files.processors.processor import FileProcessor
from services.titles.generator import TitleGenerator
from observability.services import ObservabilityService
from memory.services.service import MemoryService


class AIService:
    """Service class for AI interactions with full feature set"""
    
    PROVIDERS = {
        "groq": GroqProvider,
        "openrouter": OpenRouterProvider,
        "ollama": OllamaProvider,
    }
    
    def __init__(self, provider_name="groq"):
        """Initialize AI service with specified provider"""
        self.provider_name = provider_name
        self.provider = self._init_provider(provider_name)
        self.model_router = ModelRouter()
        self.classifier = ModelClassifier()
        self.summarizer = ConversationSummarizer(ai_service=self)
        self.fallback = ProviderFallback()
        self.search_service = WebSearchService()
        self.file_processor = FileProcessor()
        self.title_generator = TitleGenerator(ai_service=self)
        self.memory_service = MemoryService()
    
    def _init_provider(self, provider_name):
        """Initialize and return the specified provider instance"""
        if provider_name in self.PROVIDERS:
            return self.PROVIDERS[provider_name]()
        else:
            return GroqProvider()
    
    def set_provider(self, provider_name):
        """Switch AI provider at runtime"""
        self.provider_name = provider_name
        self.provider = self._init_provider(provider_name)
    
    @timeout(seconds=30, error_message="AI API call timed out")
    @retry(max_attempts=3, delay=0.5, backoff=2)
    def _generate_with_reliability(self, provider, messages, model=None, **kwargs):
        """Generate with timeout and retry wrapping"""
        return provider.generate(messages, model=model, **kwargs)
    
    def generate(self, messages, model=None, conversation=None, user=None, **kwargs):
        """Generate a response using the configured provider with all features"""
        import time
        
        if not messages:
            raise ValueError("No messages provided")
        
        start_time = time.time()
        used_fallback = False
        fallback_provider = None
        error = None
        
        try:
            return self._generate_impl(messages, model=model, **kwargs)
        except Exception as e:
            error = str(e)
            # Try fallback provider chain
            try:
                fallback_result = self._generate_with_fallback(messages, model=model, **kwargs)
                used_fallback = True
                fallback_provider = fallback_result.get("provider_used")
                return fallback_result["response"]
            except Exception:
                raise
        finally:
            latency_ms = int((time.time() - start_time) * 1000)
            try:
                ObservabilityService().record_usage(
                    provider=self.provider_name,
                    model=model or "unknown",
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=latency_ms,
                    error=error,
                    used_fallback=used_fallback,
                    fallback_provider=fallback_provider,
                    conversation=conversation,
                    user=user,
                )
            except Exception:
                pass
    
    def _generate_impl(self, messages, model=None, **kwargs):
        """Core generation logic (routing, classification, tools, search)"""
        # Extract the most recent user message (the current question)
        user_content = ""
        for msg in reversed(messages):
            if msg.get("role") == "user" and msg.get("content"):
                user_content = msg["content"]
                break
        if not user_content:
            primary_message = messages[0] if messages else {}
            user_content = primary_message.get("content", "") if primary_message else ""
        
        # Apply model routing if model not explicitly specified
        if model is None:
            routing = ModelRouter.route(user_content, messages[1:] if len(messages) > 1 else None)
            model = routing["model"]
        
        # Classify the task for informational purposes
        try:
            classification = self.classifier.classify(user_content)
        except Exception:
            classification = None
        
        # Determine if tools should be used
        use_tools = False
        if classification and self.classifier.should_use_tools(user_content).get("use_tools", False):
            use_tools = True
        
        # Determine if web search should be used
        use_search = False
        if classification:
            search_intent = self.search_service.needs_search(user_content)
            use_search = search_intent.get("requires", False)
        
        # Determine if file processing should be used
        use_file_processing = False
        
        # Generate with appropriate features
        if use_tools or use_search:
            # Build context with search results if needed
            context = self._build_context_with_features(
                messages, use_tools, use_search
            )
            # Generate AI response with context
            return self._generate_with_reliability(
                self.provider, context, model=model, **kwargs
            )
        else:
            # Normal generation without tools or search
            return self._generate_with_reliability(
                self.provider, messages, model=model, **kwargs
            )
    
    def _build_context_with_features(self, messages, use_tools=False, use_search=False):
        """
        Enrich messages with search results and tool context.

        Performs a live web search when use_search is set and appends the
        results as a system message so the provider can answer with current
        information instead of guessing.

        Returns:
            List of message dicts ready for the provider.
        """
        enriched = list(messages)

        if use_search:
            user_content = ""
            for msg in reversed(messages):
                if msg.get("role") == "user" and msg.get("content"):
                    user_content = msg["content"]
                    break

            try:
                intent = self.search_service.needs_search(user_content)
                query = intent.get("suggested_query") or user_content

                from datetime import datetime, timezone, timedelta

                now = datetime.now(timezone.utc)
                today = now.strftime("%A, %B %d, %Y")
                cutoff = (now - timedelta(days=7)).strftime("%B %d, %Y")

                # Weather questions get live conditions from Open-Meteo (free, no key)
                weather_context = ""
                try:
                    from services.weather.service import WeatherService

                    if WeatherService.is_weather_query(user_content):
                        if WeatherService.is_multi_location_query(user_content):
                            # Multiple places at once (e.g. all Kerala districts)
                            weather_list = WeatherService.get_weather_many(
                                WeatherService.KERALA_DISTRICTS
                            )
                            weather_context = (
                                "Live weather data from Open-Meteo:\n"
                                + WeatherService.format_weather_many_for_ai(weather_list)
                                + "\n"
                            )
                        else:
                            location = WeatherService.extract_location(user_content)
                            weather = WeatherService.get_weather(location)
                            if not weather.get("error"):
                                weather_context = (
                                    "Live weather data from Open-Meteo:\n"
                                    + WeatherService.format_for_ai(weather)
                                    + "\n"
                                )
                except Exception:
                    weather_context = ""

                # Resolve relative dates ('next month' -> 'september 2026') so the
                # search targets the right period
                resolved_query = self.search_service.expand_relative_time(query)
                lower_query = resolved_query.lower()
                period = self.search_service.extract_requested_period(resolved_query)
                if period and WeatherService.is_weather_query(user_content):
                    # Weather answers are grounded in live Open-Meteo data;
                    # period partitioning only applies to non-weather queries
                    period = None
                search_results = self._search_with_strategy(
                    resolved_query, lower_query, period, now, WeatherService
                )
                stale_dropped = search_results.get("stale_results_dropped", 0)
                had_results = bool(search_results.get("results"))
                period_note = self._tag_period_evidence(search_results, period)
                entity_note = self._check_entity_verification(
                    intent, user_content, search_results
                )
                fare_note = self._enrich_fare_pages(search_results, period, lower_query)
                formatted = self.search_service.format_results_for_ai(search_results)

                stale_note = (
                    f"\n(Note: {stale_dropped} older search results were filtered out "
                    "because their dates fell before the freshness window.)"
                    if stale_dropped
                    else ""
                )

                # Report search failures/empty results accurately so the model
                # does not claim it has no live feed at all
                if search_results.get("error"):
                    status_note = (
                        "\n\nNOTE: The live web search failed with an error "
                        f"({search_results['error']}). Tell the user that live "
                        "search is temporarily unavailable and answer from your "
                        "general knowledge if you can, clearly marking anything "
                        "you could not verify."
                    )
                elif not search_results.get("results") and had_results:
                    # All results were excluded by period verification; the
                    # period_note explains why, so no extra status line here
                    status_note = ""
                elif not search_results.get("results"):
                    status_note = (
                        "\n\nNOTE: The live web search returned no results for "
                        "this query. Say that you could not find current "
                        "information and avoid inventing any."
                    )
                else:
                    status_note = search_results.get("note", "")

                enriched.append({
                    "role": "system",
                    "content": (
                        f"Today's date is {today} (UTC). Freshness window: only "
                        f"treat web results published on or after {cutoff} as "
                        "current - this is a freshness filter, NOT a knowledge "
                        "cutoff, and you must not describe it as one. Your "
                        "training knowledge may be older - verify facts "
                        "against the provided data.\n\n"
                        + weather_context
                        + "\n"
                        "Current information from live web search (query: "
                        f"{resolved_query}):\n{formatted}{stale_note}{status_note}{period_note}{entity_note}{fare_note}\n\n"
                        "Instructions: Prefer the live weather data above when "
                        "answering weather questions - it is observed data, more "
                        "reliable than web snippets. For weather answers, present "
                        "the conditions as a compact card: a header with the "
                        "location and its local date (use the Local date field - "
                        "'Today' means the location's local date, not UTC), then "
                        "one short line per parameter (condition/temperature, "
                        "humidity, wind, observed local time, source) using the "
                        "same emojis as the data. If the question asked about "
                        "several places (e.g. all districts), present one compact "
                        "row per place with its live data - do not substitute "
                        "typical or average values. Use the web search results "
                        "as supporting context and cite them with URLs. "
                        "GROUNDING RULE: every specific claim (codes, prices, "
                        "dates, names, numbers) must come from the provided "
                        "data above. If the data lacks it, say 'I could not "
                        "verify X' - never invent. Never cite events dated "
                        "after today. TEMPORAL RULE: a source or event dated "
                        "after today describes an upcoming or planned event - "
                        "never present it as something that already happened, "
                        "and treat sources dated in the future as unreliable. "
                        "PRICE RULE: when reporting prices or fares, always "
                        "state the exact date or period the price applies to, "
                        "as given by the source. Never claim a price covers a "
                        "different date than the source states (for example, "
                        "do not present tomorrow's or an undated fare as the "
                        "'next month' fare); if the results lack fares for the "
                        "asked period, say so and give only what the sources "
                        "actually show. EVIDENCE TAGS: results marked "
                        "[IN-PERIOD] are the only ones that may support a "
                        "claim about the requested dates; results marked "
                        "[UNDATED] are generic (no date stated) and may be "
                        "reported only with an explicit 'no date specified' "
                        "caveat, never as evidence for a specific period. "
                        "When you report a concrete fare that has no date "
                        "within the requested period, always pair it with "
                        "the explicit caveat that you could not verify it "
                        "applies to any departure date in that period. For "
                        "price/fare questions where period-specific evidence "
                        "is missing, close by offering to search again for "
                        "a specific date or flexible date range (for example "
                        "'give me a specific September date, or a range like "
                        "Sept 1-30, and I can compare fares for those "
                        "dates') - do not fall back to generic 'open a "
                        "flight aggregator' advice. When evidence includes both a "
                        "generic starting fare and date-specific fares (for "
                        "example the 'Dated fares from source pages' block), "
                        "prefer the date-specific fares and name the "
                        "cheapest verified date. UNKNOWN != FALSE: if you "
                        "cannot verify that an entity (country, library, "
                        "product, person) exists, do not describe it as "
                        "factual and do not claim it does not exist - say "
                        "you could not verify it and ask for context. "
                        "Never construct a fact merely because a "
                        "plausible-sounding answer exists. CONFLICT RULE: "
                        "if the results disagree, prefer the source with "
                        "the most recent timestamp and the strongest domain "
                        "authority, explain the conflict to the user, and "
                        "never choose one claim simply because it appears "
                        "first. NEWS RANKING RULE: when the user asks for "
                        "the biggest/largest/top stories, rank by how many "
                        "independent sources report the same story and by "
                        "recency; give publication timestamps when the "
                        "snippets contain them; and state explicitly when "
                        "the ranking reflects editorial judgment rather "
                        "than a factual measure. "
                        "CRITICAL: Never present old articles "
                        "as current events. If the search results are dated "
                        "before the freshness window or conflict with the "
                        "live data, say so explicitly and prefer the live "
                        "data. Do not fabricate facts not present in the "
                        "data. If the data does not contain the answer, say "
                        "so honestly. Do not call tools or functions - "
                        "answer directly using the data above."
                    ),
                })
            except Exception:
                pass  # Search failed; fall through to normal generation

        return enriched

    def _tag_period_evidence(self, search_results, period):
        """Deterministic evidence check for date-range queries.

        Drops results dated outside the requested period, tags the kept ones
        as [IN-PERIOD]/[UNDATED], and returns a note describing what happened
        (empty when no period was requested).
        """
        if not period:
            return ""
        results = search_results.get("results", [])
        kept, out_count, in_count = [], 0, 0
        for result in results:
            verdict = self.search_service.result_supports_period(
                result.get("title", ""), result.get("excerpt", ""), period
            )
            if verdict == "out-of-period":
                out_count += 1
                continue
            if verdict == "in-period":
                in_count += 1
                result["period_tag"] = "[IN-PERIOD]"
            else:
                result["period_tag"] = "[UNDATED]"
            kept.append(result)
        search_results["results"] = kept

        label = self.search_service.period_label(period)
        lines = []
        if out_count:
            lines.append(
                f"{out_count} search result(s) dated outside {label} were "
                "excluded from the evidence above."
            )
        if not in_count:
            lines.append(
                f"NOTE: no search result is dated within {label} - you must "
                "not claim any price or fact applies to that period. Results "
                "without a date may be reported only with an explicit 'no "
                "date specified' caveat, or say no period-specific "
                "information was found."
            )
        return ("\n\n" + "\n".join(lines)) if lines else ""

    def _search_with_strategy(self, resolved_query, lower_query, period, now, weather_service):
        """Pick the search strategy for the query.

        - News-ranking questions ("biggest stories", "top 5 headlines") run
          several targeted searches that are merged and deduped by domain so
          the model can rank by cross-source repetition.
        - Month-period fare queries get an extra 'cheapest day' search so
          fare-calendar snippets have a chance to surface (search breadth).
        - Everything else uses a single search (date-anchored unless the
          query already carries a concrete future date).
        """
        import re as re_mod

        if not weather_service.is_weather_query(resolved_query):
            news_ranking = re_mod.search(
                r"(biggest|largest|top\s+\d+|major)\b.{0,40}"
                r"\b(news|stories|headlines)\b"
                r"|\b(news|stories|headlines)\b.{0,40}"
                r"\b(biggest|largest|top\s+\d+|major)\b",
                lower_query,
            )
            if news_ranking:
                return self._search_merged([
                    resolved_query,
                    f"{resolved_query} headlines today",
                    f"{resolved_query} {now.strftime('%B %Y').lower()}",
                ])

            is_fare_query = re_mod.search(
                r"\b(flight|flights|fare|fares|price|ticket|cheapest|airline)\b",
                lower_query,
            )
            if is_fare_query and period and period.get("kind") == "month":
                return self._search_merged([
                    resolved_query,
                    f"{resolved_query} cheapest day "
                    f"{self.search_service.period_label(period)}",
                ])

        has_concrete_date = any(
            marker in lower_query
            for marker in ("next month", "next week", "tomorrow")
        )
        return self.search_service.search(
            resolved_query,
            max_results=8 if period else 5,
            anchor_date=not has_concrete_date,
            freshness_days=7,
        )

    def _search_merged(self, variants):
        """Run several targeted searches, merge the results and dedupe by
        domain. Returns a search_results dict."""
        from urllib.parse import urlparse

        merged, seen_domains, stale_total, any_error = [], set(), 0, None
        for variant in variants:
            res = self.search_service.search(
                variant, max_results=6, anchor_date=False, freshness_days=7
            )
            if res.get("error"):
                any_error = res.get("error")
                continue
            stale_total += res.get("stale_results_dropped", 0)
            for result in res.get("results", []):
                domain = urlparse(result.get("url", "")).netloc
                if domain in seen_domains:
                    continue
                seen_domains.add(domain)
                merged.append(result)
                if len(merged) >= 8:
                    break
            if len(merged) >= 8:
                break
        if not merged and any_error:
            return {"error": any_error, "query": variants[0], "results": []}
        return {
            "query": variants[0],
            "results": merged,
            "source": "DuckDuckGo",
            "stale_results_dropped": stale_total,
            "note": " (results merged from multiple targeted searches)",
        }

    def _enrich_fare_pages(self, search_results, period, lower_query):
        """Targeted enrichment layer for date-constrained fare queries.

        Fetches up to 2 source pages from the kept results (preferring fare
        aggregators), extracts dated fares with the deterministic parser,
        keeps only fares inside the requested period, and formats them as an
        [IN-PERIOD] evidence block. Any failure returns '' so the existing
        honest grounding behavior is never weakened."""
        import re as re_mod
        from urllib.parse import urlparse
        from datetime import date as date_cls

        if not period or not search_results.get("results"):
            return ""
        if not re_mod.search(
            r"\b(flight|flights|fare|fares|price|ticket|cheapest|airline)\b",
            lower_query,
        ):
            return ""

        preferred_domains = (
            "ixigo", "makemytrip", "skyscanner", "goindigo", "airindia",
            "easemytrip", "trip.com", "yatra", "cleartrip", "goibibo",
        )
        results = search_results["results"]
        ordered = sorted(
            results,
            key=lambda r: (
                0 if any(
                    d in urlparse(
                        self.search_service.resolve_redirect_url(r.get("url", ""))
                    ).netloc
                    for d in preferred_domains
                ) else 1
            ),
        )
        lines = []
        for result in ordered[:2]:
            url = self.search_service.resolve_redirect_url(result.get("url", ""))
            pairs = self.search_service.fetch_page_fares(url)
            for pair in pairs:
                try:
                    when = date_cls.fromisoformat(pair["date"])
                except (ValueError, KeyError):
                    continue
                if not self.search_service._date_in_period(when, period):
                    continue
                lines.append(
                    f"[IN-PERIOD] Source: {result.get('source', 'web')} "
                    f"(URL: {url}) | Date: {pair['date']} | "
                    f"Fare: Rs {pair['price']}"
                )
        if not lines:
            return ""
        return "\n\nDated fares from source pages:\n" + "\n".join(lines)

    def _check_entity_verification(self, intent, user_content, search_results):
        """Deterministic fake-entity guard for verification questions.

        When the question asks about a specific entity and none of the
        retrieved results mentions that entity's exact name, the results
        cannot verify it - return a note that forces an honest refusal
        instead of letting the model borrow facts from similar-sounding
        entities (e.g. 'Westlandia' vs the Dutch region 'Westland').

        Mentions that come only from user-generated fiction sources (e.g.
        a NationStates wiki page) also cannot verify a real-world entity,
        and produce the same forced-refusal note."""
        if not (intent and intent.get("verification_needed")):
            return ""
        from services.intents.detector import SearchIntent

        entity = SearchIntent.extract_entity_name(user_content)
        if not entity:
            return ""
        if not search_results.get("results"):
            return ""
        results = search_results["results"]
        mention_sources = [
            r for r in results if SearchIntent.entity_mentioned(entity, [r])
        ]
        if not mention_sources:
            return (
                f"\n\nNOTE: the question asks about '{entity}', but NONE of the "
                f"search results mention that exact name - they may concern a "
                f"similar-sounding but different entity. Do not use these results "
                f"to make any claim about '{entity}'. Say you could not verify "
                f"that '{entity}' exists and ask for more context."
            )
        fiction_sources = [
            r for r in mention_sources
            if SearchIntent.is_fiction_source(r.get("url", ""))
        ]
        if len(fiction_sources) == len(mention_sources):
            domains = ", ".join(
                sorted({r.get("url", "").split("/")[2] for r in fiction_sources})
            )
            return (
                f"\n\nNOTE: the question asks about '{entity}', and the only "
                f"search results that mention that name come from user-generated "
                f"fiction sources ({domains}) - fictional content cannot verify "
                f"that '{entity}' is real. Do not present anything from those "
                f"sources as fact about '{entity}'. Say you could not verify "
                f"that '{entity}' exists and ask for more context."
            )
        return ""

    def _generate_with_fallback(self, messages, model=None, **kwargs):
        """Generate using the fallback provider chain."""
        try:
            result = self.fallback.execute_with_fallback(messages, model=model, **kwargs)
            if isinstance(result, tuple):
                response, was_primary = result
                provider_used = self.provider_name if was_primary else "openrouter"
            else:
                response = result
                provider_used = getattr(result, "model", self.provider_name)
            return {
                "response": response,
                "provider_used": provider_used,
            }
        except AttributeError:
            # Fallback API not compatible; fall back to primary provider
            response = self._generate_with_reliability(self.provider, messages, model=model, **kwargs)
            return {
                "response": response,
                "provider_used": self.provider_name,
            }
    
    def stream(self, messages, model=None, **kwargs):
        """Stream a response using the configured provider.

        Like generate(), detects whether the current question needs live web
        search and injects search context before streaming.
        """
        if model is None:
            model = "openai/gpt-oss-20b"

        # Determine if web search should be used (same logic as _generate_impl)
        user_content = ""
        for msg in reversed(messages):
            if msg.get("role") == "user" and msg.get("content"):
                user_content = msg["content"]
                break

        use_search = False
        if user_content:
            try:
                search_intent = self.search_service.needs_search(user_content)
                use_search = search_intent.get("requires", False)
            except Exception:
                use_search = False

        if use_search:
            messages = self._build_context_with_features(messages, use_search=True)

        return self.provider.stream(messages, model=model, **kwargs)
    
    def get_context_limit(self):
        """Get the maximum context token limit from current provider"""
        return self.provider.get_context_limit()
    
    def get_context(self, conversation, user, 
                    recent_count=10, include_summary=True,
                    include_memories=True, include_history=True,
                    max_history_messages=20):
        """Build complete context for AI request"""
        builder = ContextBuilder(
            ai_service=self,
            conversation=conversation,
            user=user,
            recent_message_count=recent_count,
        )
        return builder.build(
            include_summary=include_summary,
            include_memories=include_memories,
            include_history=include_history,
            max_history_messages=max_history_messages
        )
    
    def classify_task(self, user_message):
        """Classify the task type and complexity"""
        return self.classifier.classify(user_message)
    
    def should_use_tools(self, user_message):
        """Determine if tool use is required"""
        return self.classifier.should_use_tools(user_message)
    
    def summarize_conversation(self, messages, model=None):
        """Create a structured summary of a conversation"""
        return self.summarizer.summarize(messages=messages, model=model)
    
    def generate_title(self, messages) -> str:
        """Generate a conversation title from the first messages."""
        return self.title_generator.generate_title(messages)