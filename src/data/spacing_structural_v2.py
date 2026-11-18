"""Synthetic-testable Part 1 and severity helpers for candidate Spacing v2."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import hashlib

from src.data.c3_part1_builder import SELECTION_VERSION, selection_for
from src.eligibility.spacing_structural_v2 import (
    CandidateSource, MergeCandidates, PHENOMENON, Span, SplitCandidates,
)
from src.perturbations.spacing_structural_v2 import SpaceEdit, apply_space_edits


SEVERITY_PROTOCOL = "part2-spacing-structural-v2"
CandidatePool = SplitCandidates | MergeCandidates


@dataclass(frozen=True)
class ReviewedVariantPreview:
    variant_id: str
    edits: tuple[SpaceEdit, ...]
    perturbed_text: str


@dataclass(frozen=True)
class SinglePositionPreview:
    source: CandidateSource
    profile: str
    position_id: str
    span: Span
    variants: tuple[ReviewedVariantPreview, ...]
    position_count: int
    selection_key: str
    selection_hash_sha256: str
    selected_index: int
    selection_version: str = SELECTION_VERSION
    integration_status: str = "HOLD_FOR_OWNER"


def select_single_position(
    pool: CandidatePool, *, approved_variant_ids: Iterable[str],
) -> SinglePositionPreview | None:
    """Preview one subtype after explicit review; no official partition is inferred."""
    if isinstance(pool, SplitCandidates):
        units = [
            (position.span, position.position_id,
             tuple((variant.variant_id, (variant.edit,)) for variant in position.variants))
            for position in pool.positions
        ]
    elif isinstance(pool, MergeCandidates) and pool.profile == "MERGE_INTRA_WORD":
        units = [(group.span, group.group_id,
                  ((group.variant_id, tuple(boundary.edit for boundary in group.boundaries)),))
                 for group in pool.groups]
    else:
        raise ValueError("Single-position preview requires SPLIT or MERGE_INTRA_WORD")

    approved = set(approved_variant_ids)
    known = {variant_id for _, _, variants in units for variant_id, _ in variants}
    if approved - known:
        raise ValueError("Review IDs must belong to this source and profile")
    reviewed = []
    for span, position_id, variants in units:
        retained = tuple((variant_id, edits) for variant_id, edits in variants if variant_id in approved)
        if retained:
            reviewed.append((span, position_id, retained))
    if not reviewed:
        return None
    reviewed.sort(key=lambda unit: (unit[0], unit[1]))
    key, digest, index = selection_for(pool.source.source_id, PHENOMENON, len(reviewed))
    span, position_id, retained = reviewed[index]
    variants = tuple(ReviewedVariantPreview(variant_id, edits,
                                            apply_space_edits(pool.source.original_text, edits))
                     for variant_id, edits in retained)
    return SinglePositionPreview(pool.source, pool.profile, position_id, span, variants,
                                 len(reviewed), key, digest, index)


@dataclass(frozen=True)
class SeverityLevel:
    level: str
    position_ids: tuple[str, ...]
    edits: tuple[SpaceEdit, ...]
    perturbed_text: str
    k: int
    actual_severity: float
    variant_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SeverityPreview:
    source: CandidateSource
    profile: str
    status: str
    position_count: int
    selected_position_count: int
    levels: tuple[SeverityLevel, ...] = ()
    protocol: str = SEVERITY_PROTOCOL
    variant_basis: str = "technical_candidates"


def build_severity_preview(pool: CandidatePool) -> SeverityPreview:
    """Generate candidate-only 1/2/4 levels for mechanical QA."""
    if isinstance(pool, SplitCandidates):
        positions = _split_severity_positions(pool)
    elif isinstance(pool, MergeCandidates):
        positions = [(b.position_id, (b.edit.start_char, b.edit.end_char), b.edit, None)
                     for b in pool.boundaries]
    else:
        raise ValueError("Severity requires a single SPLIT or MERGE profile")
    return _build_severity(pool, positions, variant_basis="technical_candidates",
                           success_status="candidate")


def build_reviewed_split_severity(
    pool: SplitCandidates, *, approved_variant_ids: Iterable[str],
) -> SeverityPreview:
    """Use only supplied Human-validated occurrence variants.

    Every combined sentence still requires its own Human Validation.
    """
    if not isinstance(pool, SplitCandidates):
        raise ValueError("Reviewed SPLIT severity requires a SPLIT candidate pool")
    approved = set(approved_variant_ids)
    known = {variant.variant_id for position in pool.positions for variant in position.variants}
    if approved - known:
        raise ValueError("Review IDs must belong to this source and SPLIT candidate pool")
    return _build_severity(pool, _split_severity_positions(pool, approved),
                           variant_basis="human_validated_variants",
                           success_status="pending_sentence_validation")


def _split_severity_positions(pool, approved=None):
    positions = []
    for position in pool.positions:
        for variant in position.variants:
            if approved is None or variant.variant_id in approved:
                positions.append((position.position_id, position.span, variant.edit, variant.variant_id))
                break
    return positions


def _build_severity(pool, positions, *, variant_basis, success_status):

    def rank(position):
        position_id, span, _, _ = position
        key = f"{pool.source.source_id}|{SEVERITY_PROTOCOL}|{pool.profile}|{position_id}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest(), span, position_id

    e = len({position_id for position_id, _, _, _ in positions})
    selected = []
    for position in sorted(positions, key=rank):
        _, (start, end), _, _ = position
        if any(start < other_end and other_start < end for _, (other_start, other_end), _, _ in selected):
            continue
        selected.append(position)
        if len(selected) == 4:
            break
    if len(selected) < 4:
        return SeverityPreview(pool.source, pool.profile, "insufficient_positions", e, len(selected),
                               variant_basis=variant_basis)

    levels = []
    for level, k in (("low", 1), ("medium", 2), ("high", 4)):
        ids, _, edits, variant_ids = zip(*selected[:k])
        levels.append(SeverityLevel(level, ids, edits, apply_space_edits(pool.source.original_text, edits),
                                    k, k / e, tuple(vid for vid in variant_ids if vid is not None)))
    return SeverityPreview(pool.source, pool.profile, success_status, e, len(selected), tuple(levels),
                           variant_basis=variant_basis)
