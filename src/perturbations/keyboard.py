"""Deterministic Keyboard v1 operators shared by detection and mapping review.

Source of truth: docs/rules/keyboard_error.md. These functions never decide
meaning or label preservation and do not construct an official benchmark.
"""
from __future__ import annotations

import string
import unicodedata

TONE_TO_TELEX = {
    "\u0301": "s",  # acute
    "\u0300": "f",  # grave
    "\u0309": "r",  # hook above
    "\u0303": "x",  # tilde
    "\u0323": "j",  # dot below
}

STRUCTURAL_MARKS = {
    "\u0306": "breve",
    "\u0302": "circumflex",
    "\u031b": "horn",
}


def _base_letter(ch: str) -> str:
    if ch in {"đ", "Đ"}:
        return "d" if ch == "đ" else "D"
    decomposed = unicodedata.normalize("NFD", ch)
    for c in decomposed:
        if unicodedata.category(c).startswith("L"):
            return c
    return ch


def _last_alpha(text: str) -> str | None:
    for ch in reversed(text):
        if ch.isalpha():
            return ch
    return None


def _char_structure(ch: str) -> tuple[str, str | None, str | None]:
    """
    Return (base_letter, structural_mark, tone_key) for a Vietnamese letter.
    structural_mark is one of: breve/circumflex/horn/None.
    """
    if ch in {"đ", "Đ"}:
        return ("d" if ch == "đ" else "D", "stroke", None)

    dec = unicodedata.normalize("NFD", ch)
    base = ""
    structural = None
    tone = None

    for c in dec:
        if unicodedata.category(c).startswith("L") and not base:
            base = c
        elif c in STRUCTURAL_MARKS:
            structural = STRUCTURAL_MARKS[c]
        elif c in TONE_TO_TELEX:
            tone = TONE_TO_TELEX[c]

    return base or ch, structural, tone


def _telex_piece(ch: str) -> tuple[str, str | None, str | None]:
    base, structural, tone = _char_structure(ch)

    if structural == "stroke":
        piece = "dd" if base == "d" else "DD"
    elif structural == "breve":
        piece = base + ("w" if base.islower() else "W")
    elif structural == "circumflex":
        piece = base + base
    elif structural == "horn":
        piece = base + ("w" if base.islower() else "W")
    else:
        piece = base

    return piece, structural, tone


def vietnamese_to_telex_raw(token: str) -> str:
    """
    Convert one canonical Vietnamese token to the frozen KEY_IME-style
    raw Telex form used by Operational Rules v1.

    Special ươ sequence is encoded as uow, e.g.:
    người -> nguowif
    đường -> dduowngf
    """
    chars = list(unicodedata.normalize("NFC", str(token)))
    out: list[str] = []
    tone_key: str | None = None
    i = 0

    while i < len(chars):
        ch = chars[i]
        piece, structural, tone = _telex_piece(ch)

        # Special canonical ươ -> Telex uow rather than uwow.
        if (
            i + 1 < len(chars)
            and ch.isalpha()
            and chars[i + 1].isalpha()
        ):
            base1, struct1, tone1 = _char_structure(ch)
            base2, struct2, tone2 = _char_structure(chars[i + 1])
            if (
                base1.casefold() == "u"
                and struct1 == "horn"
                and base2.casefold() == "o"
                and struct2 == "horn"
            ):
                if base1.isupper():
                    out.append("UOW")
                else:
                    out.append("uow")
                tone_key = tone1 or tone2 or tone_key
                i += 2
                continue

        out.append(piece)
        tone_key = tone or tone_key
        i += 1

    if tone_key:
        out.append(tone_key)

    return "".join(out)


def _vietnamese_letters() -> frozenset[str]:
    forms = "aăâeêioôơuưy"
    tones = ("", *TONE_TO_TELEX)
    letters = set(string.ascii_letters + "đĐ")
    for form in forms:
        for tone in tones:
            char = unicodedata.normalize("NFC", form + tone)
            letters.update((char, char.upper()))
    return frozenset(letters)


VIETNAMESE_LETTERS = _vietnamese_letters()


def alphabetic_graphemes(token: str) -> list[str]:
    """Vietnamese lexical grapheme handling, retaining attached marks."""
    graphemes: list[str] = []
    for char in unicodedata.normalize("NFC", token):
        if char.isalpha():
            graphemes.append(char)
        elif graphemes and unicodedata.category(char).startswith("M"):
            graphemes[-1] += char
        else:
            return []
    return graphemes


def has_final_repetition(token: str) -> bool:
    """Stage A guard: only identical final NFC/casefold graphemes are excluded."""
    graphemes = alphabetic_graphemes(token)
    return (len(graphemes) >= 2
            and graphemes[-1].casefold() == graphemes[-2].casefold())


def has_ambiguous_final_base_repetition(token: str) -> bool:
    """A base repeat can be a valid diphthong or noisy input: review, not reject."""
    graphemes = alphabetic_graphemes(token)
    return len(graphemes) >= 2 and not has_final_repetition(token) and (
        _base_letter(graphemes[-1]).casefold()
        == _base_letter(graphemes[-2]).casefold()
    )


def duplicate_final_grapheme(token: str) -> str | None:
    """Append exactly one copy; only Vietnamese vowels append a base letter.

    Candidate preconditions (including already repeated input) belong to the
    detector. Consonants such as đ retain their original grapheme.
    """
    token = unicodedata.normalize("NFC", token)
    graphemes = alphabetic_graphemes(token)
    if not graphemes:
        return None
    final = graphemes[-1]
    base = _base_letter(final)
    copy = (base if final[0] in VIETNAMESE_LETTERS
            and base.casefold() in "aeiouy" else final)
    return token + copy


def is_encodable_vietnamese_token(token: str) -> bool:
    """Reject non-lexical runs, foreign/residual marks, and multiple tones."""
    token = unicodedata.normalize("NFC", token)
    return (bool(token) and all(ch in VIETNAMESE_LETTERS for ch in token)
            and sum(_char_structure(ch)[2] is not None for ch in token) <= 1)
