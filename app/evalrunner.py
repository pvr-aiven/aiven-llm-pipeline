"""Eval runner: score answered questions against the golden set, publish eval.scores.

Four checks are plain code. One, groundedness, asks the decoder to act as a judge.
"""
import json, os, pathlib, re
from datetime import datetime, timezone
from app.common import T_RESULTS, T_SCORES, dumps

GOLDEN = {re.sub(r"\s+", " ", q["question"].strip().lower()): q for q in
          map(json.loads, pathlib.Path("eval/questions.jsonl").read_text().splitlines())}
JUDGE = """You check whether an answer is supported by its sources.
Reply with one word: YES if every factual claim in the answer is supported by the passages, NO otherwise."""


def score(event: dict, judge=None) -> dict | None:
    gold = GOLDEN.get(re.sub(r"\s+", " ", event["question"].strip().lower()))
    if gold is None or event["cache"] == "hit":
        return None
    passages = json.loads(event["retrieved"])
    answer = event["answer"].lower()
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", event["answer"])}
    unanswerable = gold["kind"] == "unanswerable"
    used = set(filter(None, event["authority_used"].split(",")))
    grounded = -1
    if judge and not event["refused"]:
        try:
            grounded = judge(event["question"], event["answer"], passages)
        except Exception as e:          # a judge failure must not stop the scoring
            print(f"judge failed, grounded left at -1: {e}", flush=True)
    return {
        "request_id": event["request_id"],
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
        "question_id": gold["id"], "mode": event["mode"], "quota": event["quota"],
        "citation_valid": int(bool(cited) and cited <= {p["n"] for p in passages}),
        "authority_ok": int(unanswerable or gold["expect_authority"] in used),
        "keyword_ok": int(unanswerable or (
            any(k in answer for k in gold["any_of"]) and
            not any(k in answer for k in gold["none_of"]))),
        "refusal_ok": int(bool(event["refused"]) == unanswerable),
        "grounded": grounded,
    }


def make_judge(pg):
    from openai import OpenAI
    llm = OpenAI(base_url=os.environ.get("AI_GATEWAY_URL", "https://ai.aiven.io/v1"),
                 api_key=os.environ["AI_GATEWAY_API_KEY"])
    def judge(question, answer, passages):
        ids = [p["chunk_id"] for p in passages]
        with pg.connection() as conn:
            texts = dict(conn.execute(
                "SELECT chunk_id, text FROM chunks WHERE chunk_id = ANY(%s)", [ids]).fetchall())
        ctx = "\n\n".join(f"[{p['n']}] {texts.get(p['chunk_id'], '')}" for p in passages)
        r = llm.chat.completions.create(
            model=os.environ.get("JUDGE_MODEL", os.environ.get("DECODER_MODEL", "qwen3-32b")),
            temperature=0, max_tokens=5,
            messages=[{"role": "system", "content": JUDGE},
                      {"role": "user", "content": f"{ctx}\n\nQuestion: {question}\n\nAnswer: {answer}"}])
        return int(r.choices[0].message.content.strip().upper().startswith("YES"))
    return judge


def run(state: dict):
    import psycopg_pool
    from app.common import consumer, producer, project_ca_file
    ca = project_ca_file()
    pg = psycopg_pool.ConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=2,
                                     kwargs={"sslrootcert": ca, "sslmode": "verify-full"} if ca else {})
    judge = make_judge(pg) if os.environ.get("AI_GATEWAY_API_KEY") else None
    cons, prod = consumer("eval-runner", [T_RESULTS]), producer()
    n = 0
    state["status"] = "running"
    while True:
        msg = cons.poll(1.0)
        if msg is None or msg.error():
            continue
        row = score(json.loads(msg.value()), judge)
        if row:
            prod.produce(T_SCORES, key=row["request_id"], value=dumps(row)); prod.flush()
            n += 1; state["scored"] = n
        cons.commit(msg)
