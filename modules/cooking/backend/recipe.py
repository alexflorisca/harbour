"""What a recipe is, whichever way it was read."""

import html as htmllib
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

# A heading and its lines: ingredients for one part of a dish, or one stage of the method.
Group = tuple[str, list[str]]


@dataclass
class Recipe:
    name: str = ""
    description: str = ""
    servings: str = ""
    prep: str = ""
    cook: str = ""
    total: str = ""
    ingredients: list[Group] = field(default_factory=list)
    steps: list[Group] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    image: str = ""
    author: str = ""

    def complete(self) -> bool:
        return any(lines for _, lines in self.ingredients) and any(lines for _, lines in self.steps)


def plain(value) -> str:
    """The words of a value from a page, however it is wrapped, without markup, empty brackets or prices."""
    if value is None:
        return ""
    if isinstance(value, list):
        value = next((v for v in value if v), "")
    if isinstance(value, dict):
        value = value.get("name") or value.get("text") or ""
    text = htmllib.unescape(str(value))
    if "<" in text:
        text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text)
    # Recipe plugins often leave empty or doubled brackets around optional notes: "(, thinly sliced)".
    text = re.sub(r"\(\(([^()]*)\)\)", r"(\1)", text)
    text = re.sub(r"\(\s*,?\s*", "(", text)
    text = re.sub(r"\s+\)", ")", re.sub(r"\(\)", "", text))
    # Budget sites price each ingredient: "1 tsp oregano ($0.04)".
    price = r"[$£€]\s?\d+(?:[.,]\d+)?\**"
    text = re.sub(rf"\s*\(\s*{price}\s*\)", "", text)
    text = re.sub(rf",\s*{price}\s*(?=\))", "", text)
    text = re.sub(rf"(?<=\(){price}\s*,\s*", "", text)
    return re.sub(r"\s+([,.;:])", r"\1", text).strip()
