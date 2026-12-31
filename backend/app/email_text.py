"""Plain-text email made pleasant to read, wherever Harbour shows it."""

import re

# A link alone in brackets. Round ones may have a pair of their own inside: "(https://en.wikipedia.org/wiki/Tea_(meal))".
IN_BRACKETS = re.compile(r"\(\s*(https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\s*\)")
# "Manage your preferences [https://…]" and "<https://…>", as mail programs write a link when they turn HTML into text.
IN_OTHERS = re.compile(r"\[[ \n]?(https?://[^\s\[\]]+)[ \n]?\]|<(https?://[^\s<>]+)>")
LONG_LINE = 55


def tidy_text(text: str) -> str:
    """Plain text made readable: hard-wrapped lines joined into paragraphs, indentation and stray tabs gone,
    links in brackets shown as links, runs of blank lines kept to one."""
    text = text.replace("\r\n", "\n").replace("\t", " ").replace("\u00a0", " ")
    text = IN_BRACKETS.sub(r"\1", text)
    text = IN_OTHERS.sub(lambda m: m[1] or m[2], text)
    paragraphs = re.split(r"\n\s*\n", text)
    out = []
    for p in paragraphs:
        lines = [re.sub(r" {2,}", " ", line.strip()) for line in p.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            continue
        # A paragraph wrapped at a fixed width reads as one; lists, short lines and addresses keep their breaks. So does
        # a web address on a line of its own, which is long without having been wrapped.
        long = sum(len(line) >= LONG_LINE and " " in line for line in lines[:-1])
        wrapped = len(lines) > 1 and long >= max(1, (len(lines) - 1) * 0.6)
        listy = any(re.match(r"^([*\-•·]|\d+[.)])\s", line) for line in lines)
        out.append(" ".join(lines) if wrapped and not listy else "\n".join(lines))
    return "\n\n".join(out)
