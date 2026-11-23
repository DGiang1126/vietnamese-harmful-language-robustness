"""Drive leases, verified epoch recovery, and immutable completion for C5 V3."""
from contextlib import contextmanager
from math import isfinite
from pathlib import Path
from threading import Event, Thread
import time
import json
from uuid import uuid4

from src.models import c5_colab_training_io as io

LEASE_SECONDS = 300
HEARTBEAT_SECONDS = 20
COMPLETE = "TRAINING_COMPLETE.json"
SMOKE_COMPLETE = "SMOKE_COMPLETE_V3.json"


def copy_inventory(source, target, files, fence):
    for rel, spec in files.items():
        fence()
        io.stage_file(io.safe_relative(source, rel), io.safe_relative(target, rel), spec["sha256"], spec["bytes"])
    io.require(io.tree_files(target) == files, f"Drive readback differs: {target.name}")


@contextmanager
def writer(run):
    """One active runtime per run. Retain expired claims and fence before commits."""
    run.mkdir(parents=True, exist_ok=True)
    lock = run / "WRITER_ACTIVE_V3"
    token = uuid4().hex
    try:
        lock.mkdir(exist_ok=False)
    except FileExistsError:
        # A directory whose creation was interrupted ages out by its own mtime.
        read = lock / "claim.json"
        observed = read.read_bytes() if read.exists() else None
        try:
            claim_token = json.loads(observed)["token"] if observed else None
        except (ValueError, KeyError, TypeError):
            claim_token = None
        heartbeat = io.safe_relative(lock, f"heartbeat-{claim_token}" if claim_token else "claim.json")
        latest = heartbeat.stat().st_mtime if heartbeat.exists() else lock.stat().st_mtime
        io.require(time.time() - latest > LEASE_SECONDS, f"A writer is active for {run.name}. Wait for its lease to expire.")
        retired = run / "writer_history" / f"expired-{uuid4().hex}"
        retired.parent.mkdir(exist_ok=True)
        latest_now = heartbeat.stat().st_mtime if heartbeat.exists() else lock.stat().st_mtime
        io.require(latest_now == latest and (read.read_bytes() if read.exists() else None) == observed,
                   "Writer lease changed during recovery")
        lock.rename(retired)
        lock.mkdir(exist_ok=False)
    claim = lock / "claim.json"
    beat = lock / f"heartbeat-{token}"
    identity = {"token": token, "run": run.name}
    io.write_json(claim, identity)
    beat.touch(exist_ok=False)
    stop = Event()
    lost = Event()

    def fence():
        io.require(not lost.is_set() and claim.is_file() and io.read_json(claim) == identity and beat.is_file()
                   and time.time() - beat.stat().st_mtime <= LEASE_SECONDS, "Writer lease lost. Uncommitted files are not resumable evidence.")

    def keep_alive():
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                fence()
                beat.touch(exist_ok=True)
            except (OSError, ValueError, KeyError):
                lost.set()
                return

    thread = Thread(target=keep_alive, daemon=True)
    thread.start()
    try:
        yield fence
    finally:
        stop.set()
        thread.join()
        if claim.is_file() and io.read_json(claim) == identity:
            retired = run / "writer_history" / f"closed-{token}"
            retired.parent.mkdir(exist_ok=True)
            lock.rename(retired)


def checkpoint_state(folder, step, files, identity):
    state = io.checkpoint_state(folder, step, files)
    budget, per_epoch = identity["planned_steps"], identity["steps_per_epoch"]
    epoch = state["epoch"]
    io.require(step <= budget and step % per_epoch == 0 and state["max_steps"] == budget
               and isinstance(epoch, (int, float)) and isfinite(epoch) and epoch == step // per_epoch,
               "Checkpoint is outside the accepted epoch budget")
    return state


def backup_epoch(source, drive, identity, step, fence):
    files = io.tree_files(source)
    checkpoint_state(source, step, files, identity)
    fence()
    target = drive / f"checkpoint-{step}__{uuid4().hex}"
    target.mkdir(exist_ok=False, parents=True)
    copy_inventory(source, target, files, fence)
    (target / io.SUMS).write_bytes(io.checksum_text(files))
    marker = {"schema": "c5-colab-checkpoint-v1", "identity": identity, "step": step, "files": files,
              "inventory_sha256": io.sha(target / io.SUMS)}
    io.require((target / io.SUMS).read_bytes() == io.checksum_text(files), "Checkpoint checksum inventory readback failed")
    fence()
    io.write_json(target / io.MARKER, marker)
    io.verify_checkpoint(target, identity)


def restore_epoch(drive, local, identity):
    valid, rejected = {}, []
    for folder in sorted(drive.glob("checkpoint-*")):
        try:
            marker = io.read_json(folder / io.MARKER)
        except (OSError, ValueError):
            rejected.append({"path": folder.name, "reason": "missing or invalid completion marker"})
            continue
        if not isinstance(marker, dict) or "identity" not in marker:
            rejected.append({"path": folder.name, "reason": "malformed completion marker"})
            continue
        io.require(marker["identity"] == identity, f"Foreign checkpoint identity in {folder.name}")
        try:
            checked = io.verify_checkpoint(folder, identity)
            step = checked["step"]
            state = checkpoint_state(folder, step, checked["files"], identity)
            best = int(Path(state["best_model_checkpoint"]).name.removeprefix("checkpoint-"))
            io.require(Path(state["best_model_checkpoint"]) == local / f"checkpoint-{best}", "Checkpoint working directory has changed")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            rejected.append({"path": folder.name, "reason": str(exc)})
            continue
        io.require(step not in valid or valid[step][1] == checked, f"Conflicting valid checkpoints at step {step}")
        valid[step] = folder, checked, best
    for step in sorted(valid, reverse=True):
        folder, _, best = valid[step]
        if best not in valid:
            rejected.append({"path": folder.name, "reason": "Referenced best checkpoint is missing or corrupt"})
            continue
        for ordinal in sorted({best, step}):
            source, marker, _ = valid[ordinal]
            target = local / f"checkpoint-{ordinal}"
            target.mkdir(parents=True, exist_ok=False)
            copy_inventory(source, target, marker["files"], lambda: None)
        return local / f"checkpoint-{step}", step, rejected
    # Starting again is safe only before an epoch was ever committed. An unreadable
    # or invalid committed marker requires intervention rather than a silent restart.
    io.require(not any((p / io.MARKER).exists() for p in drive.glob("checkpoint-*")), f"No valid resumable checkpoint. Rejected: {rejected}")
    return None, 0, rejected


def commit_result(run, source, identity, fence, *, smoke=False):
    name = SMOKE_COMPLETE if smoke else COMPLETE
    files = io.tree_files(source)
    io.require(files and name not in files and io.SUMS not in files, "Invalid final result payload")
    tag = f"publication-{uuid4().hex}"
    fence()
    target = run / "publications" / tag
    target.mkdir(parents=True, exist_ok=False)
    copy_inventory(source, target, files, fence)
    (target / io.SUMS).write_bytes(io.checksum_text(files))
    io.require((target / io.SUMS).read_bytes() == io.checksum_text(files), "Published inventory readback failed")
    record = {"schema": "c5-colab-v3-completion", "identity": identity, "mode": "smoke" if smoke else "full",
              "publication": tag, "files": files, "inventory_sha256": io.sha(target / io.SUMS)}
    # Keep an independently checked commit record in the immutable publication.
    fence()
    io.write_json(target / name, record)
    fence()
    io.write_json(run / name, record)
    return verified_result(run, identity, smoke=smoke)


def verified_result(run, identity, *, smoke=False, fence=None):
    name = SMOKE_COMPLETE if smoke else COMPLETE
    root_marker = run / name
    if not root_marker.exists() and fence is None:
        return None
    if root_marker.exists():
        try:
            record = io.read_json(root_marker)
        except ValueError:
            if fence is None:
                raise
        else:
            return verify_publication(run, name, record, identity, smoke)
    # Marker publication was interrupted. Recover a verified staged commit without training again.
    ready = [p for p in (run / "publications").glob(f"*/{name}") if p.is_file()]
    if not ready:
        io.require(not root_marker.exists(), "Damaged completion marker with no verified publication")
        return None
    io.require(len(ready) == 1, "More than one committed result publication exists")
    record = io.read_json(ready[0])
    checked = verify_publication(run, name, record, identity, smoke)
    fence()
    if root_marker.exists():
        root_marker.rename(run / f"damaged-marker-{uuid4().hex}.json")
    io.write_json(root_marker, record)
    return checked


def verify_publication(run, name, record, identity, smoke):
    io.require(record["schema"] == "c5-colab-v3-completion" and record["identity"] == identity
               and record["mode"] == ("smoke" if smoke else "full"), "Run completion identity or mode mismatch")
    tag = record["publication"]
    io.require(isinstance(tag, str) and tag.startswith("publication-") and '/' not in tag, "Unsafe publication identity")
    folder = io.safe_relative(run, f"publications/{tag}")
    files = io.tree_files(folder, (name, io.SUMS))
    io.require(io.read_json(folder / name) == record and files and files == record["files"]
               and (folder / io.SUMS).read_bytes() == io.checksum_text(files) and io.sha(folder / io.SUMS) == record["inventory_sha256"],
               "Completed run artifact or checksum changed. No model will be restarted.")
    return {"publication": f"publications/{tag}", "inventory_sha256": record["inventory_sha256"], "receipt_sha256": io.sha(folder / name)}
