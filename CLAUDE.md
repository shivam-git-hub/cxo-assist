# CXO Assist — Project Notes

## What We're Building

An AI agent for CXOs and senior management. Personal intelligence layer: connects to Outlook, Slack, Jira, uploaded docs. Lets the CXO query across sources, draft responses, and take low-risk actions with a "Draft + Approve" model.

**Reference**: Full design in `BRAINSTORM.md`. Karpathy's LLM wiki pattern in `llmwiki.md`.

---

## Tech Stack

| Layer | Choice |
|---|---|
| Frontend | Plain HTML/CSS/JS — no build step, served by FastAPI |
| Backend | Python FastAPI |
| Database | SQLite3 (Python built-in) |
| LLM | `call_llm(query)` stub — implementation injected later |
| File parsing | PyMuPDF (PDF), python-pptx (PPTX), python-docx (DOCX) |
| File storage | Local filesystem (no S3 for now) |

---

## LLM Wiki — Architecture

### Three-Layer Model

```
raw/      ← immutable uploaded files (PDF, PPTX, DOCX). Never modified.
wiki/     ← LLM-compiled Markdown files. One file per wiki article (<id>.md).
wiki.db   ← SQLite index. Tracks tree structure, metadata, stale flags.
```

### Wiki Article Format

Each wiki article lives at `wiki/<id>.md`. IDs are 4-digit zero-padded integers (0001–9999).

**Leaf node** (compiled from a source document):
```markdown
# 0001 — Project X Technical Spec

Summary: Two sentences distilling the document.
Topics: project-x, architecture, technical
Key Facts:
- Deadline: Q3 2026
- Lead: Rohan
Source: project_x_spec.pdf | Updated: 2026-06-29

---

(Full distilled body content from source)
```

**Cluster node** (LLM-generated parent, created during consolidation):
```markdown
# 0050 — Project X Cluster

Summary: Covers all Project X documents — spec, architecture, and team structure.
Topics: project-x
Source: (generated) | Updated: 2026-06-29

---

(LLM-synthesized summary of all children)

---

## Children

# 0001 — Project X Technical Spec

Summary: Two sentences distilling the document.
Topics: project-x, architecture, technical
Key Facts:
- Deadline: Q3 2026
- Lead: Rohan
Source: project_x_spec.pdf | Updated: 2026-06-29

# 0002 — Project X Architecture Deep Dive

Summary: Covers the core system design choices and tradeoffs.
Topics: project-x, architecture
Key Facts:
- Pattern: microservices
- DB: PostgreSQL
Source: project_x_arch.pdf | Updated: 2026-06-29
```

Children metadata blocks are separated by `\n\n`. No children field in metadata — children's full metadata is embedded in the parent body so the LLM can see their IDs and drill down using `load_wiki`.

---

## SQLite Schema

```sql
CREATE TABLE wiki (
    id         INTEGER PRIMARY KEY,       -- 1 to 9999, displayed zero-padded
    parent_id  INTEGER REFERENCES wiki(id),  -- NULL = top-level node
    title      TEXT NOT NULL,
    summary    TEXT,
    topics     TEXT,                      -- comma-separated
    key_facts  TEXT,                      -- newline-separated key: value pairs
    source     TEXT,                      -- original filename or "(generated)"
    updated_at TEXT,
    is_stale   INTEGER DEFAULT 0,         -- 1 = children updated, regen needed
    is_deleted INTEGER DEFAULT 0
);
```

Top-level nodes: `parent_id IS NULL AND is_deleted = 0`.

---

## Metadata Format (sent to LLM as initial context)

Metadata is built from all top-level nodes only. Each article's metadata block is multiline, blocks separated by `\n\n`:

```
# 0050 — Project X Cluster

Summary: Covers all Project X documents — spec, architecture, and team structure.
Topics: project-x
Source: (generated) | Updated: 2026-06-29

# 0051 — Finance Reports Cluster

Summary: Q1–Q3 2026 financial reports and forecasts.
Topics: finance, reports
Source: (generated) | Updated: 2026-06-29

# 0010 — Team Structure

Summary: Maps team roles and reporting lines across all divisions.
Topics: org, people
Key Facts:
- CEO: Shivam
- CTO: Rohan
Source: team_structure.pdf | Updated: 2026-06-29
```

**Limit**: 16000 characters. If total metadata exceeds this, consolidation is triggered.

---

## RAPTOR-Style Tree

### How the Tree Grows

1. All newly ingested docs start as **top-level leaf nodes** (`parent_id = NULL`).
2. After every ingest, compute total char length of top-level metadata.
3. If length > 16000 chars → **consolidation pass**:
   - Send LLM the full top-level metadata.
   - LLM proposes groupings of related nodes.
   - For each group: create a new cluster node, write `wiki/<id>.md` with synthesized summary + children's metadata embedded in body, set `parent_id` on all children to the new cluster ID.
   - Repeat until top-level metadata fits under 16000 chars.
4. Top-level is always `parent_id IS NULL` nodes.

### Query-Time Flow

1. Build top-level metadata string and send to LLM as context.
2. LLM can call `load_wiki(id)` on any node.
   - Cluster node body contains: LLM-synthesized summary + full metadata of each child (so LLM can navigate deeper).
   - Leaf node body contains: full article content.
3. LLM drills down as deep as needed using repeated `load_wiki` calls.

---

## LLM Tool

Only one tool exposed to the agent at query time:

```python
def load_wiki(id: int) -> str:
    """
    Returns the full content of wiki/<id>.md.
    For cluster nodes: includes synthesized summary + children metadata.
    For leaf nodes: includes the full distilled article content.
    """
```

---

## Ingest Pipeline

```
upload file
  → save to raw/<filename>
  → parse to plain text (PyMuPDF / python-pptx / python-docx)
  → call_llm(parse_prompt) → structured fields: title, summary, topics, key_facts, body
  → assign new ID (next autoincrement, zero-padded)
  → write wiki/<id>.md
  → insert row into wiki table (parent_id = NULL initially)
  → compute top-level metadata length
  → if > 16000 chars → run consolidation pass
```

### Re-ingest (Update)

```
re-upload file
  → parse to plain text
  → call_llm(update_prompt, old_article, new_text) → updated article
  → overwrite wiki/<id>.md
  → update row in wiki table, set updated_at
  → mark parent is_stale = 1, propagate up the tree
  → call_llm recursively to regenerate stale parent nodes bottom-up
```

### Delete

```
mark wiki row is_deleted = 1
  → check parent: if all siblings are deleted → mark parent is_deleted = 1
  → propagate upward (recursive)
  → for any surviving parents: call_llm to regenerate their body
    (remove deleted child from summary and children metadata)
```

---

## LLM Stub

All LLM calls go through a single stub. Do not write actual API calls.

```python
def call_llm(query: str) -> str:
    """Stub — replace with real implementation."""
    raise NotImplementedError("call_llm not implemented")
```

---

## Key Design Decisions Log

| Decision | Choice | Reason |
|---|---|---|
| DB | SQLite3 | Zero-infra, built-in Python |
| No vector embeddings | LLM-based tree clustering | Simpler, no separate infra |
| Tree build trigger | After every ingest, if top-level metadata > 16000 chars | Deterministic, simple |
| Query tool | `load_wiki(id)` only | Cluster body embeds children metadata — no separate list tool needed |
| Children in parent body | Yes — full metadata blocks, `\n\n` delimited | LLM can navigate without extra tool calls |
| Stale parents | `is_stale` flag + eager recursive regen on update/delete | Keeps tree consistent after every change |
| Empty cluster cleanup | Recursive deletion upward if all children deleted | Agent re-evaluates surviving parents |
| Metadata limit | 16000 chars (configurable) | Fits comfortably in small context window |
| File storage | Local `raw/` directory | No S3 for MVP |
