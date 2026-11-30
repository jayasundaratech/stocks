"""Bounded, persistent retrieval-augmented memory using OpenAI embeddings.

Only public gold headlines and condensed simulated-agent observations are stored.
No credentials, raw conversation transcripts, or account identifiers are indexed.
Embeddings are cached in the separate paper-state branch between GitHub jobs.
"""
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import urllib.request

DEFAULT_PATH = "paper-trading/memory.json"
EMBEDDING_MODEL = os.environ.get("OPENAI_EMBED_MODEL", "text-embedding-3-small")
EMBEDDING_DIMS = 128
MAX_DOCS = 80
MAX_DOC_LENGTH = 350
MAX_NEW_DOCS_PER_CYCLE = 4
MAX_EMBED_BATCHES_PER_DAY = max(0, min(24, int(os.environ.get("MAX_EMBED_BATCHES_PER_DAY", "8"))))
ROLE_QUERIES = {
    "Analyst": "XAUTUSDT gold macroeconomic inflation Fed interest rates dollar geopolitical headlines",
    "Market Finder": "XAUTUSDT gold trend market regime breakout consolidation bull bear price momentum",
    "Technical Reader": "XAUTUSDT scalping EMA RSI volatility candlestick support resistance stops",
    "Trader": "XAUTUSDT paper trade outcomes risk reward position sizing regime execution lessons",
}


def _today():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


def _timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _hash(kind, content):
    return hashlib.sha256((kind + "|" + content).encode("utf-8")).hexdigest()[:24]


def _lexical(query, text):
    words = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
    terms = set(re.findall(r"[a-z0-9]{3,}", text.lower()))
    return len(words & terms) / max(1, len(words))


def _cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    denom = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / denom if denom else 0.0


class Memory:
    def __init__(self, path=None):
        self.path = pathlib.Path(path or os.environ.get("PAPER_MEMORY_PATH", DEFAULT_PATH))
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw.get("schema") != 1:
                raise ValueError("Unsupported RAG memory schema")
            self.data = raw
        else:
            self.data = {"schema": 1, "documents": [], "query_vectors": {},
                         "embed_day": _today(), "embed_batches_today": 0,
                         "usage": {"embedding_tokens": 0, "embedding_requests": 0,
                                   "retrievals": 0, "embedding_errors": 0},
                         "news_cache": {"updated_at": None, "items": []}}
        if self.data.get("embed_day") != _today():
            self.data["embed_day"] = _today()
            self.data["embed_batches_today"] = 0
        self.data.setdefault("usage", {})
        self.data.setdefault("query_vectors", {})
        self.data.setdefault("documents", [])
        self.data.setdefault("news_cache", {"updated_at": None, "items": []})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def _embed(self, texts):
        if not texts:
            return []
        if self.data["embed_batches_today"] >= MAX_EMBED_BATCHES_PER_DAY:
            return None
        # Azure Claude Messages API does not provide text embeddings.\n        # Use a distinct optional embedding key; otherwise rely on local lexical retrieval.\n        key = os.environ.get("OPENAI_EMBEDDING_API_KEY")
        if not key:
            return None
        # Count every attempted request against the request cap, even failures.
        self.data["embed_batches_today"] += 1
        self.data["usage"]["embedding_requests"] = self.data["usage"].get("embedding_requests", 0) + 1
        payload = json.dumps({"model": EMBEDDING_MODEL, "input": texts,
                              "dimensions": EMBEDDING_DIMS}).encode("utf-8")
        req = urllib.request.Request("https://api.openai.com/v1/embeddings", data=payload,
                                     headers={"Authorization": "Bearer " + key,
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                body = json.loads(response.read().decode("utf-8"))
            vectors = sorted(body["data"], key=lambda x: x["index"])
            if len(vectors) != len(texts):
                raise ValueError("Embedding output count mismatch")
            result = [row["embedding"] for row in vectors]
            if any(len(v) != EMBEDDING_DIMS or not all(math.isfinite(x) for x in v) for v in result):
                raise ValueError("Invalid embeddings")
            self.data["usage"]["embedding_tokens"] = self.data["usage"].get("embedding_tokens", 0) + int(body.get("usage", {}).get("total_tokens", 0))
            return result
        except Exception:
            self.data["usage"]["embedding_errors"] = self.data["usage"].get("embedding_errors", 0) + 1
            return None  # Retrieval degrades to local lexical matching.

    def add(self, entries):
        """Ingest up to 4 unique, short chunks, with one batched embedding call."""
        existing = {x["id"] for x in self.data["documents"]}
        fresh = []
        for e in entries:
            kind = str(e.get("kind", "observation"))[:24]
            content = " ".join(str(e.get("text", "")).split())[:MAX_DOC_LENGTH]
            if not content:
                continue
            key = _hash(kind, content)
            if key in existing:
                continue
            existing.add(key)
            fresh.append({"id": key, "kind": kind, "text": content,
                          "created_at": _timestamp(), "vector": None,
                          "url": str(e.get("url") or "")[:400]})
            if len(fresh) >= MAX_NEW_DOCS_PER_CYCLE:
                break
        if not fresh:
            return 0
        vectors = self._embed([x["text"] for x in fresh])
        if vectors:
            for item, vec in zip(fresh, vectors):
                item["vector"] = [round(float(v), 7) for v in vec]
        self.data["documents"].extend(fresh)
        self.data["documents"] = self.data["documents"][-MAX_DOCS:]
        return len(fresh)

    def retrieve(self, role, top_k=2, max_chars=420):
        """Return only a few high-scoring, source-tagged memory chunks."""
        self.data["usage"]["retrievals"] = self.data["usage"].get("retrievals", 0) + 1
        query = ROLE_QUERIES.get(role, ROLE_QUERIES["Trader"])
        docs = self.data["documents"]
        if not docs:
            return []
        qvec = self.data["query_vectors"].get(role)
        if qvec is None:
            vecs = self._embed([query])
            if vecs:
                qvec = [round(float(x), 7) for x in vecs[0]]
                self.data["query_vectors"][role] = qvec
        ranked = []
        for doc in docs:
            lex = _lexical(query, doc["text"])
            sim = _cosine(qvec, doc.get("vector")) if qvec is not None else 0
            score = 0.75 * max(0, sim) + 0.25 * lex if qvec is not None and doc.get("vector") else lex
            ranked.append((score, doc))
        ranked.sort(key=lambda x: x[0], reverse=True)
        output = []
        remaining = max_chars
        for score, doc in ranked:
            if score <= 0 or remaining < 60:
                continue
            excerpt = doc["text"][:min(185, remaining)]
            output.append({"source": doc["kind"], "text": excerpt,
                           "url": doc.get("url", "")})
            remaining -= len(excerpt)
            if len(output) >= top_k:
                break
        return output

    def cached_news(self, loader, ttl_seconds=1800):
        cache = self.data["news_cache"]
        if cache.get("updated_at"):
            try:
                age = (dt.datetime.now(dt.timezone.utc) -
                       dt.datetime.fromisoformat(cache["updated_at"])).total_seconds()
                if 0 <= age < ttl_seconds:
                    return cache.get("items", [])[:4], "cached"
            except (ValueError, TypeError):
                pass
        try:
            items = loader()[:4]
            self.data["news_cache"] = {"updated_at": _timestamp(), "items": items}
            return items, "fresh"
        except Exception as exc:
            return [], "unavailable: " + str(exc)[:95]

    def summary(self):
        return {"stored_chunks": len(self.data["documents"]),
                "max_chunks": MAX_DOCS, "embed_batches_today": self.data["embed_batches_today"],
                "max_embed_batches_per_day": MAX_EMBED_BATCHES_PER_DAY,
                **self.data["usage"]}
