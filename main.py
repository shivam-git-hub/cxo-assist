from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

import wiki as wiki_module
from db import get_all, init_db
from llm import call_llm, extract_json

RAW_DIR = Path("raw")
STATIC_DIR = Path("static")

app = FastAPI(title="CXO Assist — Wiki API")


@app.on_event("startup")
def startup():
    RAW_DIR.mkdir(exist_ok=True)
    Path("wiki").mkdir(exist_ok=True)
    STATIC_DIR.mkdir(exist_ok=True)
    init_db()


# ---------------------------------------------------------------------------
# Frontend
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def serve_frontend():
    return FileResponse(STATIC_DIR / "index.html")


# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------

@app.post("/ingest", summary="Upload a document and compile it into the wiki")
async def ingest(file: UploadFile = File(...)):
    dest = RAW_DIR / file.filename
    dest.write_bytes(await file.read())
    try:
        wiki_id = wiki_module.ingest(str(dest))
    except NotImplementedError:
        raise HTTPException(
            status_code=501,
            detail="LLM not configured — implement call_llm() in llm.py to enable this feature.",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "formatted_id": str(wiki_id).zfill(4)}


@app.put("/ingest/{wiki_id}", summary="Re-ingest a document to update an existing wiki article")
async def reingest(wiki_id: int, file: UploadFile = File(...)):
    dest = RAW_DIR / file.filename
    dest.write_bytes(await file.read())
    try:
        wiki_module.update(wiki_id, str(dest))
    except NotImplementedError:
        raise HTTPException(
            status_code=501,
            detail="LLM not configured — implement call_llm() in llm.py to enable this feature.",
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "formatted_id": str(wiki_id).zfill(4), "status": "updated"}


# ---------------------------------------------------------------------------
# Wiki list
# ---------------------------------------------------------------------------

@app.get("/wikis", summary="List all non-deleted wiki articles")
def list_wikis():
    return get_all()


# ---------------------------------------------------------------------------
# Wiki read
# ---------------------------------------------------------------------------

@app.get("/wiki/context", summary="Get top-level metadata context")
def get_context():
    return PlainTextResponse(wiki_module.get_top_level_context())


@app.get("/wiki/{wiki_id}", summary="Load a wiki article (raw markdown)")
def load(wiki_id: int):
    content = wiki_module.load_wiki(wiki_id)
    if content.startswith("Error:"):
        raise HTTPException(status_code=404, detail=content)
    return PlainTextResponse(content)


# ---------------------------------------------------------------------------
# Wiki write (no LLM)
# ---------------------------------------------------------------------------

class ContentBody(BaseModel):
    content: str


class WikiCreate(BaseModel):
    title: str
    summary: str = ""
    topics: str = ""
    key_facts: str = ""
    source: str = "manual"
    body: str = ""


@app.put("/wiki/{wiki_id}/content", summary="Update wiki markdown content directly")
def update_content(wiki_id: int, body: ContentBody):
    try:
        wiki_module.update_content(wiki_id, body.content)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "status": "updated"}


@app.post("/wiki", summary="Create a wiki article directly (no LLM)")
def create_wiki(body: WikiCreate):
    try:
        wiki_id = wiki_module.create_article(
            title=body.title,
            summary=body.summary,
            topics=body.topics,
            key_facts=body.key_facts,
            source=body.source,
            body=body.body,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "formatted_id": str(wiki_id).zfill(4)}


# ---------------------------------------------------------------------------
# Ingest text preview (LLM)
# ---------------------------------------------------------------------------

class TextIngest(BaseModel):
    text: str
    filename: str = "pasted_text.txt"


@app.post("/ingest/text", summary="Process plain text via LLM and return wiki markdown")
def ingest_text(body: TextIngest):
    import prompts
    prompt = prompts.COMPILE_ARTICLE.format(filename=body.filename, text=body.text)
    try:
        raw = call_llm(prompt)
        fields = extract_json(raw)
    except NotImplementedError:
        raise HTTPException(
            status_code=501,
            detail="LLM not configured — implement call_llm() in llm.py to enable this feature.",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    today = datetime.now().strftime("%Y-%m-%d")
    md = "\n".join([
        "# XXXX — " + fields.get("title", "Untitled"),
        "",
        "Summary: " + fields.get("summary", ""),
        "Topics: " + fields.get("topics", ""),
        "Key Facts:",
        fields.get("key_facts", ""),
        f"Source: {body.filename} | Updated: {today}",
        "",
        "---",
        "",
        fields.get("body", ""),
    ])
    return PlainTextResponse(md)


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    message: str


@app.post("/chat", summary="Chat with the wiki agent")
def chat(body: ChatMessage):
    context = wiki_module.get_top_level_context()
    prompt = (
        "You are CXO Assist, a knowledge management agent.\n"
        "You have access to the following wiki articles:\n\n"
        f"{context}\n\n"
        "Answer the user's question using the wiki knowledge. "
        "If you need to read a specific article in full, say 'load_wiki(<id>)' and the tool will be called.\n\n"
        f"User: {body.message}"
    )
    try:
        response = call_llm(prompt)
        return {"response": response, "error": False}
    except NotImplementedError:
        return {
            "response": (
                "LLM is not configured yet.\n\n"
                "To enable chat, implement `call_llm()` in `llm.py`. "
                "The function receives a prompt string and should return the model's response as a string.\n\n"
                "Until then, use the Knowledge Base tab to browse and search wiki articles directly."
            ),
            "error": True,
        }
    except Exception as e:
        return {"response": f"Error: {str(e)}", "error": True}


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------

@app.delete("/wiki/{wiki_id}", summary="Delete a wiki article and propagate up the tree")
def delete(wiki_id: int):
    try:
        wiki_module.delete(wiki_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "status": "deleted"}
