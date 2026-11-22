"""Stage 4: Legal Knowledge Base & Hybrid RAG Retriever.

Combines dense semantic search over `BAAI/bge-m3` embeddings stored in PostgreSQL
`pgvector` (HNSW cosine index) with Romanian/English lexical full-text search
(`ts_rank_cd` over stored `search_vector` GIN index), merged via Reciprocal Rank
Fusion (RRF).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from functools import lru_cache
from typing import Any

import psycopg
from pydantic import BaseModel, Field

from app.core.config import settings

logger = logging.getLogger("clauzaguard.rag_retriever")

_TOKEN_RE = re.compile(r"[a-zA-ZăâîșțĂÂÎȘȚ0-9]{3,}")
_STOPWORDS = frozenset(
    {
        # Romanian
        "sau",
        "dar",
        "din",
        "pentru",
        "este",
        "sunt",
        "către",
        "catre",
        "între",
        "intre",
        "prin",
        "care",
        "acest",
        "acesta",
        "aceasta",
        "aceste",
        "dacă",
        "daca",
        "că",
        "în",
        "la",
        "cu",
        "de",
        "pe",
        "al",
        "ale",
        "cel",
        "cea",
        "cei",
        "cele",
        "poate",
        "fi",
        "fost",
        "ori",
        "după",
        "dupa",
        "până",
        "pana",
        # English
        "the",
        "and",
        "for",
        "that",
        "with",
        "this",
        "from",
        "are",
        "was",
        "were",
        "may",
        "can",
        "any",
        "not",
        "your",
        "our",
        "will",
        "shall",
        "have",
        "has",
    }
)


class RetrievedStatute(BaseModel):
    """Single legal statute article returned by Hybrid RAG retrieval."""

    id: str
    statute_code: str
    statute_title: str
    jurisdiction: str
    article_number: str
    contract_scope: list[str]
    language: str
    content: str
    rrf_score: float
    vector_similarity: float | None = None
    fts_rank: float | None = None


class RAGRetrievalResult(BaseModel):
    """Structured output of Stage 4 hybrid legal retrieval with latency metrics."""

    query: str
    contract_type: str | None = None
    results: list[RetrievedStatute] = Field(default_factory=list)
    latency_ms: float
    embedding_ms: float
    db_ms: float


def format_pgvector(vec: list[float]) -> str:
    """Format a float vector as a pgvector literal string '[v1,v2,...]'."""
    return "[" + ",".join(f"{val:.6f}" for val in vec) + "]"


def build_or_tsquery(text: str, max_terms: int = 16) -> str:
    """Build a safe PostgreSQL OR tsquery string from a raw contract clause."""
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in _TOKEN_RE.findall(text.lower()):
        if raw in _STOPWORDS or raw in seen:
            continue
        seen.add(raw)
        tokens.append(raw)
        if len(tokens) >= max_terms:
            break
    return " | ".join(tokens)


class BgeM3Embedder:
    """Thread-safe singleton wrapper around BAAI/bge-m3 (1024-d multilingual embeddings)."""

    _lock = threading.Lock()
    _model: Any = None

    @classmethod
    def get_model(cls) -> Any:
        if cls._model is None:
            with cls._lock:
                if cls._model is None:
                    import torch
                    from sentence_transformers import SentenceTransformer

                    model_name = settings.embedding_model_name
                    logger.info("Loading embedding model '%s'...", model_name)
                    model = SentenceTransformer(model_name, device="cpu")
                    model.max_seq_length = settings.embedding_max_length
                    # Ensure inference-mode eval for low CPU latency
                    model.eval()
                    if hasattr(torch, "set_num_threads"):
                        torch.set_num_threads(max(1, min(8, torch.get_num_threads())))
                    cls._model = model
                    logger.info("Embedding model '%s' loaded successfully.", model_name)
        return cls._model

    @classmethod
    @lru_cache(maxsize=512)
    def encode_query_cached(cls, query_text: str) -> tuple[float, ...]:
        import torch

        model = cls.get_model()
        with torch.inference_mode():
            vec = model.encode(
                query_text,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        return tuple(float(x) for x in vec.tolist())

    @classmethod
    def encode_query(cls, query_text: str) -> list[float]:
        return list(cls.encode_query_cached(query_text.strip()))

    @classmethod
    def encode_batch(cls, texts: list[str], batch_size: int = 16) -> list[list[float]]:
        import torch

        model = cls.get_model()
        with torch.inference_mode():
            matrix = model.encode(
                texts,
                batch_size=batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        return [[float(x) for x in row] for row in matrix.tolist()]


class LegalRAGRetriever:
    """Hybrid pgvector (HNSW cosine) + PostgreSQL FTS (GIN) retriever merged via RRF."""

    def __init__(self, rrf_k: int = 60, vector_weight: float = 1.0, fts_weight: float = 0.8) -> None:
        self.rrf_k = rrf_k
        self.vector_weight = vector_weight
        self.fts_weight = fts_weight
        self._conn_lock = threading.Lock()
        self._conn: psycopg.Connection[Any] | None = None

    def _get_connection(self) -> psycopg.Connection[Any]:
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(
                settings.psycopg_dsn,
                autocommit=True,
                connect_timeout=5,
            )
        return self._conn

    def warmup(self) -> None:
        """Warm up embedding model (including oneDNN CPU kernels) and DB connection."""
        BgeM3Embedder.encode_query("clauza contract")
        with self._conn_lock:
            conn = self._get_connection()
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")

    def retrieve(
        self,
        clause_text: str,
        *,
        contract_type: str | None = None,
        top_k: int = 3,
        candidate_k: int = 12,
    ) -> RAGRetrievalResult:
        """Retrieve top_k matching statutory articles for a contract clause."""
        total_start = time.perf_counter()
        normalized_query = clause_text.strip()
        if not normalized_query:
            return RAGRetrievalResult(
                query="",
                contract_type=contract_type,
                results=[],
                latency_ms=0.0,
                embedding_ms=0.0,
                db_ms=0.0,
            )

        scope_filter = contract_type.upper() if contract_type and contract_type != "OTHER" else None

        embed_start = time.perf_counter()
        query_vec = BgeM3Embedder.encode_query(normalized_query)
        vec_literal = format_pgvector(query_vec)
        embedding_ms = round((time.perf_counter() - embed_start) * 1000, 2)

        ts_query = build_or_tsquery(normalized_query)

        db_start = time.perf_counter()
        vec_rows, fts_rows = self._query_postgres(
            vec_literal=vec_literal,
            ts_query=ts_query,
            scope_filter=scope_filter,
            candidate_k=max(candidate_k, top_k * 3),
        )
        db_ms = round((time.perf_counter() - db_start) * 1000, 2)

        merged = self._reciprocal_rank_fusion(
            vec_rows=vec_rows,
            fts_rows=fts_rows,
            scope_filter=scope_filter,
            top_k=top_k,
        )

        total_ms = round((time.perf_counter() - total_start) * 1000, 2)
        return RAGRetrievalResult(
            query=normalized_query,
            contract_type=contract_type,
            results=merged,
            latency_ms=total_ms,
            embedding_ms=embedding_ms,
            db_ms=db_ms,
        )

    def retrieve_batch(
        self,
        clauses: list[str],
        *,
        contract_type: str | None = None,
        top_k: int = 3,
        candidate_k: int = 12,
    ) -> list[RAGRetrievalResult]:
        """Batch-embed multiple flagged clauses in one forward pass and run hybrid DB search."""
        if not clauses:
            return []

        scope_filter = contract_type.upper() if contract_type and contract_type != "OTHER" else None
        normalized = [c.strip() for c in clauses]

        embed_start = time.perf_counter()
        vectors = BgeM3Embedder.encode_batch(normalized, batch_size=16)
        embed_total_ms = (time.perf_counter() - embed_start) * 1000
        per_item_embed_ms = round(embed_total_ms / len(normalized), 2)

        results: list[RAGRetrievalResult] = []
        for query_text, vec in zip(normalized, vectors, strict=True):
            if not query_text:
                results.append(
                    RAGRetrievalResult(
                        query="",
                        contract_type=contract_type,
                        results=[],
                        latency_ms=0.0,
                        embedding_ms=0.0,
                        db_ms=0.0,
                    )
                )
                continue

            db_start = time.perf_counter()
            vec_rows, fts_rows = self._query_postgres(
                vec_literal=format_pgvector(vec),
                ts_query=build_or_tsquery(query_text),
                scope_filter=scope_filter,
                candidate_k=max(candidate_k, top_k * 3),
            )
            db_ms = round((time.perf_counter() - db_start) * 1000, 2)
            merged = self._reciprocal_rank_fusion(
                vec_rows=vec_rows,
                fts_rows=fts_rows,
                scope_filter=scope_filter,
                top_k=top_k,
            )
            results.append(
                RAGRetrievalResult(
                    query=query_text,
                    contract_type=contract_type,
                    results=merged,
                    latency_ms=round(per_item_embed_ms + db_ms, 2),
                    embedding_ms=per_item_embed_ms,
                    db_ms=db_ms,
                )
            )
        return results

    def _query_postgres(
        self,
        *,
        vec_literal: str,
        ts_query: str,
        scope_filter: str | None,
        candidate_k: int,
    ) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
        vec_sql = """
            SELECT
                id,
                "statuteCode",
                "statuteTitle",
                jurisdiction,
                "articleNumber",
                "contractScope",
                language,
                content,
                1.0 - (embedding <=> %s::vector) AS cosine_similarity
            FROM "LegalStatuteChunk"
            WHERE (%s::text IS NULL OR %s = ANY("contractScope") OR 'ALL' = ANY("contractScope"))
            ORDER BY embedding <=> %s::vector ASC
            LIMIT %s;
        """

        fts_sql = """
            WITH q AS (
                SELECT
                    to_tsquery('romanian', %s) AS ro_q,
                    to_tsquery('english', %s) AS en_q
            )
            SELECT
                c.id,
                c."statuteCode",
                c."statuteTitle",
                c.jurisdiction,
                c."articleNumber",
                c."contractScope",
                c.language,
                c.content,
                GREATEST(
                    ts_rank_cd(c.search_vector, q.ro_q),
                    ts_rank_cd(
                        to_tsvector(
                            'english',
                            coalesce(c."statuteTitle", '') || ' '
                            || coalesce(c."articleNumber", '') || ' '
                            || coalesce(c.content, '')
                        ),
                        q.en_q
                    )
                ) AS fts_rank
            FROM "LegalStatuteChunk" c, q
            WHERE (%s::text IS NULL OR %s = ANY(c."contractScope") OR 'ALL' = ANY(c."contractScope"))
              AND (
                  c.search_vector @@ q.ro_q
                  OR to_tsvector(
                      'english',
                      coalesce(c."statuteTitle", '') || ' '
                      || coalesce(c."articleNumber", '') || ' '
                      || coalesce(c.content, '')
                  ) @@ q.en_q
              )
            ORDER BY fts_rank DESC
            LIMIT %s;
        """

        with self._conn_lock:
            for attempt in range(2):
                try:
                    conn = self._get_connection()
                    with conn.cursor() as cur:
                        cur.execute(
                            vec_sql,
                            (vec_literal, scope_filter, scope_filter, vec_literal, candidate_k),
                        )
                        vec_rows = cur.fetchall()

                        fts_rows: list[tuple[Any, ...]] = []
                        if ts_query:
                            cur.execute(
                                fts_sql,
                                (ts_query, ts_query, scope_filter, scope_filter, candidate_k),
                            )
                            fts_rows = cur.fetchall()
                        return vec_rows, fts_rows
                except psycopg.OperationalError:
                    self._conn = None
                    if attempt == 1:
                        raise
        return [], []

    def _reciprocal_rank_fusion(
        self,
        *,
        vec_rows: list[tuple[Any, ...]],
        fts_rows: list[tuple[Any, ...]],
        scope_filter: str | None,
        top_k: int,
    ) -> list[RetrievedStatute]:
        records: dict[str, dict[str, Any]] = {}

        for rank, row in enumerate(vec_rows, start=1):
            doc_id = row[0]
            records[doc_id] = {
                "id": doc_id,
                "statute_code": row[1],
                "statute_title": row[2],
                "jurisdiction": row[3],
                "article_number": row[4],
                "contract_scope": list(row[5] or []),
                "language": row[6],
                "content": row[7],
                "vector_similarity": round(float(row[8]), 4),
                "fts_rank": None,
                "rrf_score": self.vector_weight / (self.rrf_k + rank),
            }

        for rank, row in enumerate(fts_rows, start=1):
            doc_id = row[0]
            fts_contrib = self.fts_weight / (self.rrf_k + rank)
            if doc_id in records:
                records[doc_id]["fts_rank"] = round(float(row[8]), 4)
                records[doc_id]["rrf_score"] += fts_contrib
            else:
                records[doc_id] = {
                    "id": doc_id,
                    "statute_code": row[1],
                    "statute_title": row[2],
                    "jurisdiction": row[3],
                    "article_number": row[4],
                    "contract_scope": list(row[5] or []),
                    "language": row[6],
                    "content": row[7],
                    "vector_similarity": None,
                    "fts_rank": round(float(row[8]), 4),
                    "rrf_score": fts_contrib,
                }

        # Slight specificity bonus when a statute explicitly targets the requested contract_type
        if scope_filter:
            for item in records.values():
                if scope_filter in item["contract_scope"]:
                    item["rrf_score"] *= 1.08

        sorted_candidates = sorted(
            records.values(), key=lambda x: x["rrf_score"], reverse=True
        )

        # Cross-statute diversity: prevent a single statute from saturating all top_k slots
        # when complementary consumer-protection statutes also rank strongly.
        max_per_statute = max(1, top_k - 1) if top_k >= 3 else top_k
        selected: list[dict[str, Any]] = []
        overflow: list[dict[str, Any]] = []
        statute_counts: dict[str, int] = {}

        for item in sorted_candidates:
            code = item["statute_code"]
            if statute_counts.get(code, 0) < max_per_statute:
                selected.append(item)
                statute_counts[code] = statute_counts.get(code, 0) + 1
                if len(selected) == top_k:
                    break
            else:
                overflow.append(item)

        if len(selected) < top_k:
            selected.extend(overflow[: top_k - len(selected)])

        return [
            RetrievedStatute(
                **{**item, "rrf_score": round(float(item["rrf_score"]), 6)}
            )
            for item in selected
        ]


rag_retriever = LegalRAGRetriever()
