"""Turn Markdown, MDX and DocBook SGML into plain text with '#' headings.

Everything downstream (chunking, embedding) sees one format only.
"""
import html, re

FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def markdown(src: str) -> tuple[str, str]:
    title = ""
    m = FRONT.match(src)
    if m:
        t = re.search(r"^title:\s*(.+)$", m.group(1), re.M)
        title = t.group(1).strip().strip("\"'") if t else ""
        src = src[m.end():]
    src = re.sub(r"<!--.*?-->", "", src, flags=re.S)                 # licence headers
    src = re.sub(r"^\s*(import|export) .*$", "", src, flags=re.M)    # MDX imports
    src = re.sub(r"\{%.*?%\}", "", src, flags=re.S)                  # Jekyll tags
    src = re.sub(r"^\{:.*\}$", "", src, flags=re.M)                  # kramdown attributes
    src = re.sub(r'<TabItem[^>]*label="([^"]+)"[^>]*>', r"\n**\1**\n", src)
    src = re.sub(r"</?[A-Za-z][^>\n]*>", "", src)                    # remaining JSX/HTML tags
    src = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", src)                   # images
    src = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", src)               # links keep their text
    src = re.sub(r"^\{[A-Za-z0-9_]+\}\s*$", "", src, flags=re.M)     # MDX component slots
    src = re.sub(r"^:::\w*.*$", "", src, flags=re.M)                 # admonition fences
    src = html.unescape(src)
    if title and not re.search(r"^# ", src, re.M):
        src = f"# {title}\n\n{src}"
    return title, re.sub(r"\n{3,}", "\n\n", src).strip()


SECT = {"chapter": 1, "appendix": 1, "refentry": 1, "sect1": 2, "refsect1": 2,
        "sect2": 3, "refsect2": 3, "sect3": 4, "sect4": 5}


def sgml(src: str) -> tuple[str, str]:
    src = re.sub(r"<!--.*?-->", "", src, flags=re.S)
    src = re.sub(r"<indexterm.*?</indexterm>", "", src, flags=re.S)
    # section titles become headings of the right depth
    def heading(m):
        level = SECT[m.group(1)]
        text = re.sub(r"<[^>]+>", "", m.group(2))
        return f"\n\n{'#' * level} {' '.join(text.split())}\n\n"
    tags = "|".join(SECT)
    src = re.sub(rf"<({tags})\b[^>]*>\s*<title>(.*?)</title>", heading, src, flags=re.S)
    src = re.sub(r"<refentrytitle>(.*?)</refentrytitle>",
                 lambda m: f"\n\n# {m.group(1)}\n\n", src, count=1, flags=re.S)
    src = re.sub(r"<(programlisting|screen|synopsis)[^>]*>(.*?)</\1>",
                 lambda m: "\n```\n" + m.group(2).strip("\n") + "\n```\n", src, flags=re.S)
    src = re.sub(r"<title>(.*?)</title>", lambda m: f"\n**{m.group(1)}**\n", src, flags=re.S)
    src = re.sub(r"</(para|listitem|term|row|entry)>", "\n", src)
    src = re.sub(r"<[^>]+>", "", src)
    src = re.sub(r"&(\w+);", lambda m: {"lt": "<", "gt": ">", "amp": "&", "mdash": ", ",
                                        "nbsp": " "}.get(m.group(1), m.group(1)), src)
    # re-flow prose, keep code blocks as they are
    out, in_code = [], False
    for line in src.split("\n"):
        if line.startswith("```"):
            in_code = not in_code
        out.append(line if in_code or line.startswith("```") else line.strip())
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    t = re.search(r"^#+ (.+)$", text, re.M)
    return (t.group(1) if t else ""), text


CONVERT = {"markdown": markdown, "sgml": sgml}
