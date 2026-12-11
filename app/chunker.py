"""Cut a page into chunks that fit the encoder.

Sizes are counted with the encoder's own tokenizer: the model reads 512 tokens
and silently drops the rest, so that is the number that matters.
"""
import re
from app.common import count_tokens, MAX_TOKENS

TARGET = 380                      # tokens of body text per chunk
HEADING = re.compile(r"^(#{1,6}) (.+)$")


def sections(text: str):
    """Yield (heading_path, body) for each heading-delimited section."""
    path, body, in_code = [], [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            in_code = not in_code
        m = None if in_code else HEADING.match(line)
        if m:
            if any(l.strip() for l in body):
                yield " > ".join(path), "\n".join(body).strip()
            level = len(m.group(1))
            path = path[:level - 1] + [m.group(2).strip()]
            body = []
        else:
            body.append(line)
    if any(l.strip() for l in body):
        yield " > ".join(path), "\n".join(body).strip()


def pieces(body: str):
    """Paragraphs, with oversize ones split by line, then by words."""
    for para in re.split(r"\n\s*\n", body):
        if count_tokens(para) <= TARGET:
            yield para
            continue
        buf, size = [], 0
        for line in para.split("\n"):
            n = count_tokens(line)
            if n > TARGET:                       # a single enormous line
                words = line.split(" ")
                for i in range(0, len(words), 150):
                    yield " ".join(words[i:i + 150])
                continue
            if size + n > TARGET and buf:
                yield "\n".join(buf); buf, size = [], 0
            buf.append(line); size += n
        if buf:
            yield "\n".join(buf)


def chunks(text: str):
    """Yield dicts with heading_path, text, embed_text and token_count."""
    for path, body in sections(text):
        buf, size = [], 0
        def emit():
            body_text = "\n\n".join(buf)
            embed_text = f"{path}\n\n{body_text}" if path else body_text
            return {"heading_path": path, "text": body_text, "embed_text": embed_text,
                    "token_count": min(count_tokens(embed_text), MAX_TOKENS)}
        for piece in pieces(body):
            n = count_tokens(piece)
            if size + n > TARGET and buf:
                yield emit(); buf, size = [], 0
            buf.append(piece); size += n
        if buf and size >= 12:                   # skip one-line leftovers
            yield emit()
