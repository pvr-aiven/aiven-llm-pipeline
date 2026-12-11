#!/usr/bin/env python3
"""Ask every golden question in every configuration and summarise the answers.

  python bench/run.py https://<api-host> [--repeats 3] [--decoders model-a,model-b]

Part 1: seven retrieval configurations on the API's default decoder.
Part 2 (with --decoders): the two-engine + quota configuration on each listed decoder.
Needs only the standard library. Raw answers go to bench/results.jsonl.
"""
import argparse, json, pathlib, statistics, sys, time, urllib.error, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("api")
ap.add_argument("--repeats", type=int, default=3)
ap.add_argument("--decoders", default="")
args = ap.parse_args()
API = args.api.rstrip("/")
CONFIGS = [("two-engine", True), ("two-engine", False), ("opensearch-native", True),
           ("opensearch-native", False), ("dense-only", True), ("dense-only", False),
           ("bm25-only", True)]
questions = [json.loads(l) for l in pathlib.Path("eval/questions.jsonl").read_text().splitlines()]
out = open("bench/results.jsonl", "a")


def ask(q, mode, quota, decoder=None):
    body = {"question": q, "mode": mode, "quota": quota, "use_cache": False}
    if decoder:
        body["decoder"] = decoder
    req = urllib.request.Request(f"{API}/ask", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            return json.load(urllib.request.urlopen(req, timeout=180))
        except urllib.error.HTTPError as e:
            err = e.read().decode()[:300]
        except Exception as e:
            err = str(e)
        time.sleep(2 + 3 * attempt)
    print(f"  FAILED after 3 tries: {q[:50]} [{mode}, quota={quota}, {decoder}]: {err}", file=sys.stderr)
    return None


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, round(p / 100 * (len(values) - 1)))]


def run(label, mode, quota, decoder=None):
    rows = []
    for q in questions:
        for _ in range(args.repeats):
            r = ask(q["question"], mode, quota, decoder)
            if r is None:
                continue
            r.update(question_id=q["id"], kind=q["kind"], mode=mode, quota=quota)
            out.write(json.dumps(r) + "\n"); out.flush(); rows.append(r)
    conflict = [r for r in rows if r["kind"] == "conflict"]
    unanswerable = [r for r in rows if r["kind"] == "unanswerable"]
    cited_platform = sum(any(p["source_authority"] == "platform" and p["n"] in r["cited"]
                             for p in r["passages"]) for r in conflict)
    lat = lambda k: [r["latency_ms"][k] for r in rows]
    print(f"{label:34} {len(rows):>5} {cited_platform:>4}/{len(conflict):<4} "
          f"{sum(r['refused'] for r in unanswerable):>3}/{len(unanswerable):<3} "
          f"{sum(r['refused'] for r in rows if r['kind'] != 'unanswerable'):>7} "
          f"{pct(lat('retrieve'), 50):>8.0f} {pct(lat('first_token'), 50):>8.0f} "
          f"{pct(lat('first_token'), 95):>8.0f} {pct(lat('total'), 50):>8.0f} {pct(lat('total'), 95):>8.0f} "
          f"{statistics.mean(r['tokens']['prompt'] for r in rows):>7.0f}", flush=True)


HEAD = (f"{'configuration':34} {'calls':>5} {'platform':>9} {'refuse':>7} {'wrongly':>7} "
        f"{'retr p50':>8} {'ttft p50':>8} {'ttft p95':>8} {'tot p50':>8} {'tot p95':>8} {'prompt':>7}\n"
        f"{'':34} {'':>5} {'cited':>9} {'ok':>7} {'refused':>7} "
        f"{'ms':>8} {'ms':>8} {'ms':>8} {'ms':>8} {'ms':>8} {'tokens':>7}")
print(HEAD)
for mode, quota in CONFIGS:
    run(f"{mode}, quota {'on' if quota else 'off'}", mode, quota)
for decoder in filter(None, args.decoders.split(",")):
    run(f"two-engine, quota on, {decoder}"[:34], "two-engine", True, decoder)
