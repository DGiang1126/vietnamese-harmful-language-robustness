"""Opt-in structural proposals, independent of the frozen Spacing v1 detector."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unicodedata

import regex

from src.eligibility.candidate_utils import (
    excluded_special_token_spans, overlaps_excluded_span, token_spans,
)
from src.perturbations.keyboard import TONE_TO_TELEX, is_encodable_vietnamese_token
from src.perturbations.spacing_structural_v2 import GRAPHEME, SpaceEdit


POLICY_VERSION = "spacing-structural-v2"
PHENOMENON = "spacing_manipulation"
Span = tuple[int, int]
Segmenter = Callable[[str], Sequence[str]]

_WEB_TOKEN = regex.compile(
    r"[^\s<>@]+@[^\s<>@]+"
    r"|\b[a-z][a-z0-9+.-]*://[^\s<>]+"
    r"|\b(?:[\p{L}\p{N}\p{M}]+(?:-[\p{L}\p{N}\p{M}]+)*\.)+"
    r"[a-z]{2,}(?!\w)(?:[/:?#][^\s<>]*)?",
    re.IGNORECASE,
)
_JOINERS = frozenset("-‐‑'’/\\@#")
_ONSETS = ("ngh", "ch", "gh", "gi", "kh", "ng", "nh", "ph", "qu", "th", "tr",
           *"bcdđghklmnpqrstvx", "")
_OPEN_RHYMES = frozenset((
    "a e ê i o ô ơ u ư y ai ao au ay âu ây eo êu ia iêu iu oa oai oao oay "
    "oe oeo oi ôi ơi ua uai uây uê uêu ui uôi uơ uy uya uyu ưa ưi ưu ươi ươu yêu"
).split())
_CLOSED_NUCLEI = frozenset("a ă â e ê i iê o oa oă oe ô ơ u uâ uê uô uy uyê ư ươ yê".split())
_CODAS = ("ch", "ng", "nh", "c", "m", "n", "p", "t")


@dataclass(frozen=True)
class CandidateSource:
    source_id: str
    original_text: str
    label: str | int


@dataclass(frozen=True)
class SplitVariant:
    variant_id: str
    edit: SpaceEdit
    replacement: str


@dataclass(frozen=True)
class SplitPosition:
    position_id: str
    span: Span
    variants: tuple[SplitVariant, ...]


@dataclass(frozen=True)
class MergeBoundary:
    position_id: str
    boundary_type: str
    group_id: str
    group_span: Span
    edit: SpaceEdit


@dataclass(frozen=True)
class MergeGroup:
    group_id: str
    span: Span
    variant_id: str
    replacement: str
    boundaries: tuple[MergeBoundary, ...]


@dataclass(frozen=True)
class SplitCandidates:
    source: CandidateSource
    positions: tuple[SplitPosition, ...]
    profile: str = "SPLIT"
    policy_version: str = POLICY_VERSION
    status: str = "candidate"


@dataclass(frozen=True)
class MergeCandidates:
    source: CandidateSource
    groups: tuple[MergeGroup, ...]
    boundaries: tuple[MergeBoundary, ...]
    profile: str
    policy_version: str = POLICY_VERSION
    status: str = "candidate"


class SegmentationUnavailable(RuntimeError):
    """The explicitly supplied local segmenter cannot run."""


class SegmentationAlignmentError(ValueError):
    """Segmentation did not account for the exact original text."""


def local_vncorenlp(install_dir: str | Path) -> Segmenter:
    """Construct a local-only VnCoreNLP 1.2 wseg CLI adapter."""
    root = Path(install_dir).resolve()
    jar = root / "VnCoreNLP-1.2.jar"
    resources = (jar, root / "models/wordsegmenter/wordsegmenter.rdr",
                 root / "models/wordsegmenter/vi-vocab")
    java = shutil.which("java")
    missing = [str(path) for path in resources if not path.is_file()]
    if not java:
        missing.append("Java executable on PATH")
    if missing:
        raise SegmentationUnavailable("Missing local VnCoreNLP dependencies: " + ", ".join(missing))

    def segment(original_text: str) -> Sequence[str]:
        try:
            with TemporaryDirectory() as temporary:
                source = Path(temporary) / "input.txt"
                output = Path(temporary) / "output.txt"
                source.write_bytes(original_text.encode("utf-8"))
                process = subprocess.run(
                    [java, "-Xmx2g", "-jar", str(jar), "-fin", str(source),
                     "-fout", str(output), "-annotators", "wseg"],
                    cwd=root, capture_output=True, check=True, timeout=60,
                )
                # Vocabulary initialization can print an exception and continue.
                if b"Exception" in process.stderr or b"Error" in process.stderr:
                    raise SegmentationUnavailable("VnCoreNLP reported a runtime or model error")
                rows = output.read_text(encoding="utf-8")
        except (OSError, subprocess.SubprocessError, UnicodeError) as error:
            raise SegmentationUnavailable("Local VnCoreNLP wseg failed") from error

        sentences = []
        for block in re.split(r"\n\s*\n", rows.strip()):
            if not block:
                continue
            words = []
            for index, row in enumerate(block.splitlines(), start=1):
                columns = row.split("\t")
                # The 1.2 JAR emits an extra tab after the unset dependency head.
                if columns[2:] == ["_", "_", "_", "", "_"]:
                    del columns[5]
                if len(columns) != 6 or columns[0] != str(index) or not columns[1]:
                    raise SegmentationUnavailable("Unexpected VnCoreNLP wseg output")
                words.append(columns[1])
            sentences.append(" ".join(words))
        return sentences

    return segment


def _id(source: CandidateSource, kind: str, start: int, end: int) -> str:
    identity = json.dumps([POLICY_VERSION, source.source_id, kind, start, end], ensure_ascii=False)
    return "spv2_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _review_fingerprint(source: CandidateSource) -> str:
    evidence = json.dumps([source.original_text, source.label], ensure_ascii=False)
    return hashlib.sha256(evidence.encode("utf-8")).hexdigest()


def _spelling_matches(surface: str) -> bool:
    nfc = unicodedata.normalize("NFC", surface)
    if not is_encodable_vietnamese_token(nfc):
        return False
    nfd = unicodedata.normalize("NFD", nfc.lower())
    tone = next((char for char in nfd if char in TONE_TO_TELEX), "")
    spelling = unicodedata.normalize("NFC", "".join(c for c in nfd if c not in TONE_TO_TELEX))
    for onset in _ONSETS:
        if not spelling.startswith(onset):
            continue
        rhyme = spelling[len(onset):]
        if onset == "gi" and (not rhyme or rhyme[0] not in "aăâeêioôơuưy"):
            rhyme = "i" + rhyme  # gì, gìn
        front = rhyme.startswith(("e", "ê", "i", "y"))
        if (onset in {"c", "g", "ng"} and front
                or onset in {"k", "gh", "ngh"} and not front
                or onset == "q"):
            continue
        if rhyme in _OPEN_RHYMES:
            return True
        for coda in _CODAS:
            if (rhyme.endswith(coda) and rhyme[:-len(coda)] in _CLOSED_NUCLEI
                    and (coda in {"m", "n", "ng", "nh"} or tone in {"\u0301", "\u0323"})):
                return True
    return False


def _source_geometry(source: CandidateSource, protected_spans: Iterable[Span]):
    if (not isinstance(source.source_id, str) or not source.source_id
            or source.source_id != source.source_id.strip() or "|" in source.source_id):
        raise ValueError("Malformed source_id")
    if (type(source.label) not in (int, str)
            or str(source.label) not in {"0", "1", "2", "CLEAN", "OFFENSIVE", "HATE"}):
        raise ValueError("Invalid ViHSD label")
    text = source.original_text
    if not isinstance(text, str):
        raise ValueError("original_text must be a string")
    edges = {0, *(match.end() for match in GRAPHEME.finditer(text))}
    supplied = list(protected_spans)
    if any(type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text)
           for start, end in supplied):
        raise ValueError("Invalid protected span")
    exclusions = [*supplied, *excluded_special_token_spans(text),
                  *(match.span() for match in _WEB_TOKEN.finditer(text))]
    runs = tuple(token_spans(text))
    accepted = set()
    for index, (start, end) in enumerate(runs):
        surface = text[start:end]
        before, after = text[start - 1] if start else "", text[end:end + 1]
        if (start not in edges or end not in edges
                or overlaps_excluded_span(start, end, exclusions)
                or any(c in _JOINERS or (not c.isspace() and unicodedata.category(c)[0] in "CM")
                       for c in before + after)
                or not _spelling_matches(surface)):
            continue
        if surface != surface.lower():
            following = runs[index + 1] if index + 1 < len(runs) else None
            adjacent_capitals = (following is not None and text[following[0]].isupper()
                                 and text[end:following[0]].isspace())
            # A lone initial capital can be sentence casing. Name runs,
            # other capitalized tokens and all-uppercase runs are ambiguous.
            if (index != 0 or adjacent_capitals or surface.isupper()
                    or surface[1:] != surface[1:].lower()):
                continue
        accepted.add((start, end))
    return edges, runs, accepted, exclusions


def detect_split_candidates(
    source: CandidateSource, *, protected_spans: Iterable[Span] = (),
) -> SplitCandidates:
    edges, runs, accepted, _ = _source_geometry(source, protected_spans)
    text = source.original_text
    fingerprint = _review_fingerprint(source)
    positions = []
    for start, end in runs:
        if (start, end) not in accepted:
            continue
        offsets = [offset for offset in range(end - 1, start, -1) if offset in edges]
        if len(offsets) < 2:
            continue
        variants = tuple(
            SplitVariant(_id(source, f"split_variant:{fingerprint}", offset, offset),
                         SpaceEdit(offset, offset, " "), text[start:offset] + " " + text[offset:end])
            for offset in offsets[:2]
        )
        positions.append(SplitPosition(_id(source, "split_position", start, end), (start, end), variants))
    return SplitCandidates(source, tuple(positions))


def _align(text: str, sentences: Sequence[str], edges: set[int], runs: Sequence[Span]):
    """Consume every non-whitespace character exactly once, without resync."""
    if not isinstance(sentences, Sequence) or isinstance(sentences, (str, bytes)):
        raise SegmentationAlignmentError("Expected a sequence of segmented sentence strings")
    interior = {i for start, end in runs for i in range(start + 1, end)}
    cursor = 0
    for sentence_index, sentence in enumerate(sentences):
        if not isinstance(sentence, str):
            raise SegmentationAlignmentError("Expected a segmented sentence string")
        for word in sentence.split():
            while cursor < len(text) and text[cursor].isspace():
                cursor += 1
            # Literal underscores take precedence over segmentation markers.
            components = [word] if text.startswith(word, cursor) else word.split("_")
            spans = []
            for index, component in enumerate(components):
                if index:
                    gap_start = cursor
                    while cursor < len(text) and text[cursor].isspace():
                        cursor += 1
                    if cursor == gap_start:
                        raise SegmentationAlignmentError("Missing original gap inside segmented word")
                end = cursor + len(component)
                if (not component or not text.startswith(component, cursor)
                        or cursor not in edges or end not in edges or cursor in interior or end in interior):
                    raise SegmentationAlignmentError(f"Cannot align segmented word at original offset {cursor}")
                spans.append((cursor, end))
                cursor = end
            yield sentence_index, tuple(spans)
    if text[cursor:].strip():
        raise SegmentationAlignmentError(f"Unconsumed original text at offset {cursor}")


def _boundary(source: CandidateSource, kind: str, group_id: str, span: Span, offset: int):
    return MergeBoundary(_id(source, kind, offset, offset + 1), kind, group_id, span,
                         SpaceEdit(offset, offset + 1, ""))


def detect_merge_candidates(
    source: CandidateSource, *, segmenter: Segmenter | None = None,
    cross_word_stress: bool = False, protected_spans: Iterable[Span] = (),
) -> MergeCandidates:
    if type(cross_word_stress) is not bool:
        raise ValueError("cross_word_stress must be an explicit boolean")
    if segmenter is None:
        raise SegmentationUnavailable("MERGE requires an explicit local VnCoreNLP/RDR segmenter")
    edges, runs, accepted, exclusions = _source_geometry(source, protected_spans)
    text = source.original_text
    fingerprint = _review_fingerprint(source)
    words = tuple(_align(text, segmenter(text), edges, runs))
    groups, boundaries = [], []
    previous = None
    for sentence_index, spans in words:
        if not all(span in accepted for span in spans):
            previous = None
            continue
        offsets = tuple(end for (_, end), (start, _) in zip(spans, spans[1:])
                        if text[end:start] == " " and not overlaps_excluded_span(end, start, exclusions))
        if len(offsets) != len(spans) - 1:
            previous = None
            continue
        start, end = spans[0][0], spans[-1][1]
        if cross_word_stress and previous is not None:
            prev_sentence, prev_start, prev_end = previous
            if (prev_sentence == sentence_index and text[prev_end:start] == " "
                    and not overlaps_excluded_span(prev_end, start, exclusions)):
                span = (prev_start, end)
                group_id = _id(source, "cross_group", *span)
                boundaries.append(_boundary(source, "CROSS_WORD", group_id, span, prev_end))
        previous = sentence_index, start, end
        if not offsets:
            continue
        span = (start, end)
        group_id = _id(source, "intra_group", *span)
        internal = tuple(_boundary(source, "INTRA_WORD", group_id, span, offset) for offset in offsets)
        if spans != runs:
            variant_id = _id(source, f"merge_variant:{fingerprint}", *span)
            replacement = "".join(text[start:end] for start, end in spans)
            groups.append(MergeGroup(group_id, span, variant_id, replacement, internal))
            boundaries.extend(internal)
        elif cross_word_stress:
            boundaries.extend(internal)
    profile = "MERGE_CROSS_WORD" if cross_word_stress else "MERGE_INTRA_WORD"
    return MergeCandidates(source, tuple(groups), tuple(boundaries), profile)
