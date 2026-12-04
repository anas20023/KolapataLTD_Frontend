from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parents[3] / "knowledge"
DEFAULT_CACHE_PATH = Path(__file__).resolve().parents[3] / ".rag_cache" / "index.json"

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_\-/]*")
EXACT_IDENTIFIERS = (
    "gateway-edge",
    "payments-api",
    "ledger-service",
    "kyc-service",
    "fx-rates-service",
    "fx-rates-cache",
    "settlement-service",
    "notification-service",
    "DestinationRule",
    "VirtualService",
    "EnvoyFilter",
    "http1MaxPendingRequests",
    "maxConnections",
    "UO",
    "RL",
    "UH",
    "UT",
    "UC",
    "URX",
)


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _hash_vector(text: str, dim: int = 128) -> list[float]:
    vec = [0.0] * dim
    tokens = _tokenize(text)
    for tok in tokens:
        for i in range(len(tok) - 2 if len(tok) >= 3 else 1):
            gram = tok[i : i + 3] if len(tok) >= 3 else tok
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:2], "big") % dim
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    source_id: str
    title: str
    text: str
    content_hash: str
    vector: list[float]


class HybridKnowledgeIndex:
    """Deterministic hybrid BM25 + vector index over non-leaky SRE docs."""

    def __init__(
        self,
        knowledge_dir: Path | None = None,
        cache_path: Path | None = None,
        embed_fn: Any = None,
    ) -> None:
        self.knowledge_dir = knowledge_dir or DEFAULT_KNOWLEDGE_DIR
        self.cache_path = cache_path or DEFAULT_CACHE_PATH
        self._embed_fn = embed_fn
        self.chunks: list[KnowledgeChunk] = []
        self._df: dict[str, int] = {}
        self._avgdl: float = 1.0
        self.build_or_load()

    def build_or_load(self, force_rebuild: bool = False) -> list[KnowledgeChunk]:
        files = sorted(self.knowledge_dir.glob("*.md")) if self.knowledge_dir.exists() else []
        manifest_sig = hashlib.sha256(
            "|".join(f"{f.name}:{f.read_text(encoding='utf-8')}" for f in files).encode("utf-8")
        ).hexdigest()[:16]

        if not force_rebuild and self.cache_path.exists():
            try:
                cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if cached.get("manifest_sig") == manifest_sig:
                    self.chunks = [KnowledgeChunk(**c) for c in cached.get("chunks", [])]
                    self._rebuild_bm25_stats()
                    return self.chunks
            except (json.JSONDecodeError, TypeError, KeyError):
                pass

        chunks: list[KnowledgeChunk] = []
        for path in files:
            raw = path.read_text(encoding="utf-8")
            sections = re.split(r"(?=^##\s+)", raw, flags=re.MULTILINE)
            doc_title = path.stem
            for sec_idx, sec in enumerate(sections, start=1):
                body = sec.strip()
                if not body:
                    continue
                first_line = body.splitlines()[0].lstrip("# ").strip()
                chunk_id = f"KB-{path.stem}-{sec_idx:02d}"
                vec = self._compute_vector(body)
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=chunk_id,
                        source_id=path.name,
                        title=f"{doc_title}: {first_line}",
                        text=body,
                        content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest()[:12],
                        vector=vec,
                    )
                )

        self.chunks = chunks
        self._rebuild_bm25_stats()
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps({"manifest_sig": manifest_sig, "chunks": [asdict(c) for c in chunks]}, indent=2),
            encoding="utf-8",
        )
        return self.chunks

    def _compute_vector(self, text: str) -> list[float]:
        if self._embed_fn is not None:
            return list(self._embed_fn(text))
        return _hash_vector(text)

    def _rebuild_bm25_stats(self) -> None:
        df: dict[str, int] = {}
        total_len = 0
        for c in self.chunks:
            toks = _tokenize(f"{c.title} {c.text}")
            total_len += len(toks)
            for t in set(toks):
                df[t] = df.get(t, 0) + 1
        self._df = df
        self._avgdl = (total_len / len(self.chunks)) if self.chunks else 1.0

    def search_knowledge(self, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        if not self.chunks or not query.strip():
            return []
        k = max(1, min(int(top_k), 8))
        q_tokens = _tokenize(query)
        q_vec = self._compute_vector(query)
        n_docs = len(self.chunks)
        exact_hits_in_query = [eid for eid in EXACT_IDENTIFIERS if eid.lower() in query.lower()]

        scored: list[tuple[float, KnowledgeChunk]] = []
        for c in self.chunks:
            doc_toks = _tokenize(f"{c.title} {c.text}")
            tf: dict[str, int] = {}
            for t in doc_toks:
                tf[t] = tf.get(t, 0) + 1
            bm25 = 0.0
            for qt in q_tokens:
                if qt not in tf:
                    continue
                idf = math.log(1.0 + (n_docs - self._df.get(qt, 0) + 0.5) / (self._df.get(qt, 0) + 0.5))
                denom = tf[qt] + 1.5 * (1.0 - 0.75 + 0.75 * (len(doc_toks) / max(1.0, self._avgdl)))
                bm25 += idf * (tf[qt] * 2.5) / max(1e-6, denom)
            dense = max(0.0, _cosine(q_vec, c.vector))
            exact_bonus = 0.0
            for eid in exact_hits_in_query:
                if eid.lower() in c.text.lower() or eid.lower() in c.title.lower():
                    exact_bonus += 2.0
            # Penalize fx-rates-cache mismatch if user specifically asked about fx-rates-service
            if "fx-rates-service" in query.lower() and "fx-rates-cache" in c.text.lower() and "fx-rates-service" not in c.text.lower():
                exact_bonus -= 2.0
            score = round(0.55 * bm25 + 3.0 * dense + exact_bonus, 4)
            scored.append((score, c))

        scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
        return [
            {
                "chunk_id": c.chunk_id,
                "source_id": c.source_id,
                "title": c.title,
                "text": c.text[:1400],
                "score": sc,
                "content_hash": c.content_hash,
                "untrusted_data": True,
                "retrieval_mode": "gemini-embedding+bm25" if os.getenv("GEMINI_API_KEY") and self._embed_fn else "hybrid-bm25+local-vector",
            }
            for sc, c in scored[:k]
            if sc > 0
        ]
