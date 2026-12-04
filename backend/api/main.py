"""
FastAPI backend for LLM Peer Review.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.peer_review import router as peer_review_router

app = FastAPI(title="LLM Peer Review", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(peer_review_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "LLM Peer Review"}
