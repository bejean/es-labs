from fastapi import FastAPI, HTTPException

app = FastAPI(
    title="ElasticStack NLP Lab — Semantic Search API (stub)",
    description="Endpoints stubs for the upcoming semantic-search family.",
    version="0.0.0",
)


@app.post("/api/nlp/semantic-search", tags=["semantic_search"])
async def semantic_search():
    raise HTTPException(status_code=501, detail="semantic-search not implemented yet")


@app.post("/api/nlp/rerank", tags=["semantic_search"])
async def rerank():
    raise HTTPException(status_code=501, detail="rerank not implemented yet")
