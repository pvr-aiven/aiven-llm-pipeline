"""Chunk-and-embed worker: documents.raw in, chunks.embedded out.

Messages carry their own schema because the JDBC sink needs one in JSON mode.
"""
import json, os, time
from app.common import (T_RAW, T_CHUNKS, MODEL_VERSION, encoder, vec_txt, dumps)
from app.chunker import chunks

FIELDS = ["chunk_id", "doc_id", "ordinal", "text", "token_count", "tokenizer", "heading_path",
          "source_authority", "product", "version", "url", "license", "model_version",
          "content_hash", "embedding_txt"]
INTS = {"ordinal", "token_count"}
SCHEMA = {"type": "struct", "name": "chunk", "optional": False, "fields": [
    {"field": f, "type": "int32" if f in INTS else "string",
     "optional": f in ("heading_path", "version")} for f in FIELDS]}
BATCH = int(os.environ.get("EMBED_BATCH", "32"))


def embed_page(page: dict) -> list[dict]:
    parts = list(chunks(page["text"]))
    vectors = list(encoder().embed([p["embed_text"] for p in parts], batch_size=BATCH))
    out = []
    for i, (p, v) in enumerate(zip(parts, vectors)):
        out.append({
            "chunk_id": f"{page['doc_id']}#{i}", "doc_id": page["doc_id"], "ordinal": i,
            "text": p["text"], "token_count": p["token_count"], "tokenizer": MODEL_VERSION,
            "heading_path": p["heading_path"] or page.get("title", ""),
            "source_authority": page["source_authority"], "product": page["product"],
            "version": page.get("repo_commit", "")[:12], "url": page["url"],
            "license": page["license"], "model_version": MODEL_VERSION,
            "content_hash": page["content_hash"], "embedding_txt": vec_txt(v)})
    return out


def run(state: dict):
    from app.common import consumer, producer
    # A new WORKER_GROUP makes the worker read documents.raw from the start again:
    # that is how a full re-index is triggered. Sinks upsert, so nothing is duplicated.
    group = os.environ.get("WORKER_GROUP", "chunk-and-embed")
    cons, prod = consumer(group, [T_RAW]), producer()
    state["group"] = group
    key_schema = {"type": "string", "optional": False}
    pages = n_chunks = 0
    busy = 0.0
    state["status"] = "running"
    while True:
        msg = cons.poll(1.0)
        if msg is None or msg.error():
            continue
        t0 = time.perf_counter()
        rows = embed_page(json.loads(msg.value()))
        busy += time.perf_counter() - t0
        for row in rows:
            prod.produce(T_CHUNKS,
                         key=dumps({"schema": key_schema, "payload": row["chunk_id"]}),
                         value=dumps({"schema": SCHEMA, "payload": row}))
        prod.flush()
        cons.commit(msg)
        pages += 1; n_chunks += len(rows)
        state.update(pages=pages, chunks=n_chunks, busy_s=round(busy, 1),
                     chunks_per_s=round(n_chunks / busy, 1) if busy else 0)
        if pages % 50 == 0:
            print(json.dumps(state), flush=True)
