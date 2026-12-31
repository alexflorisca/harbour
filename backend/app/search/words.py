"""The words of an item, as recorded with it when it is indexed."""

import re
import zlib

# Vocabulary words: letter runs not stuck to digits, so ids like GOPR1308 don't offer "gopr" as a correction.
VOCAB_WORD = re.compile(r"(?<![^\W_])[^\W\d_]{3,24}(?![^\W_])")


def words_of(text: str) -> set[str]:
    return set(VOCAB_WORD.findall(text.lower()))


def pack_words(text: str) -> bytes:
    return zlib.compress(" ".join(sorted(words_of(text))).encode(), 6)


def unpack_words(blob: bytes | None) -> str:
    return zlib.decompress(blob).decode() if blob else ""
