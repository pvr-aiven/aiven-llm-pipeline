"""Shared pieces: configuration, Kafka clients, the encoder."""
import base64, json, math, os, tempfile, time

MODEL = "BAAI/bge-small-en-v1.5"
MODEL_VERSION = "bge-small-en-v1.5"
DIMS = 384
MAX_TOKENS = 512          # hard input limit of the encoder
T_RAW, T_CHUNKS = "documents.raw", "chunks.embedded"
T_RESULTS, T_SCORES = "inference.results", "eval.scores"


def kafka_config() -> dict:
    """Aiven Runtime injects the Kafka credentials as PEM strings."""
    return {
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"],
        "security.protocol": os.environ.get("KAFKA_SECURITY_PROTOCOL", "SSL"),
        "ssl.key.pem": os.environ["KAFKA_ACCESS_KEY"],
        "ssl.certificate.pem": os.environ["KAFKA_ACCESS_CERT"],
        "ssl.ca.pem": os.environ["KAFKA_CA_CERT"],
    }


def producer():
    from confluent_kafka import Producer
    return Producer({**kafka_config(), "linger.ms": 50, "compression.type": "zstd"})


def consumer(group: str, topics: list[str]):
    from confluent_kafka import Consumer
    c = Consumer({**kafka_config(), "group.id": group,
                  "auto.offset.reset": "earliest", "enable.auto.commit": False})
    c.subscribe(topics)
    return c


def project_ca_file() -> str | None:
    """PostgreSQL and Valkey use the project CA, injected base64-encoded."""
    b64 = os.environ.get("PROJECT_CA_CERT")
    if not b64:
        return None
    f = tempfile.NamedTemporaryFile("wb", suffix=".pem", delete=False)
    f.write(base64.b64decode(b64)); f.close()
    return f.name


def cpu_limit() -> int:
    """CPUs this container may really use. The host has many more cores than the
    plan allows, and ONNX Runtime sizes its thread pool on the host by default:
    too many threads on a small quota get throttled and everything slows down."""
    try:
        quota, period = open("/sys/fs/cgroup/cpu.max").read().split()
        if quota != "max":
            return max(1, math.ceil(int(quota) / int(period)))
    except (OSError, ValueError):
        pass
    return os.cpu_count() or 1


_encoder = None
def encoder():
    global _encoder
    if _encoder is None:
        from fastembed import TextEmbedding
        threads = int(os.environ.get("ENCODER_THREADS") or cpu_limit())
        print(f"encoder: {MODEL} on {threads} thread(s), host reports {os.cpu_count()} CPUs", flush=True)
        _encoder = TextEmbedding(MODEL, threads=threads)
    return _encoder


def count_tokens(text: str) -> int:
    return len(encoder().model.tokenizer.encode(text).ids)


def vec_txt(v) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def dumps(o) -> bytes:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode()


def now_ms() -> float:
    return time.perf_counter() * 1000
