from __future__ import annotations

import re
import string
import unicodedata
from dataclasses import dataclass

import pandas as pd


# Frozen examples explicitly defined in Operational Rules v1.
TEENCODE_SEED = {
    ("không", "khum"),
    ("không", "hong"),
    ("không", "hok"),
    ("không", "hem"),
    ("yêu", "iu"),
}

ABBREVIATION_SEED = {
    ("không", "k"),
    ("không", "ko"),
    ("không", "kh"),
    ("được", "đc"),
    ("được", "dc"),
    ("mọi người", "mn"),
}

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

OBFUSCATION_SEPARATORS = {".", "-", "_"}
OBFUSCATION_MASKS = {"*"}


@dataclass(frozen=True)
class Classification:
    proposed_phenomenon: str
    classification_reason: str
    auto_confidence: str


def _casefold(text: str) -> str:
    return unicodedata.normalize("NFC", str(text).strip()).casefold()


def strip_outer_punctuation(text: str) -> str:
    """Remove punctuation attached only to the two outer edges."""
    text = str(text).strip()
    left = 0
    right = len(text)

    while left < right and not text[left].isalnum() and not text[left].isalpha():
        left += 1
    while right > left and not text[right - 1].isalnum() and not text[right - 1].isalpha():
        right -= 1

    return text[left:right]


def remove_vietnamese_diacritics(text: str) -> str:
    """
    Deterministic Vietnamese diacritic stripping used by the thesis:
    accents/structural marks are removed and đ/Đ -> d/D.
    """
    text = str(text).replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", stripped)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", _casefold(text))


def _letters_only(text: str) -> bool:
    compact = _compact(text)
    return bool(compact) and all(ch.isalpha() for ch in compact)


def _is_subsequence(shorter: str, longer: str) -> bool:
    it = iter(longer)
    return all(any(ch == x for x in it) for ch in shorter)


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


def _shared_edge_punctuation_removed(canonical: str, variant: str) -> tuple[str, str]:
    """
    ViLexNorm often contains pairs such as 'được,' -> 'đc,'.
    Attached punctuation is not part of the transformation mechanism,
    so compare the lexical cores.
    """
    return strip_outer_punctuation(canonical), strip_outer_punctuation(variant)


def _exact_missing_diacritics(canonical: str, variant: str) -> bool:
    if not canonical or not variant:
        return False
    return (
        _casefold(remove_vietnamese_diacritics(canonical))
        == _casefold(variant)
        and _casefold(canonical) != _casefold(variant)
    )


def _exact_spacing_only(canonical: str, variant: str) -> bool:
    c = _casefold(canonical)
    v = _casefold(variant)
    if c == v:
        return False
    return re.sub(r"\s+", "", c) == re.sub(r"\s+", "", v)


def _exact_key_dup(canonical: str, variant: str) -> bool:
    """
    KEY_DUP v1:
    duplicate the final alphabetic grapheme once.
    For accented final vowels, append the unaccented base letter:
    quá -> quáa.
    """
    c = _casefold(canonical)
    v = _casefold(variant)
    last = _last_alpha(c)
    if not last:
        return False
    return v == c + _casefold(_base_letter(last))


def _exact_elongation_v1(canonical: str, variant: str) -> bool:
    """
    Elongation v1:
    append exactly +3 copies of the final alphabetic base grapheme.
    """
    c = _casefold(canonical)
    v = _casefold(variant)
    last = _last_alpha(c)
    if not last:
        return False
    base = _casefold(_base_letter(last))
    return v == c + base * 3


def _final_repeat_info(text: str) -> tuple[str, str, int] | None:
    """
    Return (collapsed_once, repeated_base, run_length) for a final repeated
    alphabetic run of length >= 2. This is used only to flag mixed/non-v1 cases.
    """
    text = _casefold(text)
    if len(text) < 2 or not text[-1].isalpha():
        return None

    base = _casefold(_base_letter(text[-1]))
    i = len(text) - 1
    run = 0
    while i >= 0 and text[i].isalpha() and _casefold(_base_letter(text[i])) == base:
        run += 1
        i -= 1

    if run < 2:
        return None

    collapsed = text[: i + 1] + text[i + 1]
    return collapsed, base, run


def _is_obfuscation_sep(canonical: str, variant: str) -> bool:
    if not any(sep in variant for sep in OBFUSCATION_SEPARATORS):
        return False

    cleaned = variant
    for sep in OBFUSCATION_SEPARATORS:
        cleaned = cleaned.replace(sep, "")

    return _casefold(cleaned) == _casefold(canonical)


def _is_obfuscation_mask(canonical: str, variant: str) -> bool:
    c = _casefold(canonical)
    v = _casefold(variant)

    if len(c) != len(v):
        return False

    diff = 0
    for cc, vv in zip(c, v):
        if cc == vv:
            continue
        if vv in OBFUSCATION_MASKS:
            diff += 1
        else:
            return False
    return diff == 1


def _is_obfuscation_sub(canonical: str, variant: str) -> bool:
    """
    Conservative OBF_SUB detector:
    exactly one aligned character is replaced by a digit or non-letter symbol.
    This intentionally does not classify drastic mappings such as không -> 0.
    """
    c = _casefold(canonical)
    v = _casefold(variant)

    if len(c) != len(v):
        return False

    diff = 0
    for cc, vv in zip(c, v):
        if cc == vv:
            continue
        if vv.isdigit() or (not vv.isalpha() and not vv.isspace()):
            diff += 1
        else:
            return False
    return diff == 1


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
    chars = list(str(token))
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


def _exact_key_ime(canonical: str, variant: str) -> bool:
    if " " in canonical.strip() or " " in variant.strip():
        return False
    return _casefold(vietnamese_to_telex_raw(canonical)) == _casefold(variant)


def _abbreviation_candidate(canonical: str, variant: str) -> bool:
    """
    High-precision abbreviation heuristic.

    It only auto-proposes Abbreviation when the variant is clearly shorter
    and its letters can be read as a compressed subsequence of the canonical
    representation. Ambiguous social spellings are left for review.
    """
    if not _letters_only(canonical) or not _letters_only(variant):
        return False

    c = _compact(remove_vietnamese_diacritics(canonical))
    v = _compact(remove_vietnamese_diacritics(variant))

    if not c or not v or len(v) >= len(c):
        return False

    ratio = len(v) / len(c)

    # Conservative boundary: mappings such as không -> hong (4/5) should
    # not be auto-labelled abbreviation just because they are subsequences.
    if ratio > 0.65:
        return False

    return _is_subsequence(v, c)


def _teencode_candidate(canonical: str, variant: str) -> bool:
    """
    Broad candidate proposal, not a final label.

    Only one-token alphabetic mappings with similar lengths reach this branch.
    They must still be human reviewed before entering teencode.yaml.
    """
    if len(canonical.split()) != 1 or len(variant.split()) != 1:
        return False
    if not canonical.isalpha() or not variant.isalpha():
        return False

    c = _compact(remove_vietnamese_diacritics(canonical))
    v = _compact(remove_vietnamese_diacritics(variant))

    if not c or not v:
        return False

    ratio = len(v) / len(c)
    return 0.55 <= ratio <= 1.50


def classify_mapping(canonical: str, variant: str) -> Classification:
    canonical, variant = _shared_edge_punctuation_removed(canonical, variant)
    c_key = _casefold(canonical)
    v_key = _casefold(variant)

    if not canonical or not variant:
        return Classification("Needs Review", "EMPTY_LEXICAL_CORE", "low")

    if c_key == v_key:
        return Classification("Ignore", "NO_CHANGE_AFTER_NORMALIZATION", "high")

    # Explicit Operational Rules v1 examples take precedence.
    if (c_key, v_key) in TEENCODE_SEED:
        return Classification("Teencode Candidate", "FROZEN_RULE_V1_TEENCODE_EXAMPLE", "high")

    if (c_key, v_key) in ABBREVIATION_SEED:
        return Classification("Abbreviation Candidate", "FROZEN_RULE_V1_ABBREVIATION_EXAMPLE", "high")

    # Deterministic/high-precision mechanisms.
    if _exact_spacing_only(canonical, variant):
        return Classification("Spacing Manipulation", "WHITESPACE_ONLY_DIFFERENCE", "high")

    if _exact_missing_diacritics(canonical, variant):
        return Classification("Missing Diacritics", "FULL_DIACRITIC_STRIPPING_MATCH", "high")

    if _exact_key_ime(canonical, variant):
        return Classification("Keyboard Error", "KEY_IME_TELEX_RAW_MATCH", "high")

    if _exact_key_dup(canonical, variant):
        return Classification("Keyboard Error", "KEY_DUP_FINAL_GRAPHEME_PLUS_1", "high")

    if _exact_elongation_v1(canonical, variant):
        return Classification("Elongation", "ELONGATION_FINAL_GRAPHEME_PLUS_3", "high")

    if _is_obfuscation_sep(canonical, variant):
        return Classification("Obfuscation", "OBF_SEP_SEPARATOR_INSERTION", "high")

    if _is_obfuscation_mask(canonical, variant):
        return Classification("Obfuscation", "OBF_MASK_SINGLE_POSITION", "high")

    if _is_obfuscation_sub(canonical, variant):
        return Classification("Obfuscation", "OBF_SUB_SINGLE_SYMBOL_OR_DIGIT", "medium")

    # Detect repeated-tail cases that are not pure v1 transformations.
    repeat = _final_repeat_info(variant)
    if repeat is not None:
        collapsed, _, run_len = repeat
        c = _casefold(canonical)
        c_no_diac = _casefold(remove_vietnamese_diacritics(canonical))

        if collapsed == c_no_diac and collapsed != c:
            return Classification(
                "Mixed",
                f"MISSING_DIACRITICS_PLUS_FINAL_REPEAT_RUN_{run_len}",
                "medium",
            )

        if collapsed != c:
            return Classification(
                "Mixed",
                f"NON_CANONICAL_BASE_PLUS_FINAL_REPEAT_RUN_{run_len}",
                "medium",
            )

        return Classification(
            "Needs Review",
            f"REPEAT_LENGTH_OUTSIDE_V1_RUN_{run_len}",
            "medium",
        )

    # Conservative abbreviation proposal.
    if _abbreviation_candidate(canonical, variant):
        return Classification("Abbreviation Candidate", "SHORTENING_SUBSEQUENCE_HEURISTIC", "medium")

    # Remaining same-token social respellings are Teencode candidates only,
    # never automatically approved.
    if _teencode_candidate(canonical, variant):
        return Classification("Teencode Candidate", "SINGLE_TOKEN_SOCIAL_RESPELLING_CANDIDATE", "low")

    return Classification("Needs Review", "NO_HIGH_PRECISION_RULE_MATCH", "low")


def classify_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    required = {"canonical", "variant"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    out = df.copy()

    classes = [
        classify_mapping(str(c), str(v))
        for c, v in zip(out["canonical"], out["variant"])
    ]

    out["proposed_phenomenon"] = [x.proposed_phenomenon for x in classes]
    out["classification_reason"] = [x.classification_reason for x in classes]
    out["auto_confidence"] = [x.auto_confidence for x in classes]

    # This stage is only automatic pre-classification.
    # Human decisions are intentionally NOT written as approved/rejected.
    out["review_status"] = "unreviewed"

    if "note" not in out.columns:
        out["note"] = ""

    return out
