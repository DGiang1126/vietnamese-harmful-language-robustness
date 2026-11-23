"""C5 position selection and recipe replay against the frozen C3 contracts."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import combinations, product
import json
import re
from unicodedata import normalize

from src.eligibility.candidate_utils import excluded_special_token_spans, token_spans
from src.perturbations.spacing_structural_v2 import GRAPHEME

VERSION = "c5-c3-aligned-v1"
ASSUMPTION = "ASSUMED_LABEL_PRESERVATION"
OBF_RANK_VERSION = "part2-obf-ff-gf-k123-v1-proposed"


@dataclass(frozen=True)
class Profile:
    id: str
    phenomenon: str
    operator: str
    route: str = ""


PART1 = (
    Profile("teencode_v8", "teencode", "TEENCODE_V8"),
    Profile("abbreviation_v8", "abbreviation", "ABBREVIATION_V8"),
    Profile("missing_diacritics_v1", "missing_diacritics", "MD_STRIP_TOKEN"),
    Profile("keyboard_v1", "keyboard_error", "KEY_DUP_FINAL_ONCE+KEY_IME_TELEX_CANONICAL_RAW"),
    Profile("EL51", "elongation", "ELONG_FINAL_PLUS3"),
    Profile("OBF_v7", "obfuscation", "OBF_V7_SEALED"),
    Profile("Spacing_v2_SPLIT", "spacing_manipulation", "SPLIT"),
    Profile("Spacing_v2_MERGE", "spacing_manipulation", "MERGE_INTRA_WORD"),
)
PART2 = (
    Profile("TEENCODE_K123_v1", "teencode", "TEENCODE_V8"),
    Profile("ABBREVIATION_K123_v1", "abbreviation", "ABBREVIATION_V8"),
    Profile("MISSING_DIACRITICS_K123_v1", "missing_diacritics", "MD_STRIP_TOKEN"),
    Profile("KEYBOARD_IME_K123_v1", "keyboard_error", "KEY_IME_TELEX_CANONICAL_RAW", "KEY_IME"),
    Profile("EL_GENERAL_PLUS3_v1", "elongation", "EL_FROZEN_GENERALIZED_PLUS3"),
    *(Profile(f"OBF_FF_GF_{name}", "obfuscation", "OBF_V7_FF_GF", route) for name, route in
      (("SEP", "OBF_SEP"), ("LEET", "OBF_SUB_LEET"), ("MASK", "OBF_MASK"))),
    Profile("SPACING_SPLIT_K123_v1", "spacing_manipulation", "SPLIT"),
    Profile("MERGE_ANY_SPACE_v1", "spacing_manipulation", "MERGE_ANY_DELETE_ORIGINAL_U0020"),
)
PROFILES = {profile.id: profile for profile in (*PART1, *PART2)}


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Source:
    source_id: str
    label_id: int
    canonical: str

    def __post_init__(self):
        if (not re.fullmatch(r"(?:train|dev)_\d{6}", self.source_id)
                or type(self.label_id) is not int or self.label_id not in (0, 1, 2)
                or not isinstance(self.canonical, str) or not self.canonical.strip()):
            raise ValueError("Expected a reconciled TRAIN or DEV identity with a gold label and exact canonical")

    @property
    def canonical_sha256(self):
        return digest(self.canonical)


@dataclass(frozen=True, order=True)
class Binding:
    rule_id: str
    mapping_id: str = ""
    subtype: str = ""
    route: str = ""
    warnings: tuple[str, ...] = ()
    route_evidence: str = ""


@dataclass(frozen=True)
class Literal:
    replacement: str
    bindings: tuple[Binding, ...]

    @property
    def mapping_ids(self):
        return sorted({binding.mapping_id for binding in self.bindings if binding.mapping_id})


@dataclass(frozen=True)
class Position:
    id: str
    start: int
    end: int
    original: str
    literals: tuple[Literal, ...]
    origin: str = "F"
    holds: tuple[str, ...] = ()
    footprint: tuple[int, int] | None = None


@dataclass(frozen=True)
class Edit:
    position: Position
    literal: Literal


@dataclass(frozen=True)
class Recipe:
    source: Source
    profile: Profile
    edits: tuple[Edit, ...]
    rendered: str

    @property
    def k(self):
        return len(self.edits)

    @property
    def cell(self):
        return self.profile.phenomenon, self.source.label_id, self.k

    @property
    def id(self):
        return "c5r_" + digest(compact([VERSION, self.source.source_id, self.source.label_id,
                                      self.source.canonical_sha256, self.profile.id,
                                      [(edit.position.id, edit.literal.replacement) for edit in self.edits]]))

    def witness(self):
        return dict(recipe_id=self.id, source_id=self.source.source_id, label_id=self.source.label_id,
                    canonical_sha256=self.source.canonical_sha256, profile=self.profile.id,
                    operator=self.profile.operator, k=self.k, rendered_sha256=digest(self.rendered),
                    label_preservation=ASSUMPTION,
                    edits=[dict(position_id=e.position.id, start=e.position.start, end=e.position.end,
                                original=e.position.original, origin=e.position.origin,
                                replacement=e.literal.replacement, bindings=[asdict(b) for b in e.literal.bindings])
                           for e in self.edits])


def consolidate(positions):
    """Preserve distinct native positions and every emitting identity per literal."""
    groups = defaultdict(list)
    for position in positions:
        groups[position.id].append(position)
    result = []
    for pid, group in sorted(groups.items()):
        first = group[0]
        literals = defaultdict(set)
        holds = set()
        for p in group:
            if (p.start, p.end, p.original, p.origin, p.footprint) != (
                    first.start, first.end, first.original, first.origin, first.footprint):
                raise ValueError(f"Conflicting native position: {pid}")
            for literal in p.literals:
                literals[literal.replacement].update(literal.bindings)
            holds.update(p.holds)
        result.append(Position(pid, first.start, first.end, first.original,
                               tuple(Literal(text, tuple(sorted(bindings))) for text, bindings in sorted(literals.items())),
                               first.origin, tuple(sorted(holds)), first.footprint))
    return tuple(result)


def part1_key(source, track_id, position):
    key = f"{source.source_id}|{track_id}|{position.id}|part1-v2"
    return digest(key), position.start, position.end, position.id


def _compatible(positions):
    if len({p.id for p in positions}) != len(positions):
        return False
    bounds = sorted(p.footprint or (p.start, p.end) for p in positions)
    return all(left[1] <= right[0] for left, right in zip(bounds, bounds[1:]))


def _render(source, profile, edits):
    from src.data.c5b_coverage import exact_composition

    text = source.canonical
    info = sorted(edits, key=lambda e: (e.position.start, e.position.end))
    if not _compatible(tuple(e.position for e in info)):
        return None
    bounds = {0, *(match.end() for match in GRAPHEME.finditer(text))}
    spans = []
    for edit in info:
        p, literal = edit.position, edit.literal
        if literal not in p.literals or not literal.bindings or not (0 <= p.start < p.end <= len(text)):
            raise ValueError(f"Unbound edit for {source.source_id}/{p.id}")
        if text[p.start:p.end] != p.original or not {p.start, p.end} <= bounds:
            raise ValueError(f"Exact slice or original coordinate drift for {source.source_id}/{p.id}")
        spans.append((p.start, p.end, literal.replacement))
    if not spans:
        return text
    rendered = exact_composition(text, spans, bounds)
    if rendered is None:
        return None
    if profile.id in {"MISSING_DIACRITICS_K123_v1", "KEYBOARD_IME_K123_v1"}:
        new_positions = []
        shift = 0
        for start, end, literal in spans:
            new_positions.append((start + shift, start + shift + len(literal)))
            shift += len(literal) - (end - start)
        translated_shields = []
        for start, end in excluded_special_token_spans(text):
            delta = sum(len(literal) - (b - a) for a, b, literal in spans if b <= start)
            translated_shields.append((start + delta, end + delta))
        out_tokens = set(token_spans(rendered))
        if (not set(new_positions) <= out_tokens or len(out_tokens) != len(list(token_spans(text)))
                or translated_shields != excluded_special_token_spans(rendered)):
            return None
    return rendered


def select_part1(source, track, positions):
    """DEV rank one physical position, falling through only proven technical failures."""
    if track not in PART1:
        raise ValueError("Expected a Part1 track")
    for p in sorted(consolidate(positions), key=lambda p: part1_key(source, track.id, p)):
        recipes = []
        for literal in p.literals:
            edit = Edit(p, literal)
            result = _render(source, track, (edit,))
            if result is not None:
                recipes.append(Recipe(source, track, (edit,), result))
        if recipes:
            return tuple(recipes)
    return ()


def _position_key(source, profile, position):
    pid, sid = position.id, source.source_id
    geometry = position.start, position.end, pid
    if profile in PART2[:4]:
        return part1_key(source, PART1[PART2.index(profile)].id, position)
    if profile.id == "EL_GENERAL_PLUS3_v1":
        return position.origin != "F", *geometry
    if profile.route.startswith("OBF_"):
        return position.origin != "F", digest(f"{sid}|{profile.id}|{pid}|{OBF_RANK_VERSION}"), *geometry
    if profile.operator == "SPLIT":
        return digest(f"{sid}|part2-spacing-structural-v2|SPLIT|{pid}"), *geometry
    key = ["part2-merge-any-space-position-k123-v1", profile.id, sid, source.canonical_sha256, pid]
    return digest(compact(key)), *geometry


def _literal_key(source, profile, position, literal):
    if profile in PART2[:2]:
        namespace = ("part2-teencode-k123-alternative-surface-v1" if profile == PART2[0]
                     else "part2-abb-k123-alternative-surface-v1-proposed")
        track = PART1[PART2.index(profile)].id
        key = [namespace, track, source.source_id, position.id, literal.replacement, literal.mapping_ids]
        return digest(compact(key)), literal.replacement
    if profile.route.startswith("OBF_"):
        key = [OBF_RANK_VERSION, profile.id, source.source_id, position.id, literal.replacement]
        return digest(compact(key)), literal.replacement
    if profile.operator == "SPLIT":
        # Native priority 1 inserts at the rightmost admitted boundary.
        index = next((i for i in range(len(position.original))
                      if literal.replacement == position.original[:i] + " " + position.original[i:]), -1)
        return -index, literal.replacement
    return literal.replacement,


def _triples(source, condition, positions):
    ranked = sorted(positions, key=lambda p: _position_key(source, condition, p))
    if condition.id == "EL_GENERAL_PLUS3_v1" or condition.route.startswith("OBF_"):
        frozen = [p for p in ranked if p.origin == "F"]
        general = [p for p in ranked if p.origin == "G"]
        for count in (3, 2, 1, 0):
            for first in combinations(frozen, count):
                if _compatible(first):
                    remaining = [p for p in general if _compatible((*first, p))]
                    for tail in combinations(remaining, 3 - count):
                        yield (*first, *tail)
    else:
        yield from combinations(ranked, 3)


def _check_route(condition, positions):
    if condition.route and any(binding.subtype != condition.route for p in positions
                               for literal in p.literals for binding in literal.bindings):
        raise ValueError(f"Mixed or unsupported subtype for {condition.id}")


def find_quartet(source, condition, positions):
    """DEV. First compatible full quartet under frozen condition-specific priorities."""
    if condition not in PART2:
        raise ValueError("Expected a Part2 condition")
    eligible = tuple(p for p in consolidate(positions) if p.literals)
    _check_route(condition, eligible)
    for triple in _triples(source, condition, eligible):
        if not _compatible(triple):
            continue
        edits = tuple(Edit(p, min(p.literals, key=lambda lit: _literal_key(source, condition, p, lit)))
                      for p in triple)
        prefixes = tuple(_render(source, condition, edits[:k]) for k in range(4))
        if None not in prefixes and len(set(prefixes)) == 4:
            return tuple(Recipe(source, condition, edits[:k], text) for k, text in enumerate(prefixes))
    return ()


def iter_train_recipes(source, profile, positions, k):
    """Lazy, exhaustive legal recipe stream, independent of the DEV selector."""
    if (not source.source_id.startswith("train_") or k not in (1, 2, 3)
            or profile not in (PART1 if k == 1 else PART2)):
        raise ValueError("Invalid source or operator family for C5-A")
    admitted = tuple(p for p in consolidate(positions) if p.literals)
    _check_route(profile, admitted)
    for group in combinations(admitted, k):
        if not _compatible(group):
            continue
        for literals in product(*(p.literals for p in group)):
            edits = tuple(Edit(p, lit) for p, lit in zip(group, literals, strict=True))
            rendered = _render(source, profile, edits)
            if rendered is not None:
                yield Recipe(source, profile, edits, rendered)
