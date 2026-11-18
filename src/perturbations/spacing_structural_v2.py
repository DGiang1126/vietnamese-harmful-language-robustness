"""Exact original-coordinate edits for the opt-in Spacing v2 candidate."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import regex


GRAPHEME = regex.compile(r"\X")


@dataclass(frozen=True)
class SpaceEdit:
    start_char: int
    end_char: int
    replacement: str


def apply_space_edits(original_text: str, edits: Iterable[SpaceEdit]) -> str:
    """Apply distinct grapheme-safe U+0020 edits against the original text."""
    edges = {0, *(match.end() for match in GRAPHEME.finditer(original_text))}
    ordered = sorted(edits, key=lambda edit: (edit.start_char, edit.end_char))
    chunks = []
    cursor = 0
    previous_start = -1
    for edit in ordered:
        start, end = edit.start_char, edit.end_char
        if start not in edges or end not in edges or not cursor <= start <= end or start == previous_start:
            raise ValueError("Invalid or conflicting original offsets")
        if start == end and edit.replacement == " ":
            if (not 0 < start < len(original_text) or original_text[start - 1].isspace()
                    or original_text[start].isspace()):
                raise ValueError("Insertion must be internal to a non-space span")
        elif edit.replacement != "" or original_text[start:end] != " ":
            raise ValueError("Deletion must remove exactly one original U+0020")
        chunks.extend((original_text[cursor:start], edit.replacement))
        cursor, previous_start = end, start
    chunks.append(original_text[cursor:])
    return "".join(chunks)
