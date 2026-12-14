"""The assistant API: encode, retrieve, prompt, generate, trace."""
import hashlib, json, os, pathlib, re, time, uuid
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from app.common import (MODEL_VERSION, T_RESULTS, encoder, vec_txt, dumps, project_ca_file,
                        now_ms, producer)
from app import retrieval

DECODER = os.environ.get("DECODER_MODEL", "qwen3-32b")
CORPUS_VERSION = os.environ.get("CORPUS_VERSION", "1")
CACHE_TTL = int(os.environ.get("CACHE_TTL", "86400"))
DECODERS = [d for d in os.environ.get("DECODERS", "qwen3-32b,ministral-3-8b,qwen3-235b").split(",") if d]
RATE_LIMIT = int(os.environ.get("RATE_LIMIT_PER_MIN", "120"))     # per client address, 0 disables
UI = pathlib.Path(__file__).with_name("ui.html").read_text()

SYSTEM = """You answer questions about running Apache Kafka, PostgreSQL and OpenSearch on Aiven.
Use only the numbered passages below. Each one is labelled [platform] (Aiven documentation)
or [upstream] (the open source project's documentation).
Rules:
1. The user runs a managed service on Aiven. When a [platform] passage and an [upstream]
   passage disagree, follow the [platform] passage, and say in one sentence that the upstream
   method exists and does not apply on a managed service.
2. After each sentence, cite the passage the fact comes from, as [1] or [2]. A command or a
   step taken from a [platform] passage must cite that passage.
3. If the passages do not contain the answer, reply exactly: I don't know based on the documentation I have.
Keep the answer short and practical."""

app = FastAPI()
S = {}


class Ask(BaseModel):
    question: str
    mode: str = "two-engine"
    quota: bool = True
    use_cache: bool = True
    decoder: str | None = None      # override the default model for this request


@app.on_event("startup")
def startup():
    import psycopg_pool, valkey
    from openai import OpenAI
    from opensearchpy import OpenSearch
    ca = project_ca_file()
    kw = {"sslrootcert": ca, "sslmode": "verify-full"} if ca else {}
    S["pg"] = psycopg_pool.ConnectionPool(os.environ["DATABASE_URL"], kwargs=kw,
                                          min_size=2, max_size=8)
    S["os"] = OpenSearch(os.environ["OPENSEARCH_URI"], timeout=10)
    S["cache"] = valkey.from_url(os.environ["VALKEY_URL"], ssl_ca_certs=ca) \
        if os.environ.get("VALKEY_URL") else None
    S["llm"] = OpenAI(base_url=os.environ.get("AI_GATEWAY_URL", "https://ai.aiven.io/v1"),
                      api_key=os.environ["AI_GATEWAY_API_KEY"])
    S["kafka"] = producer()
    # refuse to serve if the index was built with another encoder
    with S["pg"].connection() as conn:
        versions = {r[0] for r in conn.execute("SELECT DISTINCT model_version FROM chunks")}
    if versions and versions != {MODEL_VERSION}:
        raise RuntimeError(f"index built with {versions}, this API runs {MODEL_VERSION}")
    list(encoder().query_embed(["warm up"]))


def normalise(q: str) -> str:
    return re.sub(r"\s+", " ", q.strip().lower()).rstrip("?!. ")


def cache_key(q: str, mode: str, quota: bool, decoder: str) -> str:
    raw = f"{normalise(q)}|{mode}|{quota}|{MODEL_VERSION}|{decoder}|{CORPUS_VERSION}"
    return "answer:" + hashlib.sha256(raw.encode()).hexdigest()


def build_prompt(question: str, passages: list[dict]) -> list[dict]:
    blocks = [f"[{p['n']}] [{p['source_authority']}] {p['heading_path']}\n{p['text']}"
              for p in passages]
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": "\n\n".join(blocks) + f"\n\nQuestion: {question}"}]


@app.get("/", response_class=HTMLResponse)
def ui():
    """A small page to ask questions and see the passages, the timings and the tokens."""
    return UI


@app.get("/config")
def config():
    return {"default_decoder": DECODER, "decoders": sorted(set(DECODERS + [DECODER]))}


def rate_limit(request: Request):
    """Fixed window per client address, counted in Valkey. Each answer costs decoder tokens."""
    if not RATE_LIMIT or S["cache"] is None:
        return
    client = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    key = f"rate:{client}:{int(time.time() // 60)}"
    count = S["cache"].incr(key)
    if count == 1:
        S["cache"].expire(key, 120)
    if count > RATE_LIMIT:
        raise HTTPException(429, f"rate limit: {RATE_LIMIT} questions per minute")


@app.get("/health")
def health():
    return {"status": "ok", "encoder": MODEL_VERSION, "decoder": DECODER}


@app.post("/ask")
def ask(req: Ask, request: Request):
    rate_limit(request)
    t0 = now_ms()
    request_id = str(uuid.uuid4())
    decoder = req.decoder or DECODER
    key = cache_key(req.question, req.mode, req.quota, decoder)
    if req.use_cache and S["cache"] is not None:
        hit = S["cache"].get(key)
        if hit:
            out = json.loads(hit)
            trace(request_id, req, out, {"total": now_ms() - t0}, cache="hit")
            return {**out, "request_id": request_id, "cache": "hit"}

    qvec = [float(x) for x in next(iter(encoder().query_embed([req.question])))]
    t1 = now_ms()
    search_ms = {}
    passages = retrieval.retrieve(S["pg"], S["os"], req.question, qvec, vec_txt(qvec),
                                  req.mode, req.quota, search_ms)
    t2 = now_ms()
    try:
        stream = S["llm"].chat.completions.create(
            model=decoder, messages=build_prompt(req.question, passages), temperature=0,
            max_tokens=400, stream=True, stream_options={"include_usage": True})
    except Exception as e:      # say which model failed instead of a bare 500
        raise HTTPException(502, f"decoder '{decoder}' failed: {e}")
    parts, t_first, usage, model = [], None, None, decoder
    for event in stream:
        if event.usage:
            usage = event.usage
        if event.choices and event.choices[0].delta.content:
            t_first = t_first or now_ms()
            parts.append(event.choices[0].delta.content)
    t3 = now_ms()
    answer = "".join(parts)
    out = {
        "answer": answer,
        "refused": answer.strip().lower().startswith("i don't know"),
        "cited": sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer)}),
        "passages": [{k: p[k] for k in ("n", "chunk_id", "source_authority", "product", "url",
                                        "found_by", "heading_path")}
                     | {"score": round(p["score"], 5), "snippet": " ".join(p["text"].split())[:320]}
                     for p in passages],
        "tokens": {"prompt": usage.prompt_tokens if usage else 0,
                   "completion": usage.completion_tokens if usage else 0},
        "decoder": model,
    }
    latency = {"encode": t1 - t0, "retrieve": t2 - t1,
               "first_token": (t_first or t3) - t2, "total": t3 - t0}
    if req.use_cache and S["cache"] is not None and not out["refused"]:
        S["cache"].set(key, dumps(out), ex=CACHE_TTL)
    trace(request_id, req, out, latency, cache="miss")
    return {**out, "request_id": request_id, "cache": "miss",
            "latency_ms": {k: round(v, 1) for k, v in latency.items()},
            "search_ms": search_ms}


def trace(request_id, req: Ask, out: dict, latency: dict, cache: str):
    """One flat event per answer. ClickHouse reads it straight from the topic."""
    used = [p for p in out["passages"] if p["n"] in out["cited"]]
    by_product = {}
    for p in out["passages"]:
        by_product.setdefault(p["product"], set()).add(p["source_authority"])
    event = {
        "request_id": request_id,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
        "question": req.question, "lang": "en", "answer": out["answer"],
        "mode": req.mode, "quota": int(req.quota), "cache": cache,
        "refused": int(out["refused"]),
        "conflict": int(any(len(v) == 2 for v in by_product.values())),
        "authority_used": ",".join(sorted({p["source_authority"] for p in used})),
        "retrieved": json.dumps([{k: v for k, v in p.items() if k not in ("snippet", "heading_path")}
                                 for p in out["passages"]]),
        "latency_encode_ms": round(latency.get("encode", 0), 1),
        "latency_retrieve_ms": round(latency.get("retrieve", 0), 1),
        "latency_first_token_ms": round(latency.get("first_token", 0), 1),
        "latency_total_ms": round(latency.get("total", 0), 1),
        "tokens_prompt": out["tokens"]["prompt"], "tokens_completion": out["tokens"]["completion"],
        "encoder": MODEL_VERSION, "decoder": out["decoder"],
    }
    S["kafka"].produce(T_RESULTS, key=request_id, value=dumps(event))
    S["kafka"].poll(0)
