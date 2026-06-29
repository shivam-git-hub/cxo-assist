from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse

import wiki as wiki_module
from db import init_db

RAW_DIR = Path("raw")

app = FastAPI(title="CXO Assist — Wiki API")


@app.on_event("startup")
def startup():
    RAW_DIR.mkdir(exist_ok=True)
    Path("wiki").mkdir(exist_ok=True)
    init_db()


# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------

@app.post("/ingest", summary="Upload a document and compile it into the wiki")
async def ingest(file: UploadFile = File(...)):
    dest = RAW_DIR / file.filename
    dest.write_bytes(await file.read())
    try:
        wiki_id = wiki_module.ingest(str(dest))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "formatted_id": str(wiki_id).zfill(4)}


@app.put("/ingest/{wiki_id}", summary="Re-ingest a document to update an existing wiki article")
async def reingest(wiki_id: int, file: UploadFile = File(...)):
    dest = RAW_DIR / file.filename
    dest.write_bytes(await file.read())
    try:
        wiki_module.update(wiki_id, str(dest))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"id": wiki_id, "formatted_id": str(wiki_id).zfill(4), "status": "updated"}


# ---------------------------------------------------------------------------
# Wiki read
# ---------------------------------------------------------------------------

@app.get("/wiki/context", summary="Get top-level metadata context (sent to LLM at query start)")
def get_context():
    return PlainTextResponse(wiki_module.get_top_level_context())


@app.get("/wiki/{wiki_id}", summary="Load a wiki article (the load_wiki tool)")
def load(wiki_id: int):
    content = wiki_module.load_wiki(wiki_id)
    if content.startswith("Error:"):
        raise HTTPException(status_code=404, detail=content)
    return PlainTextResponse(content)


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
