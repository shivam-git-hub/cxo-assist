# CXO Assist — Brainstorm & Design Summary
*Last updated: 2026-06-16*

---

## What We're Building

An AI agent for CXOs and senior management that acts as a **personal intelligence layer + limited-autonomy representative**. It has access to their data sources (Outlook, Slack, Jira, uploaded docs) and helps them query across sources, draft responses, take low-risk actions, and stay on top of everything without context-switching.

**Build strategy**: Start personal (for yourself / small group), then productize. Architecture decisions should not block future multi-tenancy.

---

## Core Philosophy

**"Draft + Approve"** is the primary model. The agent pre-computes actions and waits for a single-tap approval. For genuinely low-risk tasks, it acts autonomously but maintains an audit log.

The differentiator vs. Copilot, Superhuman, etc.: **personal context** — relationship graph, private notes, learned judgment from what you approve/reject over time. The agent knows the CXO, not just their data.

---

## Autonomy Tiers

| Tier | Examples | Behavior |
|---|---|---|
| **Query** | "What's the status of Project X?" | Fully autonomous, read-only |
| **Draft** | Email replies, meeting agendas, status updates | Agent drafts → CXO approves → sends |
| **Low-risk auto** | Create calendar invite, add meeting link, set reminder | Fully autonomous, logged |
| **Supervised auto** | Inbox triage/categorization, mark newsletters read | Autonomous with audit log, CXO can undo |

---

## UX Surfaces

1. **Web App** (primary) — dashboard, chat query interface, approve drafts, settings
2. **Slack Bot** — @mention to query or join threads
3. **Email loop-in** — BCC a special address, agent joins the email thread
4. **Proactive push** — morning briefing, pre-meeting briefs, alerts

### Web App Screens
- **Dashboard**: Morning brief, drafted replies queue, project health grid, decision queue, delegation tracker
- **Chat**: Natural language queries across all connected sources
- **Settings**: Tone/style editor, integration management, priority rules, action log, personal context editor

### Key UX Flows
- **Morning Briefing**: Yesterday summary + today's priorities + drafted replies + meeting prep
- **Email Triage**: Inbox prioritized by agent, drafts ready for one-click approve/send
- **Meeting Prep Brief**: Pushed 30 min before a meeting — attendees, context, suggested agenda
- **Cross-source Query**: "What did we decide about pricing in Q1?" → synthesized answer with cited sources

---

## Confirmed Tech Stack

| Layer | Choice | Notes |
|---|---|---|
| **Frontend** | Plain HTML/CSS/JS | No Node, no build step. Served as static files from FastAPI. |
| **Backend** | Python FastAPI | Better AI/ML ecosystem |
| **LLM** | Provider-agnostic abstraction | Start: Claude + Gemini. Future: Ollama (Hermes/local models) |
| **Database** | PostgreSQL + pgvector | Avoids separate vector DB for v1 |
| **Background jobs** | APScheduler | No Node/BullMQ dependency |
| **Auth** | FastAPI OAuth flows | HTTP-only cookies for sessions |
| **File parsing** | PyMuPDF, python-pptx, python-docx | Per file type |
| **Wiki search** | PostgreSQL FTS (tsvector) | No vectors needed for wiki layer |

### LLM Provider Abstraction
```python
class LLMProvider(ABC):
    def chat(self, messages, tools=None, system=None) -> LLMResponse: ...
    def embed(self, text: str) -> list[float]: ...

class ClaudeProvider(LLMProvider): ...
class GeminiProvider(LLMProvider): ...
class OllamaProvider(LLMProvider): ...  # for Hermes and local models
```

### Data Sources (MVP)
| Source | API | Status |
|---|---|---|
| Microsoft Outlook | Microsoft Graph API (free) | MVP |
| Microsoft Calendar | Microsoft Graph API (free) | MVP |
| Slack | Slack API + webhooks (free) | MVP |
| Jira | Atlassian REST API (free) | Phase 2 |
| Uploaded docs (PDF/PPT/DOCX) | Local parser | MVP |
| Confluence | Atlassian API | Deferred |

**All data source APIs are free.** Only ongoing cost is LLM API tokens (Claude = paid per token, Gemini = generous free tier).

---

## LLM Wiki Design (FULLY DESIGNED ✓)

**Reference**: Karpathy's 3-layer LLM Wiki pattern (April 2026 gist) + OpenClaw Memory-Wiki + RAPTOR for scaling.

### Core Idea
Instead of vector search over raw docs, the LLM **compiles** raw sources into structured wiki articles offline. Queries run against the compiled wiki — cleaner, more reliable, no chunking artifacts.

### Three Layers
```
raw/          ← immutable uploaded files (PDF, PPT, DOCX) — never modified
wiki/         ← LLM-compiled Markdown articles (one per topic/doc/section)
wiki_schema   ← config: editorial rules, pinned articles, sensitive topics
```

### Wiki Article Format
```markdown
# Project X Technical Spec
Summary: 2-sentence distillation.
Topics: project-x, architecture, technical
Key Facts:
- Deadline: Q3 2026
- Lead: Rohan
Body: (distilled content from source)
Backlinks: [[mobile-app-overview]], [[team-structure]]
Source: project_x_spec.pdf | Updated: 2026-06-15
```

### Scaling — RAPTOR Recursive Tree
For large doc sets where wiki is too big for context:
```
Level 1: Individual doc → wiki article(s)
Level 2: LLM clusters related articles → cluster summary articles
Level 3: Meta-clusters (if needed)
Query time: match at highest level → drill down to specific articles
```
Inspired by OpenClaw's "Dreaming" background consolidation system.

### Query-Time Context Injection
- BM25/FTS search wiki index → find relevant articles
- If total wiki ≤ token budget (~20k tokens): inject all articles directly
- If too large: inject top-k matched + pinned "always include" articles
- Always inject: wiki schema + personal context notes

### CRUD Operations
- **Add**: Upload → parse → LLM compiles wiki article → save to `wiki/*.md` → index in DB
- **Update**: Re-upload → LLM diffs old article vs new source → rewrite → reindex
- **Delete**: Mark `[DELETED]` → background job removes backlinks in referencing articles → reindex

### Cost Optimization
Wiki schema + pinned articles injected at start of every request → use **Anthropic prompt caching** → ~10x cost reduction on the static portions.

---

## Still To Design

These topics were queued but not yet discussed:

### 2. RAG (Communications Data)
- Chunking strategy for emails, Slack messages, Jira issues
- Embedding model choice
- Retrieval strategy (semantic search, hybrid BM25 + vector)
- Context assembly — how much to include per query
- Real-time ingestion via webhooks vs. polling

### 3. Tools (Function Calling)
- Tool definitions following Hermes/Claude/Gemini format
- Approval flow for write operations
- Action registry design
- Error handling and rollback

### 4. Session Management
- Conversation history storage
- Context window management (when history gets too long)
- Multi-session support
- How "memory" works across sessions (what the agent remembers between conversations)

---

## Open Design Questions

1. **Tone personalization**: How do we capture the CXO's voice? Options: onboarding questionnaire, upload past sent emails for analysis, iterative learning from approvals.
2. **Delegation tracking**: How does the agent know what the CXO has asked people to do? Track promises in email/Slack, or explicit "add to delegation tracker" command?
3. **Sensitive topic handling**: Board matters, M&A, HR — need explicit exclusion rules in wiki schema, never auto-reply on these.
4. **Mobile**: PWA from the web app is the path of least resistance before a native app.
5. **Entity resolution**: Same person appears in Slack, Jira, and email — need a `people` table that maps identities across systems.

---

## MVP Phasing

### Phase 1 — Personal Intelligence Layer
- Microsoft Graph integration (emails + calendar)
- Slack integration (read + basic write)
- Uploaded doc ingestion → LLM wiki compilation
- Cross-source query (wiki + RAG over emails/Slack)
- Morning briefing (on-demand first, then scheduled)
- Basic web UI: chat + dashboard + doc upload

### Phase 2 — Action Layer
- Email draft + approve flow
- Meeting prep briefs (auto-generated before calendar events)
- Low-risk auto actions: create calendar invite, add meeting link
- Jira integration (read)
- Action log UI

### Phase 3 — Intelligence + Proactivity
- Proactive dashboards (project health, delegation tracker)
- Tone learning from approval patterns
- Personal context editor (relationship graph, private notes)
- Slack bot (@mention interface)
- Email loop-in (BCC mechanic)

---

## References
- [Karpathy LLM Wiki gist](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)
- [RAPTOR paper (arXiv)](https://arxiv.org/pdf/2401.18059)
- [OpenClaw framework](https://www.clawbot.blog/blog/what-is-openclaw-the-ai-agent-framework-explained/)
- [OpenClaw Memory-Wiki guide](https://blink.new/blog/openclaw-memory-wiki-persistent-knowledge-guide-2026)
- [nashsu/llm_wiki on GitHub](https://github.com/nashsu/llm_wiki)
- [Hermes — Nous Research](https://huggingface.co/NousResearch) (reference for tool-calling format and prompt structure)
