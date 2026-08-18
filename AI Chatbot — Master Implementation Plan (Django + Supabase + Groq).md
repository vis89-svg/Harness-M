# AI Chatbot — Master Implementation Plan

## 0. Project Goal

Build a ChatGPT-like conversational AI application for fewer than ~50 users.

Primary stack:

```text
Frontend      → React / Next.js
Backend       → Django + Django REST Framework
Database      → Supabase PostgreSQL
Storage       → Supabase Storage
AI            → Groq
Future AI     → OpenRouter / other providers / Ollama
```

The application should provide:

- Persistent conversations
- Multi-turn contextual understanding
- Conversation summaries
- AI-assisted memory
- Multiple AI models/providers
- Streaming responses
- Model routing
- Tool/web search capability
- File understanding
- RAG
- Error handling and fallbacks
- Authentication
- Secure API-key handling
- Conversation management

The initial system should optimize for:

1. Conversational quality
2. Correctness
3. Simplicity
4. Maintainability
5. Low cost

Do NOT optimize for massive scale initially.

---

# 1. High-Level Architecture

```text
                         ┌─────────────────────┐
                         │      Frontend       │
                         │                     │
                         │ React / Next.js     │
                         │ Chat UI             │
                         │ Conversations      │
                         │ Model selector      │
                         │ Streaming UI        │
                         └──────────┬──────────┘
                                    │
                                    │ HTTPS
                                    ▼
                         ┌─────────────────────┐
                         │       Django        │
                         │       + DRF         │
                         │                     │
                         │ Authentication      │
                         │ Chat API            │
                         │ Context Builder     │
                         │ Model Router        │
                         │ Tool Router          │
                         │ Memory Manager       │
                         └──────────┬──────────┘
                                    │
                ┌───────────────────┼───────────────────┐
                │                   │                   │
                ▼                   ▼                   ▼
        ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
        │   Supabase   │    │ AI Providers │    │    Tools     │
        │              │    │              │    │              │
        │ PostgreSQL   │    │ Groq         │    │ Web Search   │
        │ Auth*        │    │ OpenRouter   │    │ Calculator   │
        │ Storage      │    │ Ollama       │    │ Files        │
        │ Vector/RAG   │    │ Other APIs   │    │ External APIs│
        └──────────────┘    └──────────────┘    └──────────────┘
```

\* Supabase Auth is optional. Django authentication can also be used.

---

# 2. Backend Stack

Use:

```text
Python
Django
Django REST Framework
```

Suggested Django structure:

```text
backend/
│
├── manage.py
│
├── config/
│   ├── settings.py
│   ├── urls.py
│   └── ...
│
├── apps/
│   ├── users/
│   ├── conversations/
│   ├── chat/
│   ├── memory/
│   ├── ai/
│   ├── tools/
│   └── files/
│
├── services/
│   ├── context/
│   ├── retrieval/
│   ├── routing/
│   └── providers/
│
└── requirements.txt
```

Keep the AI logic in services rather than putting everything inside Django views.

---

# 3. Supabase Architecture

Use Supabase primarily for managed infrastructure.

```text
Supabase
│
├── PostgreSQL
│   ├── Users
│   ├── Conversations
│   ├── Messages
│   ├── Summaries
│   ├── Memories
│   └── Tool calls
│
├── Storage
│   ├── PDFs
│   ├── Documents
│   └── Attachments
│
└── Vector/RAG capabilities
    ├── Embeddings
    └── Semantic retrieval
```

Django remains the main application backend.

---

# 4. Database Design

Use Supabase PostgreSQL.

## users

```text
id
email
password/auth reference
created_at
```

## conversations

```text
id
user_id
title
summary
model
created_at
updated_at
```

## messages

```text
id
conversation_id
role
content
model
token_count
created_at
```

Roles:

```text
system
user
assistant
tool
```

## memories

```text
id
user_id
content
type
importance
created_at
updated_at
```

## tool_calls

```text
id
conversation_id
message_id
tool_name
arguments
result
created_at
```

## Optional later tables

```text
documents
document_chunks
embeddings
conversation_branches
message_versions
usage_records
```

Do not create every table on day one.

---

# 5. Phase 1 — Basic Chat

Build the smallest usable chatbot.

Flow:

```text
User
 ↓
React
 ↓
Django API
 ↓
Groq
 ↓
Django
 ↓
React
```

Implement:

- Django project
- DRF
- Groq integration
- Chat endpoint
- Basic conversation model
- Message model
- Save user message
- Generate response
- Save assistant response

At this stage do NOT build:

- Memory
- RAG
- Complex routing
- Tools
- Multiple providers

First prove that the core chat works.

---

# 6. Phase 2 — Persistent Conversations

Implement:

```text
POST   /api/conversations/
GET    /api/conversations/
GET    /api/conversations/<id>/
PATCH  /api/conversations/<id>/
DELETE /api/conversations/<id>/
```

The frontend should provide:

```text
New Chat
Chat 1
Chat 2
Chat 3
...
```

Every conversation gets a permanent ID.

---

# 7. Phase 3 — Context Management

Build a dedicated Context Builder service.

```text
Context Builder
│
├── System instructions
├── Conversation summary
├── Recent messages
├── Relevant memories
└── Retrieved historical messages
```

Initial V1 strategy:

```text
System prompt
+
Conversation summary
+
Last N messages
```

Do not blindly send the entire conversation forever.

---

# 8. Phase 4 — AI Conversation Summarization

When a conversation becomes large:

```text
Conversation
 ↓
Django
 ↓
AI summarizer
 ↓
Structured summary
 ↓
Supabase
```

The summary should preserve:

- User goals
- Requirements
- Constraints
- Technical decisions
- Important facts
- Unresolved questions
- Important context

Use structured output such as:

```json
{
  "topic": "...",
  "goals": [],
  "decisions": [],
  "requirements": [],
  "constraints": [],
  "unresolved_questions": [],
  "important_context": []
}
```

---

# 9. Phase 5 — Recent Context + Summary

Never rely entirely on a summary.

Use:

```text
Older messages
      ↓
Conversation summary

Recent messages
      ↓
Raw conversation

              ↓
       Context Builder
              ↓
             Groq
```

This is specifically designed to handle the "beating around the bush" problem.

Recent conversation preserves exact wording.

The summary preserves older information.

---

# 10. Phase 6 — Historical Context Retrieval

Eventually conversations become long.

Add semantic retrieval.

```text
Old messages
 ↓
Embeddings
 ↓
Supabase vector storage
 ↓
Similarity search
 ↓
Relevant historical messages
 ↓
Context Builder
 ↓
Groq
```

This allows:

> "What was that caching approach we discussed 100 messages ago?"

without sending 100 messages to the model.

---

# 11. Phase 7 — AI-Assisted Intent Detection

Before generating an answer, optionally classify the request.

Example:

```json
{
  "intent": "technical_question",
  "topic": "model_routing",
  "requires_history": true,
  "requires_search": false,
  "requires_tool": false
}
```

The AI can recommend what context is necessary.

Django then decides what actually gets retrieved.

---

# 12. Phase 8 — Memory

Separate memory from conversation history.

Conversation:

> What happened here?

Memory:

> What information is useful across conversations?

Flow:

```text
Conversation
 ↓
AI memory extractor
 ↓
Candidate memories
 ↓
Importance filtering
 ↓
Supabase
```

Do not permanently store every user statement.

---

# 13. Phase 9 — Memory Retrieval

For a new conversation:

```text
User message
 ↓
Relevant memory retrieval
 ↓
Context Builder
 ↓
Groq
```

Example:

```text
User:
"How should I structure my backend?"

Relevant memory:
- User prefers Django.
- User uses Supabase.
- User is building an AI chatbot.

Those facts can be supplied to the model.

---

# 14. Phase 10 — Streaming

Implement streaming so responses appear progressively.

```text
Groq
 ↓
stream
 ↓
Django
 ↓
SSE / streaming HTTP
 ↓
React
```

UI:

```text
"The"
"The answer"
"The answer is"
"The answer is basically..."
```

This is an important part of the ChatGPT-like experience.

---

# 15. Phase 11 — AI Provider Abstraction

Do not hard-code Groq throughout Django.

Create a provider interface:

```text
AIProvider
│
├── generate()
├── stream()
├── supports_tools()
├── get_context_limit()
└── metadata()
```

Implement:

```text
GroqProvider
OpenRouterProvider
OllamaProvider
```

Initially only implement Groq.

Build the abstraction so additional providers can be added later.

---

# 16. Phase 12 — Model Router

Create:

```text
ModelRouter
```

Input:

```text
user request
+
context
+
available models
```

Output:

```text
provider
model
```

Example:

```text
Simple question
 ↓
Fast model

Coding
 ↓
Coding-capable model

Complex reasoning
 ↓
Strong model
```

Initially use simple deterministic routing.

AI-assisted routing can come later.

---

# 17. Phase 13 — AI Model Selection

Let an AI model classify the complexity of a task.

Example:

```json
{
  "task": "coding",
  "complexity": "high",
  "recommended_model": "model-x"
}
```

Django validates the result before using it.

The AI recommends.

The application enforces.

---

# 18. Phase 14 — Rate Limits

For fewer than 50 users, keep this simple.

Implement:

```text
requests/minute
requests/day
maximum message size
maximum context size
```

Django enforces these.

Do not ask the AI to enforce security or rate limits.

---

# 19. Phase 15 — Reliability

Implement:

### Timeout

```text
Django
 ↓
Groq
 ↓
timeout
 ↓
retry/fallback
```

### Retry

Retry temporary failures.

Do not endlessly retry invalid requests.

### Provider fallback

```text
Groq
 ↓
failure
 ↓
OpenRouter
 ↓
fallback model
```

---

# 20. Phase 16 — Authentication and Security

Use either:

### Option A

Django authentication.

### Option B

Supabase Auth.

For a Django-centric architecture, Django authentication is perfectly reasonable.

Security must be enforced by code.

Protect:

- API keys
- User authentication
- Authorization
- Conversation ownership
- Input validation
- Rate limits
- Database access
- CORS
- Cookies/tokens
- File uploads

Architecture:

```text
Browser
 ↓
Django
 ↓
Groq
```

The browser NEVER receives:

```text
GROQ_API_KEY
```

---

# 21. Phase 17 — Tool Calling

Add tools:

```text
web_search
calculator
weather
file_search
database
custom_api
```

Architecture:

```text
User
 ↓
Groq
 ↓
Tool request
 ↓
Django Tool Router
 ↓
Tool
 ↓
Result
 ↓
Groq
 ↓
Final response
```

---

# 22. Phase 18 — Web Search

For questions requiring current information:

```text
User
 ↓
Groq
 ↓
Search required
 ↓
Django Search Service
 ↓
Web search
 ↓
Results
 ↓
Groq
 ↓
Answer
```

The model should not fabricate current information.

---

# 23. Phase 19 — File Uploads

Use Supabase Storage.

```text
React
 ↓
Django
 ↓
Supabase Storage
```

Store:

```text
PDF
DOCX
TXT
Images
Other supported files
```

Metadata goes into PostgreSQL.

---

# 24. Phase 20 — Document Processing

```text
File
 ↓
Django
 ↓
Parser
 ↓
Extract text
 ↓
Chunk
 ↓
Embeddings
 ↓
Supabase
```

Then:

```text
Question
 ↓
Vector search
 ↓
Relevant chunks
 ↓
Groq
 ↓
Answer
```

---

# 25. Phase 21 — RAG

RAG becomes the common retrieval layer for:

- Documents
- Project knowledge
- Conversation history
- Memories
- Knowledge bases

Architecture:

```text
Question
 ↓
Embedding
 ↓
Supabase vector search
 ↓
Relevant context
 ↓
Context Builder
 ↓
Groq
```

---

# 26. Phase 22 — Context Intelligence

Eventually combine all context sources:

```text
                     User message
                           │
                           ▼
                    Intent Analysis
                           │
          ┌────────────────┼────────────────┐
          ↓                ↓                ↓
      Recent            Memory          History
      messages          retrieval       retrieval
          │                │                │
          └────────────────┼────────────────┘
                           ↓
                    Tool requirements
                           │
                           ▼
                     Context Builder
                           │
                           ▼
                      Model Router
                           │
                           ▼
                          Groq
```

This is the heart of the chatbot.

---

# 27. Phase 23 — Conversation Titles

After initial messages:

```text
Conversation
 ↓
AI
 ↓
"Building a Groq Chatbot"
```

Store title in Supabase.

---

# 28. Phase 24 — Regeneration

Add:

```text
Regenerate
```

Keep the original answer.

Generate a new assistant response.

Optionally allow:

```text
same model
different model
different temperature/settings
```

---

# 29. Phase 25 — Edit User Message

Allow users to edit previous messages.

Example:

```text
Original:
"How do I use Groq?"

Edited:
"How do I use Groq with Django?"
```

Regenerate from that point.

---

# 30. Phase 26 — Conversation Branching

Later support:

```text
Message 10
   │
   ├── Branch A
   │
   └── Branch B
```

This is optional and should come much later.

---

# 31. Phase 27 — Observability

Record:

```text
provider
model
input tokens
output tokens
latency
errors
tool calls
fallbacks
```

This allows you to understand:

- Which model is being used
- How much it costs
- Why requests fail
- Which requests are slow
- How much context is being sent

---

# 32. Phase 28 — Admin Dashboard

Django gives you a major advantage here:

**Django Admin.**

You can expose:

```text
Users
Conversations
Messages
Memories
Tool calls
Usage
Errors
```

without building an entire admin interface from scratch.

This is one reason Django is particularly attractive for this project.

---

# 33. Phase 29 — Testing

Test:

### Chat

- Message sends
- Response arrives
- Messages persist

### Context

- Follow-ups work
- Pronouns resolve
- Previous decisions survive

### Summaries

- Important information survives compression
- Requirements are not lost

### Memory

- Useful facts survive
- Random statements don't become permanent memory

### Retrieval

- Relevant historical messages are found
- Irrelevant messages are filtered

### Providers

- Groq timeout
- Groq failure
- Rate limits
- Invalid responses

### Security

- User A cannot access User B's conversations
- API keys never reach frontend
- Unauthorized requests fail

---

# 34. AI-Assisted Development

AI can help build almost every part of this project.

Use AI as:

```text
Architect
   ↓
Developer
   ↓
Debugger
   ↓
Tester
   ↓
Code reviewer
```

But develop incrementally.

Do not tell an AI:

> "Build me ChatGPT."

Instead:

```text
Build authentication.
Test.

Build conversations.
Test.

Build streaming.
Test.

Build context management.
Test.

Build summaries.
Test.
```

---

# 35. Recommended AI Development Loop

For each feature:

```text
1. Define requirement
        ↓
2. Ask AI for architecture
        ↓
3. Review architecture
        ↓
4. Ask AI to implement
        ↓
5. Run tests
        ↓
6. Debug
        ↓
7. Ask AI to review
        ↓
8. Fix
        ↓
9. Commit
```

---

# 36. AI vs Application Responsibilities

| Component | AI can help implement? | Application enforces? |
|---|---:|---:|
| Context summarization | Yes | Yes |
| Intent detection | Yes | Partially |
| Memory extraction | Yes | Yes |
| Historical retrieval | Yes | Yes |
| Model selection | Yes | Yes |
| Tool selection | Yes | Yes |
| Web search reasoning | Yes | Yes |
| Conversation titles | Yes | No |
| Streaming | Yes | Yes |
| Authentication | Yes | Yes |
| API security | Yes | Yes |
| Rate limiting | Yes | Yes |
| Database access | Yes | Yes |
| API-key protection | Yes | **Yes** |
| Retry/fallback | Yes | Yes |
| RAG | Yes | Yes |
| Testing | Yes | Human verification |

Core principle:

```text
AI = intelligence

Django = authority

Supabase = persistent data/infrastructure

Groq = inference
```

---

# 37. V1 — Build This First

```text
✓ React / Next.js
✓ Django
✓ Django REST Framework
✓ Supabase PostgreSQL
✓ Groq
✓ Authentication
✓ Conversations
✓ Message persistence
✓ Basic context
✓ Streaming
✓ Error handling
✓ Model selector
```

Stop here and test the actual experience.

---

# 38. V2 — Make It Conversationally Good

```text
✓ Conversation summaries
✓ Context builder
✓ Recent messages + summary
✓ Conversation titles
✓ Regeneration
✓ Better context limits
```

This is where the chatbot should start feeling good.

---

# 39. V3 — Give It Memory

```text
✓ Memory extraction
✓ Memory storage
✓ Memory retrieval
✓ Historical message retrieval
✓ Embeddings
✓ Supabase vector search
```

Now conversations can have much deeper continuity.

---

# 40. V4 — Give It Tools

```text
✓ Tool calling
✓ Web search
✓ Calculator
✓ File search
✓ External APIs
```

Now it becomes an assistant rather than simply a text generator.

---

# 41. V5 — Multi-Model AI

```text
✓ Provider abstraction
✓ Groq models
✓ OpenRouter
✓ Ollama
✓ Model router
✓ AI-assisted routing
✓ Provider fallback
```

Now you have your own model platform layer.

---

# 42. V6 — Advanced Knowledge

```text
✓ File uploads
✓ Supabase Storage
✓ Document parsing
✓ Chunking
✓ Embeddings
✓ RAG
✓ Project knowledge bases
```

---

# 43. Final Architecture

```text
                         USER
                           │
                           ▼
                  ┌─────────────────┐
                  │ React / Next.js │
                  └────────┬────────┘
                           │
                           ▼
                  ┌─────────────────┐
                  │ Django + DRF    │
                  │                 │
                  │ Auth            │
                  │ Chat API        │
                  │ Context         │
                  │ Memory          │
                  │ Routing         │
                  │ Tools           │
                  └────────┬────────┘
                           │
             ┌─────────────┼─────────────┐
             │             │             │
             ▼             ▼             ▼
       ┌───────────┐  ┌───────────┐  ┌───────────┐
       │ Supabase  │  │ AI Layer  │  │ Tool Layer│
       │           │  │           │  │           │
       │ PostgreSQL│  │ Groq      │  │ Search    │
       │ Storage   │  │ OpenRouter│  │ Calculator │
       │ Vectors   │  │ Ollama    │  │ Files     │
       └───────────┘  └───────────┘  └───────────┘
```

---

# 44. The Final Request Flow

A mature request should eventually look like:

```text
User sends message
        ↓
Django authenticates user
        ↓
Load conversation
        ↓
Analyze intent
        ↓
Retrieve recent messages
        ↓
Load conversation summary
        ↓
Retrieve relevant memories
        ↓
Retrieve relevant historical messages
        ↓
Determine whether tools are needed
        ↓
Select model
        ↓
Build final context
        ↓
Call Groq
        ↓
Stream response
        ↓
Save response
        ↓
Extract useful memory
        ↓
Update conversation state
```

And importantly, **you do not need all of this on day one**.

Start with:

```text
Django
+
Supabase
+
Groq
+
basic conversations
```

Then progressively add intelligence.

For your <50-user target, this architecture is more than enough. You get Django's Python/AI ecosystem and admin capabilities, Supabase's managed PostgreSQL/storage/vector infrastructure, and Groq's inference — without introducing unnecessary microservices or scaling complexity.