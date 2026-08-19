from django.db import models
from django.conf import settings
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
        """Generate with timeout and retry wrapping.

        Internal bookkeeping kwargs (conversation, user, attached_file_id)
        are stripped before the provider call - providers only accept
        API-valid parameters."""
        provider_kwargs = {
            k: v for k, v in kwargs.items()
            if k not in ("conversation", "user", "attached_file_id")
        }
        return provider.generate(messages, model=model, **provider_kwargs)
    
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
            return self._generate_impl(
                messages, model=model, user=user, conversation=conversation,
                **kwargs,
            )
        except Exception as e:
            error = str(e)
            # Try fallback provider chain
            try:
                fallback_result = self._generate_with_fallback(
                    messages, model=model, user=user, conversation=conversation,
                    **kwargs,
                )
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

        # Deterministic tool routing (calculator, datetime, documents)
        tool_action = None
        try:
            from services.tools.router import ToolRouter
            tool_action = ToolRouter().route(
                user_content,
                user=kwargs.get("user"),
                attached_file_id=kwargs.get("attached_file_id"),
            )
        except Exception:
            tool_action = None
        if tool_action and tool_action.get("tool") == "xlsx_create":
            tool_action = self._create_xlsx_from_query(user_content, kwargs.get("user"))
        elif tool_action and tool_action.get("tool") == "file_document":
            tool_action = self._attach_document_action(tool_action, kwargs.get("user"))

        if tool_action and tool_action.get("tool") == "xlsx_create" and tool_action.get("table_headers") is not None:
            # Deterministic spreadsheet card: fixed sentence + structured table.
            return {
                "content": "Your spreadsheet is ready below.",
                "model": model or "openai/gpt-oss-20b",
                "token_count": 0,
                "table_headers": tool_action.get("table_headers"),
                "table_rows": tool_action.get("table_rows"),
                "download_url": tool_action.get("download_url", ""),
            }

        if tool_action and tool_action.get("block"):
            # Deterministic tools (calculator/datetime) answer directly -
            # no LLM phrasing, no risk of the model re-deriving numbers.
            direct = self._tool_direct_answer(tool_action)
            if direct is not None:
                return {
                    "content": direct,
                    "model": model or "openai/gpt-oss-20b",
                    "token_count": 0,
                }
            # Tool answers are exact - build context without web search
            context = list(messages)
            if not any(m.get("role") == "system" for m in context):
                context.insert(0, {
                    "role": "system",
                    "content": "You are a helpful AI assistant. Be honest "
                    "about uncertainty. Never invent facts, names, numbers, "
                    "or codes to make an answer look plausible.",
                })
            context.append({"role": "system", "content": tool_action["block"]})
            return self._generate_with_reliability(
                self.provider, context, model=model, **kwargs
            )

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

    def _tool_direct_answer(self, tool_action):
        """Produce a deterministic answer for calculator/datetime results.

        Returns None when the result is an error or the tool needs LLM
        phrasing (documents, xlsx creation)."""
        result = tool_action.get("result") or {}
        if result.get("error"):
            return None
        if tool_action.get("tool") == "datetime" and result.get("answer"):
            return result["answer"]
        if tool_action.get("tool") == "calculator" and "formatted" in result:
            return f"The answer is {result['formatted']}."
        return None

    def _direct_stream(self, content, model=None, meta=None, **kwargs):
        """Return a minimal single-chunk stream for deterministic answers.

        When meta is provided, a final chunk with a .meta attribute carries
        structured data (e.g. spreadsheet table) to the view, which stores
        it on the saved message."""
        from types import SimpleNamespace

        chunk = SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content=content))]
        )
        if meta is not None:
            meta_chunk = SimpleNamespace(meta=meta)
            return iter([chunk, meta_chunk])
        return iter([chunk])

    def _create_xlsx_from_query(self, user_content, user):
        """Create an Excel file from a natural-language request.

        The LLM produces a small JSON sheet spec, openpyxl writes the file
        deterministically, a File row is created, and the result is returned
        as a grounded tool block. Any failure returns None (graceful
        fallback to normal generation)."""
        if not user or not user.is_authenticated:
            return None
        import json
        import re as re_mod
        from datetime import datetime
        from pathlib import Path

        spec_prompt = (
            "You create Excel spreadsheet specs. The user asked: {q}\n\n"
            "Reply with ONLY a JSON object (no markdown, no comments) of "
            "the form:\n{{\"sheet\": \"<name>\", \"headers\": [\"A\", \"B\"], "
            "\"rows\": [[...], [...]]}}\nDesign sensible sample data for the "
            "request. Keep it under 30 rows. Include a 'Date' header for "
            "trackers. Numbers as numbers, text as strings.\n"
            "IMPORTANT: 'headers' MUST be descriptive column names derived "
            "from the request (e.g. Item, Category, Cost) and MUST be present."
        )
        spec = None
        for attempt in range(2):
            try:
                raw = self._generate_with_reliability(
                    self.provider,
                    [
                        {"role": "system", "content": "You output JSON only."},
                        {"role": "user", "content": spec_prompt.format(
                            q=user_content[:500])},
                    ],
                    model="openai/gpt-oss-20b",
                    temperature=0.2,
                )
                content = raw if isinstance(raw, str) else raw.get("content", "")
                cleaned = re_mod.sub(
                    r"^```json\s*|^```\s*|```\s*$", "", content.strip(),
                    flags=re_mod.IGNORECASE,
                )
                spec = json.loads(cleaned)
                if spec.get("headers") or not spec.get("rows"):
                    break
                spec_prompt += (
                    "\nYour previous reply forgot the 'headers' field. "
                    "ALWAYS include descriptive 'headers'."
                )
            except Exception:
                spec = None
                break
        if not spec:
            return None

        sheet = str(spec.get("sheet", "Sheet1"))[:50]
        headers = spec.get("headers") or []
        rows = [
            row for row in (spec.get("rows") or [])[:30]
            if isinstance(row, (list, tuple))
        ]
        try:
            import openpyxl

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = sheet
            if headers:
                ws.append(headers)
            for row in rows[:30]:
                ws.append(row)
            user_dir = Path(settings.MEDIA_ROOT) / f"user_{user.id}"
            user_dir.mkdir(parents=True, exist_ok=True)
            filename = f"spreadsheet_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
            path = user_dir / filename
            wb.save(path)
            from files.models import File

            file = File.objects.create(
                user=user,
                original_name=filename,
                stored_path=str(path.relative_to(settings.MEDIA_ROOT)),
                size=path.stat().st_size,
                mime=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
                ext="xlsx",
            )
        except Exception:
            return None
        block = (
            "Tool result (xlsx_create):\n"
            f"Created spreadsheet '{sheet}' with {len(rows)} data rows.\n"
            f"File ID: {file.id}\n"
            f"Download URL: /api/files/{file.id}/download/\n\n"
            "Tell the user the file is ready and give them the download URL."
        )
        return {
            "tool": "xlsx_create",
            "file_id": file.id,
            "block": block,
            "table_headers": headers,
            "table_rows": rows,
            "download_url": f"/api/files/{file.id}/download/",
        }

    def _attach_document_action(self, action, user):
        """Turn a file_document action into a grounded evidence block with
        the file's extracted content (page references included).

        Short documents are injected whole (up to DOC_CAP chars). Longer
        documents select the pages whose text best matches the question, so
        answers that live deep in a long file are still reachable."""
        if not user or not user.is_authenticated:
            return None
        from files.models import File
        from pathlib import Path

        try:
            file = File.objects.get(pk=action.get("file_id"), user=user, deleted=False)
        except File.DoesNotExist:
            return None
        path = Path(settings.MEDIA_ROOT) / file.stored_path
        if not path.exists():
            return None
        try:
            processed = self.file_processor.process(str(path))
        except Exception:
            processed = None
        if not processed or not (processed.get("full_text") or "").strip():
            block = (
                "Tool result (file_document):\n"
                f"File '{file.original_name}' could not be processed.\n\n"
                "Say the file could not be read and ask the user to try "
                "another format."
            )
            return {"tool": "file_document", "file_id": file.id, "block": block}

        full_text = self._select_document_pages(
            processed.get("full_text") or "",
            processed.get("chunks") or [],
            action.get("query") or "",
        )
        block = (
            "Tool result (file_document):\n"
            f"Uploaded document: {file.original_name} (type {file.ext})\n"
            f"Extracted content:\n{full_text}\n\n"
            "Answer the user's question using ONLY this document content. "
            "GROUNDING RULES:\n"
            "- Every specific claim must come from the document text above. "
            "If the document lacks the information, say you could not find "
            "it. Never invent content that is not in the document.\n"
            "- UNITS: quote figures with the unit exactly as printed (e.g. "
            "'482.0 lakh' or '4.82 crore', 'minutes', '%'). 1 crore = 100 "
            "lakh. Never change or substitute a figure's printed unit, and "
            "never merge a number from one table with the unit of another.\n"
            "- ROADMAPS: each roadmap/table row lists its own owner, date "
            "and dependency. Never infer ordering, plans, or relationships "
            "that are not written in the document.\n"
            "- CAVEATS: before answering questions about verification, "
            "assumptions or uncertainty, scan the document for phrases like "
            "'not yet independently verified', 'attribution', 'assumed' and "
            "quote them exactly.\n"
            "- COMPUTATION: when asked to combine figures, use only the "
            "listed numbers and keep their printed units in the answer."
        )
        return {"tool": "file_document", "file_id": file.id, "block": block}

    # Max characters of document text injected into the LLM block.
    DOC_CAP = 30000

    @staticmethod
    def _select_document_pages(full_text, chunks, query):
        """Return full_text when it fits, else the pages matching the query."""
        if len(full_text) <= AIService.DOC_CAP:
            return full_text
        import re as re_mod

        stopwords = {
            "what", "is", "the", "of", "in", "to", "and", "a", "an", "for",
            "on", "with", "from", "does", "are", "was", "were", "did", "do",
            "this", "that", "these", "those", "it", "its", "how", "much",
            "many", "total", "which", "when", "who", "where", "why", "not",
            "be", "by", "at", "or", "as", "my", "about", "tell", "me",
            "please", "can", "you", "could", "will", "would", "should",
        }
        terms = [
            t for t in re_mod.findall(r"[a-z0-9₹%.-]+", query.lower())
            if t not in stopwords and len(t) > 1
        ]
        scored = []
        for chunk in chunks:
            text = (chunk.get("text") or "").lower()
            score = sum(text.count(t) for t in terms)
            scored.append((score, chunk))
        scored.sort(key=lambda item: (-item[0], item[1].get("chunk_index", 0)))
        # Always keep the first chunk (document context) + top matches.
        selected = []
        used = set()
        for score, chunk in scored:
            if score == 0 and selected:
                break
            idx = chunk.get("chunk_index", 0)
            if idx in used:
                continue
            used.add(idx)
            selected.append(chunk)
            if sum(len(c.get("text") or "") for c in selected) >= AIService.DOC_CAP:
                break
        if not selected:
            selected = chunks[:1]
        selected.sort(key=lambda c: c.get("chunk_index", 0))
        parts = []
        for c in selected:
            part = c.get("text") or ""
            pages = c.get("pages") or []
            if pages and not re_mod.search(r"\[Page \d+\]", part):
                part = f"[Page {pages[0]}]\n{part}"
            parts.append(part)
        return "\n\n".join(parts)[:AIService.DOC_CAP]
    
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
        provider_kwargs = {
            k: v for k, v in kwargs.items()
            if k not in ("conversation", "user", "attached_file_id")
        }
        try:
            result = self.fallback.execute_with_fallback(
                messages, model=model, **provider_kwargs
            )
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
            response = self._generate_with_reliability(
                self.provider, messages, model=model, **provider_kwargs
            )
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

        provider_kwargs = {
            k: v for k, v in kwargs.items()
            if k not in ("conversation", "user", "attached_file_id")
        }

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

        # Deterministic tool routing (calculator, datetime, documents)
        tool_action = None
        try:
            from services.tools.router import ToolRouter
            tool_action = ToolRouter().route(
                user_content,
                user=kwargs.get("user"),
                attached_file_id=kwargs.get("attached_file_id"),
            )
        except Exception:
            tool_action = None
        if tool_action and tool_action.get("tool") == "xlsx_create":
            tool_action = self._create_xlsx_from_query(
                user_content, kwargs.get("user")
            )
            if tool_action and tool_action.get("table_headers") is not None:
                # Deterministic spreadsheet card: sentence + meta event with
                # the structured table for the view to store on the message.
                return self._direct_stream(
                    "Your spreadsheet is ready below.",
                    model=model,
                    meta={
                        "table_headers": tool_action.get("table_headers"),
                        "table_rows": tool_action.get("table_rows"),
                        "download_url": tool_action.get("download_url", ""),
                    },
                    **kwargs,
                )
        elif tool_action and tool_action.get("tool") == "file_document":
            tool_action = self._attach_document_action(
                tool_action, kwargs.get("user")
            )

        if tool_action and tool_action.get("block"):
            # Deterministic tools (calculator/datetime) answer directly.
            direct = self._tool_direct_answer(tool_action)
            if direct is not None:
                return self._direct_stream(direct, model=model, **kwargs)
            messages = list(messages)
            if not any(m.get("role") == "system" for m in messages):
                messages.insert(0, {
                    "role": "system",
                    "content": "You are a helpful AI assistant. Be honest "
                    "about uncertainty. Never invent facts, names, numbers, "
                    "or codes to make an answer look plausible.",
                })
            messages.append({"role": "system", "content": tool_action["block"]})
            return self.provider.stream(messages, model=model, **provider_kwargs)

        if use_search:
            messages = self._build_context_with_features(messages, use_search=True)

        return self.provider.stream(messages, model=model, **provider_kwargs)
    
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