"""V7-only occurrence guards. Never clean text or change mapping eligibility."""
from __future__ import annotations

import hashlib
import re
import unicodedata as U

import regex

from . import obf_whole_span_policy as pm001
from . import obf_post_lexical_policy as previous
from .candidate_utils import excluded_special_token_spans, overlaps_excluded_span

POLICY_VERSION = "PM004_UNICODE_LOCAL_GUARDS_V7_20261025"


def word(char):
    return bool(char) and (char.isalnum() or char == "_" or U.category(char).startswith("M"))


def span_safe(start, end, bounds):
    return start in bounds and end in bounds and start < end


def source_plan(raw, targets):
    """Prove the coordinate model before any inherited detector runs.

    Unsafe proposed spans are diagnostic shadows only. They can suppress a
    nested match but never create a positive alias or generate a variant.
    """
    if any(0xD800 <= ord(c) <= 0xDFFF for c in raw):
        return dict(blocked_reason="UNPAIRED_SURROGATE_NOT_UTF8_REPRESENTABLE",
                    input_unicode_escape=raw.encode("unicode_escape").decode("ascii"))
    try:
        text, bounds = pm001.coordinate_map(raw)
    except ValueError as error:
        if str(error) != "NFC normalization crosses mapped grapheme boundaries":
            raise
        return dict(blocked_reason="NFC_CROSSES_VERIFIED_GRAPHEME_MAP",
                    input_unicode_escape=raw.encode("unicode_escape").decode("ascii"))
    hits = {(h["start"], h["end"], h["target_id"]): dict(h, boundary_unsafe=False, boundary_reasons=[])
            for h in pm001.exact_matches(text, targets)}
    excluded = excluded_special_token_spans(text)

    def add_shadow(start, end, target, surface, reason):
        if overlaps_excluded_span(start, end, excluded):
            return
        k = (start, end, target["target_id"])
        h = hits.setdefault(k, dict(start=start, end=end, target_id=target["target_id"],
                                    matched_surface=text[start:end], aliases=[surface],
                                    boundary_unsafe=False, boundary_reasons=[]))
        h["boundary_unsafe"] = True
        if reason not in h["boundary_reasons"]:
            h["boundary_reasons"].append(reason)

    # Exact surfaces with an unsafe adjoining extended grapheme. A combining
    # mark may be inspected for a HOLD shadow; it is never a positive boundary.
    for t in targets:
        for surface in t["surface_aliases"]:
            for m in re.finditer(re.escape(surface), text, flags=re.IGNORECASE):
                s, e = m.span()
                if previous.key(m.group()) != previous.key(surface) or span_safe(s, e, bounds):
                    continue
                left, right = text[s-1:s], text[e:e+1]
                if word(left) and not (U.category(left).startswith("M") and s not in bounds):
                    continue
                if word(right) and not (U.category(right).startswith("M") and e not in bounds):
                    continue
                add_shadow(s, e, t, surface, "EXTENDED_GRAPHEME_ENDPOINT_UNSAFE")

    # V5's flexible diagnostic phrase matcher must not be invoked on an unsafe
    # span, even when v6's stricter positive whole-span matcher would reject it.
    multi = {s:t for t in targets if t["scope"] != "SINGLE_TOKEN" for s in t["surface_aliases"]}
    for s, e, surface in previous.phrase_spans(text, multi):
        if not span_safe(s, e, bounds):
            add_shadow(s, e, multi[surface], surface, "UNSAFE_INHERITED_DIAGNOSTIC_ENDPOINT")

    # T002 inside a reviewed surface: negative-only, closed two-character set.
    # No modified/cleaned source is built or passed to an operator. The literal
    # format-interrupted span is unapproved and held, not matched as a new alias.
    if "\u200c" in text or "\u200d" in text:
        for t in targets:
            for surface in t["surface_aliases"]:
                pattern = "[\u200c\u200d]*".join(re.escape(c) for c in surface)
                for m in re.finditer(pattern, text, flags=re.IGNORECASE):
                    if not any(c in m.group() for c in "\u200c\u200d"):
                        continue
                    s, e = m.span()
                    if (s and word(text[s-1])) or (e < len(text) and word(text[e])):
                        continue
                    add_shadow(s, e, t, surface, "UNAPPROVED_FORMAT_INTERRUPTED_SURFACE")
    for h in hits.values():
        if not span_safe(h["start"], h["end"], bounds):
            h["boundary_unsafe"] = True
            if "EXTENDED_GRAPHEME_ENDPOINT_UNSAFE" not in h["boundary_reasons"]:
                h["boundary_reasons"].append("EXTENDED_GRAPHEME_ENDPOINT_UNSAFE")
        elif not h["boundary_unsafe"] and any(i not in bounds for i in range(h["start"], h["end"]+1)):
            # Reviewed targets consist of NFC Vietnamese codepoint graphemes
            # and literal spaces. Every possible component/edit endpoint is
            # proved before inherited generation or slicing is invoked.
            h["boundary_unsafe"] = True
            h["boundary_reasons"].append("COMPONENT_OR_EDIT_COORDINATES_UNSAFE")
    unsafe = [h for h in hits.values() if h["boundary_unsafe"]]
    resolved, overlaps = pm001.resolve_overlaps(list(hits.values()))
    return dict(text=text, bounds=bounds, hits=resolved, overlaps=overlaps,
                unsafe=unsafe, blocked_reason=None)


def local_hold(sid, raw, plan, hit, reason=None):
    """Unknown raw endpoints stay unknown; never snap into a valid position."""
    text, bounds = plan["text"], plan["bounds"]
    s, e = hit["start"], hit["end"]
    clusters = [dict(start=m.start(), end=m.end(), codepoints=[f"U+{ord(c):04X}" for c in m.group()])
                for m in regex.finditer(r"\X", text)
                if m.start() < s < m.end() or m.start() < e < m.end()]
    return dict(source_id=sid, target_id=hit["target_id"],
        technical_disposition="HOLD_TECHNICAL", diagnostic_status="BOUNDARY_UNSAFE",
        reasons=hit["boundary_reasons"] + ([reason] if reason else []),
        proposed_parent_start_char=s, proposed_parent_end_char=e,
        verified_raw_start_char=bounds.get(s), verified_raw_end_char=bounds.get(e),
        raw_endpoints_fully_proven=span_safe(s, e, bounds),
        positive_match=False, physical_position_id=None, emitted=False,
        proposed_surface_unicode_escape=text[s:e].encode("unicode_escape").decode("ascii"),
        boundary_clusters=clusters, match_status=hit["match_status"],
        winner_id=hit.get("winner_id"), winner_start=hit.get("winner_start"), winner_end=hit.get("winner_end"),
        input_sha256=hashlib.sha256(raw.encode()).hexdigest(),
        nfc_sha256=hashlib.sha256(text.encode()).hexdigest(),
        input_codepoints=[f"U+{ord(c):04X}" for c in raw],
        offset_domain="NFC_PYTHON_CODEPOINTS_HALF_OPEN_PROPOSED_NOT_ELIGIBLE",
        policy_version=POLICY_VERSION, contextual_validation="NOT_QUEUED",
        human_contextual_approved=False, Stage_C_applied=False)
