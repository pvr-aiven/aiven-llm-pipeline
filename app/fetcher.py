"""Fetcher: clone the doc repositories, publish one event per page to documents.raw.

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


def run(state: dict | None = None, repos_dir: str | None = None):
    state = state if state is not None else {}
    dry = os.environ.get("DRY_RUN")
    out = open(dry, "w") if dry else None
    prod = None
    if not dry:
        from app.common import producer
        prod = producer()
    counts = {}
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
    state.update(status="done", pages=counts)
    print(json.dumps(state))
    return counts


if __name__ == "__main__":
    import sys
    run(repos_dir=sys.argv[1] if len(sys.argv) > 1 else None)
