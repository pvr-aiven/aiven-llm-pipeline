"""Two engines, four searches, reciprocal rank fusion, per-source quota."""
import os, time
from concurrent.futures import ThreadPoolExecutor

AUTHORITIES = ("platform", "upstream")
RANK_CONSTANT = 60
PER_SEARCH = int(os.environ.get("PER_SEARCH", "5"))
QUOTA = int(os.environ.get("QUOTA", "3"))
INDEX = "chunks.embedded"
COLS = "chunk_id, source_authority, product, heading_path, url, text"
pool = ThreadPoolExecutor(8)


def dense_pg(pg, qvec: str, authority: str | None, k: int):
    where = "WHERE source_authority = %s" if authority else ""
    args = ([authority] if authority else []) + [qvec, k]
    with pg.connection() as conn:
        rows = conn.execute(
            f"SELECT {COLS} FROM chunks {where} ORDER BY embedding <=> %s::vector LIMIT %s",
            args).fetchall()
    return [dict(zip(COLS.split(", "), r)) for r in rows]


def _hits(res):
    return [{**h["_source"], "chunk_id": h["_id"]} for h in res["hits"]["hits"]]


SRC = ["source_authority", "product", "heading_path", "url", "text"]


def bm25_os(os_client, question: str, authority: str | None, k: int):
    query = {"bool": {"must": [{"match": {"text": question}}]}}
    if authority:
        query["bool"]["filter"] = [{"term": {"source_authority": authority}}]
    return _hits(os_client.search(index=INDEX, body={"size": k, "_source": SRC, "query": query}))


def hybrid_os(os_client, question: str, qvec: list[float], authority: str | None, k: int):
    """OpenSearch on its own: BM25 and k-NN fused by its score-ranker-processor."""
    knn = {"vector": qvec, "k": k}
    lexical = {"match": {"text": question}}
    if authority:
        f = {"term": {"source_authority": authority}}
        knn["filter"] = f
        lexical = {"bool": {"must": [lexical], "filter": [f]}}
    body = {"size": k, "_source": SRC,
            "query": {"hybrid": {"queries": [lexical, {"knn": {"embedding": knn}}]}}}
    return _hits(os_client.search(index=INDEX, body=body, params={"search_pipeline": "rrf"}))


def rrf(lists: dict[str, list[dict]]) -> list[dict]:
    """Fuse ranked lists. Only ranks are used, never the engines' raw scores."""
    merged: dict[str, dict] = {}
    for retriever, hits in lists.items():
        for rank, hit in enumerate(hits, start=1):
            m = merged.setdefault(hit["chunk_id"], {**hit, "score": 0.0, "found_by": {}})
            m["score"] += 1.0 / (RANK_CONSTANT + rank)
            m["found_by"][retriever] = rank
    return sorted(merged.values(), key=lambda h: -h["score"])


def retrieve(pg, os_client, question: str, qvec: list[float], qvec_txt: str,
             mode: str = "two-engine", quota: bool = True,
             timings: dict | None = None) -> list[dict]:
    """mode: two-engine | opensearch-native | dense-only | bm25-only.
    With quota, each source is searched separately and keeps its own top QUOTA.
    Without, one global ranking of 2 * QUOTA passages."""
    timings = timings if timings is not None else {}
    groups = AUTHORITIES if quota else (None,)
    k = PER_SEARCH if quota else PER_SEARCH * 2
    keep = QUOTA if quota else QUOTA * 2
    def timed(fn, *args):
        t = time.perf_counter()
        hits = fn(*args)
        return hits, round((time.perf_counter() - t) * 1000, 1)

    jobs = {}
    for a in groups:
        if mode in ("two-engine", "dense-only"):
            jobs[(a, "dense")] = pool.submit(timed, dense_pg, pg, qvec_txt, a, k)
        if mode in ("two-engine", "bm25-only"):
            jobs[(a, "bm25")] = pool.submit(timed, bm25_os, os_client, question, a, k)
        if mode == "opensearch-native":
            jobs[(a, "os-hybrid")] = pool.submit(timed, hybrid_os, os_client, question, qvec, a, k)
    done = {key: j.result() for key, j in jobs.items()}
    timings.update({f"{a or 'all'}/{r}": ms for (a, r), (_, ms) in done.items()})
    out = []
    for a in groups:
        fused = rrf({r: hits for (ga, r), (hits, _) in done.items() if ga == a})
        out += fused[:keep]
    # platform passages first: that order is part of the contract with the prompt
    out.sort(key=lambda h: (h["source_authority"] != "platform", -h["score"]))
    for i, h in enumerate(out, start=1):
        h["n"] = i
    return out
