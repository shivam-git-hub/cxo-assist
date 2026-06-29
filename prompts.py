COMPILE_ARTICLE = """You are a knowledge base compiler. Given a source document, extract and structure its content into a wiki article.

Document filename: {filename}
Document text:
{text}

Respond with a JSON object and nothing else:
{{
  "title": "concise article title (no ID prefix)",
  "summary": "exactly 2 sentences summarising the document",
  "topics": "comma-separated topic tags, lowercase and hyphenated",
  "key_facts": "newline-separated bullet points each starting with -",
  "body": "distilled markdown content from the source, preserving all important details"
}}"""


CONSOLIDATE = """You are maintaining a wiki knowledge base. Below are the metadata entries for all current top-level wiki articles.
Identify groups of closely related articles and propose cluster nodes to group them.

Top-level articles:
{metadata}

Rules:
- Only group articles that are clearly related in topic or domain.
- It is fine to leave unrelated articles ungrouped — they stay at the top level.
- Each cluster must have at least 2 children.
- Do not create nested clusters — only one level of grouping per pass.

Respond with a JSON array and nothing else. Each element represents one proposed cluster:
[
  {{
    "title": "Cluster title",
    "summary": "Exactly 2 sentences describing what this cluster covers.",
    "topics": "comma-separated topic tags",
    "body": "Synthesised markdown overview of all the children in this cluster.",
    "children": [list of integer IDs to include in this cluster]
  }}
]

If no meaningful clusters exist, respond with an empty array: []"""


UPDATE_ARTICLE = """You are updating a wiki article with new source content.

Existing article:
{old_article}

New source text:
{new_text}

Respond with a JSON object and nothing else containing the updated fields:
{{
  "title": "updated title",
  "summary": "updated 2-sentence summary",
  "topics": "updated comma-separated topics",
  "key_facts": "updated bullet points",
  "body": "updated distilled body content"
}}"""


REGEN_CLUSTER = """You are regenerating a wiki cluster node after its children changed.

Cluster title: {title}
Updated children metadata:
{children_metadata}

Respond with a JSON object and nothing else:
{{
  "summary": "updated 2-sentence summary of what this cluster covers",
  "topics": "updated comma-separated topics",
  "body": "updated synthesised markdown overview of the children"
}}"""
