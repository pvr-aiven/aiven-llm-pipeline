#!/usr/bin/env python3
"""Ask every golden question in every configuration and summarise the answers.

  python bench/run.py https://<api-host> [repeats]

Needs only the standard library. Results go to bench/results.jsonl.
"""
import json, pathlib, statistics, sys, urllib.request

API = sys.argv[1].rstrip("/")
REPEATS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
CONFIGS = [("two-engine", True), ("two-engine", False), ("opensearch-native", True),
           ("opensearch-native", False), ("dense-only", True), ("dense-only", False),
           ("bm25-only", True)]
questions = [json.loads(l) for l in pathlib.Path("eval/questions.jsonl").read_text().splitlines()]


def ask(q, mode, quota):
    body = json.dumps({"question": q, "mode": mode, "quota": quota, "use_cache": False}).encode()
    req = urllib.request.Request(f"{API}/ask", body, {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=120))


out = open("bench/results.jsonl", "w")
print(f"{'mode':18} {'quota':5} {'platform in ctx':>15} {'cited platform':>14} "
      f"{'refused':>7} {'p50 retr ms':>11} {'p50 ttft ms':>11} {'p50 total ms':>12}")
for mode, quota in CONFIGS:
    rows = []
    for q in questions:
        for _ in range(REPEATS):
            r = ask(q["question"], mode, quota)
            r.update(question_id=q["id"], kind=q["kind"], mode=mode, quota=quota)
            out.write(json.dumps(r) + "\n"); rows.append(r)
    conflict = [r for r in rows if r["kind"] == "conflict"]
    in_ctx = sum(any(p["source_authority"] == "platform" for p in r["passages"]) for r in conflict)
    cited = sum(any(p["source_authority"] == "platform" and p["n"] in r["cited"]
                    for p in r["passages"]) for r in conflict)
    med = lambda k: statistics.median(r["latency_ms"][k] for r in rows)
    print(f"{mode:18} {str(quota):5} {in_ctx:>9}/{len(conflict):<5} {cited:>8}/{len(conflict):<5} "
          f"{sum(r['refused'] for r in rows):>7} {med('retrieve'):>11.0f} "
          f"{med('first_token'):>11.0f} {med('total'):>12.0f}")
