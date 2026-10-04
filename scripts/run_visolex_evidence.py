"""M10B: dictionary on Test 6680; official normalization on frozen Raw Pilot 200."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.canonical.visolex_evidence import (
    DictionaryLookup, combine, dictionary_rows, infer_one, load_inputs, sha256, write_csv,
)

OFFICIAL_COMMIT = "53c62c728eb07610fafdde25df86f0340069ec19"
CHECKPOINT_URL = "https://drive.google.com/file/d/1IsXKODNyhXhDBVlhdOPdsDH69flbmaSV/view"
CHECKPOINT_REL = "experiments/visobert/weakly_supervised_accent_0.0/student_best/final_model.pt"
CHECKPOINT_SHA256 = "b2309cb184b3361aea1c13583e6492bb76dd8a34b64b6e35569b233f9b9aa250"


def environment():
    versions = {}
    for name in ("torch", "transformers", "pandas", "numpy", "datasets", "sentencepiece"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    result = {"python": platform.python_version(), "executable": sys.executable,
              "platform": platform.platform(), "packages": versions}
    try:
        import torch
        result.update(cuda_available=torch.cuda.is_available(), cuda_devices=torch.cuda.device_count())
    except ImportError:
        result.update(cuda_available=False, cuda_devices=0)
    try:
        import psutil
        result["physical_ram_bytes"] = psutil.virtual_memory().total
    except ImportError:
        pass
    return result


def run(args):
    repo = args.visolex_repo.resolve()
    out = args.output_dir.resolve()
    checkpoint = repo / CHECKPOINT_REL
    out.mkdir(parents=True, exist_ok=True)
    filenames = ["visolex_dictionary_lookup_test6680.csv", "visolex_lexnorm_pilot200.csv",
                 "visolex_combined_evidence_pilot200.csv", "visolex_run_metadata.json"]
    if any((out / name).exists() for name in filenames):
        raise FileExistsError("Output already exists; choose a new --output-dir for a versioned run")
    meta = {"started_at_utc": datetime.now(timezone.utc).isoformat(),
            "evidence_types": {"dictionary": "PUBLISHED_DICTIONARY_LOOKUP",
                               "lexnorm": "MODEL_SUGGESTION_UNREVIEWED"},
            "deliverables": {name: {"status": "NOT_STARTED"} for name in filenames[:3]},
            "inference": {"attempted": 0, "success": 0, "failure": 0, "status": "NOT_STARTED"}}
    protected = {}
    try:
        sources, pilot, lineage = load_inputs(ROOT)
        meta["inputs"] = lineage
        protected = {Path(lineage["paths"][k]): v for k, v in lineage["sha256"].items()}
        commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        if commit != OFFICIAL_COMMIT:
            raise ValueError("ViSoLex commit differs from inspected implementation; review before running")
        if subprocess.check_output(["git", "-C", str(repo), "diff", "HEAD", "--"], text=True).strip():
            raise ValueError("Official ViSoLex tracked files have local modifications")
        dictionary_path = repo / "dict/dictionary.json"
        protected[dictionary_path] = sha256(dictionary_path)
        meta["visolex"] = {"repository": "https://github.com/HaDung2002/visolex", "commit": commit,
                            "dictionary_sha256": protected[dictionary_path], "gpt_fallback": "never imported or invoked"}
        meta["environment"] = environment()
        meta["checkpoint"] = {"identifier": "visobert/weakly_supervised_accent_0.0/student_best",
                              "official_url": CHECKPOINT_URL, "path": str(checkpoint),
                              "sha256": sha256(checkpoint) if checkpoint.is_file() else None,
                              "loaded": False, "selection": "official demo default accent_0.0; not selected using Test"}
        meta["model_configuration"] = {
            "student_name": "visobert", "training_mode": "weakly_supervised", "rm_accent_ratio": 0.0,
            "remove_accents": False, "append_n_mask": True, "nsw_detect": True, "topk": 1,
            "seed": 42, "batch_size": 1, "device": args.device, "smoke_count": 3,
            "input": "unaltered ORIGINAL Raw; no truncation; exactly frozen Pilot order",
            "decoder": "official demo.py lexnorm and nsw_detection; utils.post_process",
            "postprocessing": "official demo capitalize(), comma/period spacing, final period; output remains unreviewed",
            "cpu_adapter": "initialize CPU tensors missing in upstream inference; identical forward/softmax/sort",
            "span_offsets": "official demo reconstructed tokenizer text, NOT Raw character offsets",
        }
        dictionary = json.loads(dictionary_path.read_text(encoding="utf-8"))
        print(f"Verified Raw Test {len(sources)} and fixed Pilot {len(pilot)}; dictionary {len(dictionary)} keys", flush=True)
        a = list(dictionary_rows(sources, DictionaryLookup(dictionary)))
        write_csv(out / filenames[0], a)
        hit_sources = sum(r["dictionary_hit_count"] > 0 for r in a)
        meta["dictionary_coverage"] = {"dictionary_keys": len(dictionary), "rows": len(a),
                                       "sources_with_hits": hit_sources, "sources_without_hits": len(a) - hit_sources,
                                       "coverage_fraction": hit_sources / len(a),
                                       "match_occurrences": sum(r["dictionary_hit_count"] for r in a),
                                       "matching": "literal case-insensitive key; whole Unicode word/phrase; all overlaps; exact internal whitespace"}
        meta["deliverables"][filenames[0]] = {"status": "COMPLETE", "rows": len(a)}
        print(f"Dictionary complete: {hit_sources}/{len(a)} sources with hits", flush=True)
        if not checkpoint.is_file():
            raise FileNotFoundError(f"Official normalization checkpoint missing: {checkpoint}")
        if meta["checkpoint"]["sha256"] != CHECKPOINT_SHA256:
            raise ValueError("Checkpoint hash differs from downloaded official student_best")
        from src.canonical.visolex_model import ViSoLexModel
        model = ViSoLexModel(repo, checkpoint, args.device)
        meta["checkpoint"]["loaded"] = True
        meta["checkpoint"]["strict_state_dict"] = True
        meta["model_configuration"]["official_args"] = model.args
        b = []
        for index, source in enumerate(pilot):
            record = infer_one(source, model)
            b.append(record)
            counts = meta["inference"]
            counts["attempted"] += 1
            counts["success" if record["inference_status"] == "SUCCESS" else "failure"] += 1
            if index == 2:
                meta["smoke_test"] = b.copy()
                if any(r["inference_status"] != "SUCCESS" for r in b):
                    raise RuntimeError("First-three fixed Pilot smoke test failed; see metadata, no full prediction CSV created")
                print("Smoke test passed on first three fixed Pilot Raw sentences", flush=True)
            if (index + 1) % 20 == 0:
                print(f"Pilot inference: {index + 1}/200; failures={counts['failure']}", flush=True)
        c = combine(pilot, a, b)
        write_csv(out / filenames[1], b)
        write_csv(out / filenames[2], c)
        meta["inference"]["status"] = "COMPLETE" if not meta["inference"]["failure"] else "COMPLETE_WITH_ERRORS"
        meta["inference"]["text_changed_successes"] = sum(r["text_changed"] is True for r in b)
        for name in filenames[1:3]:
            meta["deliverables"][name] = {"status": meta["inference"]["status"], "rows": len(b)}
        meta["status"] = meta["inference"]["status"]
    except Exception as exc:
        meta["status"] = "BLOCKED"
        meta["blocker"] = f"{type(exc).__name__}: {exc}"
        meta["inference"]["status"] = "BLOCKED"
        for item in meta["deliverables"].values():
            if item["status"] == "NOT_STARTED":
                item["status"] = "BLOCKED_NOT_CREATED"
        print(meta["blocker"], file=sys.stderr, flush=True)
    finally:
        meta["protected_inputs_unchanged"] = all(sha256(path) == value for path, value in protected.items())
        if not meta["protected_inputs_unchanged"]:
            meta["status"] = "BLOCKED"
            meta["blocker"] = "Protected input changed during execution"
        for name, item in meta["deliverables"].items():
            if (out / name).is_file():
                item["sha256"] = sha256(out / name)
        meta["implementation_sha256"] = {str(p.relative_to(ROOT)): sha256(p) for p in (
            Path(__file__), ROOT / "src/canonical/visolex_evidence.py", ROOT / "src/canonical/visolex_model.py")}
        meta["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        with (out / filenames[3]).open("x", encoding="utf-8") as stream:
            json.dump(meta, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
    return 0 if meta["status"] == "COMPLETE" else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--visolex-repo", type=Path, default=ROOT.parent / "visolex")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/interim/canonical_evidence/visolex")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    raise SystemExit(run(parser.parse_args()))
