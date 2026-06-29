from datetime import datetime
from pathlib import Path

import prompts
from db import (
    get_children,
    get_parent_id,
    get_top_level,
    get_wiki,
    has_live_children,
    insert_wiki,
    mark_deleted,
    mark_stale,
    set_parent,
    update_wiki,
)
from llm import call_llm, extract_json
from parsers import parse_file

WIKI_DIR = Path("wiki")
RAW_DIR = Path("raw")
METADATA_LIMIT = 16000


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _fmt_id(wiki_id: int) -> str:
    return str(wiki_id).zfill(4)


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _metadata_block(node: dict) -> str:
    """Single-node metadata block (no body). Used in index and cluster children sections."""
    lines = [f"# {_fmt_id(node['id'])} — {node['title']}"]
    if node.get("summary"):
        lines.append(f"Summary: {node['summary']}")
    if node.get("topics"):
        lines.append(f"Topics: {node['topics']}")
    if node.get("key_facts"):
        lines.append(f"Key Facts:\n{node['key_facts']}")
    lines.append(f"Source: {node['source']} | Updated: {node['updated_at']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# File writers
# ---------------------------------------------------------------------------

def _write_leaf(wiki_id: int, fields: dict):
    """Write a leaf node markdown file."""
    fid = _fmt_id(wiki_id)
    content = "\n".join([
        f"# {fid} — {fields['title']}",
        "",
        f"Summary: {fields['summary']}",
        f"Topics: {fields['topics']}",
        "Key Facts:",
        fields.get("key_facts", ""),
        f"Source: {fields['source']} | Updated: {_today()}",
        "",
        "---",
        "",
        fields.get("body", ""),
    ])
    WIKI_DIR.mkdir(exist_ok=True)
    (WIKI_DIR / f"{fid}.md").write_text(content)


def _write_cluster(wiki_id: int, fields: dict, children: list[dict]):
    """Write a cluster node markdown file with embedded children metadata."""
    fid = _fmt_id(wiki_id)
    children_meta = "\n\n".join(_metadata_block(c) for c in children)
    content = "\n".join([
        f"# {fid} — {fields['title']}",
        "",
        f"Summary: {fields['summary']}",
        f"Topics: {fields['topics']}",
        f"Source: (generated) | Updated: {_today()}",
        "",
        "---",
        "",
        fields.get("body", ""),
        "",
        "---",
        "",
        "## Children",
        "",
        children_meta,
    ])
    WIKI_DIR.mkdir(exist_ok=True)
    (WIKI_DIR / f"{fid}.md").write_text(content)


# ---------------------------------------------------------------------------
# Public tools (exposed to the LLM at query time)
# ---------------------------------------------------------------------------

def load_wiki(wiki_id: int) -> str:
    """
    Tool: return full content of wiki/<id>.md.
    Cluster nodes include a synthesised summary and children metadata in their body.
    Leaf nodes include the full distilled article content.
    """
    node = get_wiki(wiki_id)
    if not node:
        return f"Error: wiki article {_fmt_id(wiki_id)} not found."
    path = WIKI_DIR / f"{_fmt_id(wiki_id)}.md"
    if not path.exists():
        return f"Error: wiki file for {_fmt_id(wiki_id)} not found on disk."
    return path.read_text()


def get_top_level_context() -> str:
    """
    Returns concatenated metadata of all top-level nodes.
    This is the initial context sent to the LLM before any tool calls.
    """
    nodes = get_top_level()
    if not nodes:
        return "(No wiki articles yet.)"
    return "\n\n".join(_metadata_block(n) for n in nodes)


# ---------------------------------------------------------------------------
# Ingest pipeline
# ---------------------------------------------------------------------------

def ingest(raw_filepath: str) -> int:
    """
    Compile and index a file already saved in raw/.
    Returns the new wiki article ID.
    """
    path = Path(raw_filepath)
    filename = path.name

    text = parse_file(str(path))

    prompt = prompts.COMPILE_ARTICLE.format(filename=filename, text=text)
    fields = extract_json(call_llm(prompt))
    fields["source"] = filename

    wiki_id = insert_wiki(
        title=fields["title"],
        summary=fields["summary"],
        topics=fields["topics"],
        key_facts=fields.get("key_facts", ""),
        source=filename,
    )

    _write_leaf(wiki_id, fields)
    _maybe_consolidate()

    return wiki_id


# ---------------------------------------------------------------------------
# Consolidation (tree building)
# ---------------------------------------------------------------------------

def _maybe_consolidate():
    """Trigger a consolidation pass if top-level metadata exceeds the char limit."""
    if len(get_top_level_context()) > METADATA_LIMIT:
        _run_consolidation()


def _run_consolidation():
    """
    Ask LLM to group top-level nodes into clusters.
    Runs repeatedly until top-level metadata fits under METADATA_LIMIT
    or no further grouping is possible.
    """
    while True:
        nodes = get_top_level()
        context = "\n\n".join(_metadata_block(n) for n in nodes)

        if len(context) <= METADATA_LIMIT or len(nodes) <= 1:
            break

        clusters = extract_json(call_llm(prompts.CONSOLIDATE.format(metadata=context)))

        if not clusters:
            break  # LLM found no meaningful groupings

        for cluster in clusters:
            child_ids: list[int] = cluster["children"]
            children = [get_wiki(cid) for cid in child_ids]
            children = [c for c in children if c]  # drop any missing
            if len(children) < 2:
                continue

            cluster_id = insert_wiki(
                title=cluster["title"],
                summary=cluster["summary"],
                topics=cluster["topics"],
                key_facts="",
                source="(generated)",
            )
            _write_cluster(cluster_id, cluster, children)

            for child in children:
                set_parent(child["id"], cluster_id)


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------

def update(wiki_id: int, new_filepath: str):
    """
    Re-ingest a document and update the wiki article and all ancestor nodes.
    new_filepath should already be saved in raw/.
    """
    node = get_wiki(wiki_id)
    if not node:
        raise ValueError(f"Wiki {_fmt_id(wiki_id)} not found.")

    old_path = WIKI_DIR / f"{_fmt_id(wiki_id)}.md"
    old_article = old_path.read_text() if old_path.exists() else ""

    new_text = parse_file(new_filepath)

    prompt = prompts.UPDATE_ARTICLE.format(old_article=old_article, new_text=new_text)
    fields = extract_json(call_llm(prompt))
    fields["source"] = node["source"]

    update_wiki(
        wiki_id,
        title=fields["title"],
        summary=fields["summary"],
        topics=fields["topics"],
        key_facts=fields.get("key_facts", ""),
        is_stale=0,
    )
    _write_leaf(wiki_id, fields)

    _propagate_stale_up(wiki_id)


def _propagate_stale_up(wiki_id: int):
    """Mark parent stale and regenerate it, then recurse to grandparent."""
    parent_id = get_parent_id(wiki_id)
    if parent_id is None:
        return
    parent = get_wiki(parent_id)
    if not parent:
        return

    mark_stale(parent_id)
    _regen_cluster(parent_id)
    _propagate_stale_up(parent_id)


def _regen_cluster(cluster_id: int):
    """Regenerate a cluster's summary, topics, body, and rewrite its file."""
    children = get_children(cluster_id)
    if not children:
        return

    cluster = get_wiki(cluster_id)
    children_meta = "\n\n".join(_metadata_block(c) for c in children)

    prompt = prompts.REGEN_CLUSTER.format(
        title=cluster["title"],
        children_metadata=children_meta,
    )
    fields = extract_json(call_llm(prompt))

    update_wiki(cluster_id, summary=fields["summary"], topics=fields["topics"], is_stale=0)

    # Refresh node from DB so file gets latest data
    updated = get_wiki(cluster_id)
    updated["body"] = fields["body"]
    _write_cluster(cluster_id, updated, children)


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------

def delete(wiki_id: int):
    """
    Delete a wiki article and propagate the change up the tree.
    - If all siblings are also gone, delete the parent cluster too.
    - If siblings remain, regenerate the parent cluster.
    """
    node = get_wiki(wiki_id)
    if not node:
        raise ValueError(f"Wiki {_fmt_id(wiki_id)} not found.")

    parent_id = node.get("parent_id")

    mark_deleted(wiki_id)
    _remove_file(wiki_id)

    if parent_id is not None:
        _propagate_delete_up(parent_id)


def _propagate_delete_up(parent_id: int):
    """After a child deletion, check the parent and handle cascades."""
    parent = get_wiki(parent_id)
    if not parent:
        return

    if not has_live_children(parent_id):
        # All children gone — delete this cluster too and continue upward
        grandparent_id = parent.get("parent_id")
        mark_deleted(parent_id)
        _remove_file(parent_id)
        if grandparent_id is not None:
            _propagate_delete_up(grandparent_id)
    else:
        # Siblings still exist — regenerate the cluster and mark ancestors stale
        _regen_cluster(parent_id)
        _propagate_stale_up(parent_id)


def _remove_file(wiki_id: int):
    path = WIKI_DIR / f"{_fmt_id(wiki_id)}.md"
    if path.exists():
        path.unlink()


# ---------------------------------------------------------------------------
# Direct create / update (no LLM)
# ---------------------------------------------------------------------------

def create_article(
    title: str,
    summary: str,
    topics: str,
    key_facts: str,
    source: str,
    body: str,
) -> int:
    """Create a wiki article directly without LLM processing."""
    wiki_id = insert_wiki(
        title=title,
        summary=summary,
        topics=topics,
        key_facts=key_facts,
        source=source,
    )
    _write_leaf(wiki_id, {
        "title": title,
        "summary": summary,
        "topics": topics,
        "key_facts": key_facts,
        "source": source,
        "body": body,
    })
    return wiki_id


def update_content(wiki_id: int, content: str):
    """Overwrite wiki file content directly and refresh updated_at."""
    node = get_wiki(wiki_id)
    if not node:
        raise ValueError(f"Wiki {_fmt_id(wiki_id)} not found.")
    path = WIKI_DIR / f"{_fmt_id(wiki_id)}.md"
    path.write_text(content)
    import re
    first_line = content.split("\n")[0] if content else ""
    m = re.search(r"#\s*\d+\s*[—\-]\s*(.+)", first_line)
    kwargs = {}
    if m:
        kwargs["title"] = m.group(1).strip()
    update_wiki(wiki_id, **kwargs)
