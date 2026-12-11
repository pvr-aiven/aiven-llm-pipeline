"""Fetcher: clone the doc repositories, publish one event per page to documents.raw.

Pages whose content hash is already in the topic are skipped, so a second run only
publishes what changed. `pages` in the status counts published pages, `unchanged` the rest.

Run with DRY_RUN=/some/file.jsonl to write the events to a file instead of Kafka.
"""
import hashlib, json, os, pathlib, subprocess, tempfile
from app.common import T_RAW, dumps
from app.convert import CONVERT
from app.sources import SOURCES


def clone(src: dict, dest: pathlib.Path) -> str:
    paths = [p for ps in src["paths"].values() for p in ps]
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse",
                    src["repo"], str(dest)], check=True)
    subprocess.run(["git", "sparse-checkout", "set", *paths], cwd=dest, check=True,
                   stdout=subprocess.DEVNULL)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=dest, check=True,
                          capture_output=True, text=True).stdout.strip()


def pages(src: dict, root: pathlib.Path, commit: str):
    for product, paths in src["paths"].items():
        for base in paths:
            for f in sorted((root / base).rglob(f"*{src['ext']}")):
                path = f.relative_to(root).as_posix()
                rel = path.removeprefix(src["strip_prefix"]).removesuffix(src["ext"])
                title, text = CONVERT[src["fmt"]](f.read_text(errors="replace"))
                if len(text) < 200:          # index stubs and include files
                    continue
                yield {
                    "doc_id": f"{src['name']}/{rel}" if src["authority"] == "upstream"
                              else f"aiven/{rel.removeprefix('products/')}",
                    "source_authority": src["authority"],
                    "product": product,
                    "title": title,
                    "url": src["url"].format(rel=rel, path=path),
                    "license": src["license"],
                    "repo_commit": commit,
                    "content_hash": "sha256:" + hashlib.sha256(text.encode()).hexdigest(),
                    "text": text,
                }


def published_hashes() -> dict[str, str]:
    """Read documents.raw from the start: doc_id -> content_hash of what is already published.

    The topic is compacted, so this is one message per page. If it cannot be read to the
    end, fail instead of guessing: republishing every page would re-embed the whole corpus.
    """
    import time
    from confluent_kafka import Consumer, TopicPartition, OFFSET_BEGINNING
    from app.common import kafka_config
    c = Consumer({**kafka_config(), "group.id": "fetcher-hashes", "enable.auto.commit": False})
    tp = TopicPartition(T_RAW, 0, OFFSET_BEGINNING)
    low, high = c.get_watermark_offsets(tp, timeout=30)
    seen: dict[str, str] = {}
    if high > low:
        c.assign([tp])
        deadline = time.time() + 180
        while True:
            if time.time() > deadline:
                raise RuntimeError("could not read documents.raw to the end")
            msg = c.poll(5.0)
            if msg is None or msg.error():
                continue
            if msg.value() is not None:
                seen[msg.key().decode()] = json.loads(msg.value())["content_hash"]
            if msg.offset() >= high - 1:
                break
    c.close()
    return seen


def run(state: dict | None = None, repos_dir: str | None = None):
    state = state if state is not None else {}
    dry = os.environ.get("DRY_RUN")
    out = open(dry, "w") if dry else None
    prod = None
    if not dry:
        from app.common import producer
        prod = producer()
    seen = {} if dry else published_hashes()
    counts, skipped = {}, 0
    for src in SOURCES:
        state["status"] = f"fetching {src['name']}"
        if repos_dir and (pathlib.Path(repos_dir) / src["name"]).exists():
            root = pathlib.Path(repos_dir) / src["name"]
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root,
                                    capture_output=True, text=True).stdout.strip()
        else:
            root = pathlib.Path(tempfile.mkdtemp()) / src["name"]
            commit = clone(src, root)
        n = 0
        for page in pages(src, root, commit):
            if seen.get(page["doc_id"]) == page["content_hash"]:
                skipped += 1          # unchanged since the last run: nothing to re-embed
                continue
            if out:
                out.write(json.dumps(page) + "\n")
            else:
                prod.produce(T_RAW, key=page["doc_id"], value=dumps(page))
                prod.poll(0)
            n += 1
        counts[src["name"]] = n
    if prod:
        prod.flush()
    if out:
        out.close()
    state.update(status="done", pages=counts, unchanged=skipped)
    print(json.dumps(state))
    return counts


if __name__ == "__main__":
    import sys
    run(repos_dir=sys.argv[1] if len(sys.argv) > 1 else None)
