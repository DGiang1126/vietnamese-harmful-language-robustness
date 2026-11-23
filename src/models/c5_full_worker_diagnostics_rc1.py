"""Stream isolated workers and persist bounded logs without changing training."""
import codecs
from pathlib import Path
import subprocess
import sys
from threading import Thread

from src.models import c5_colab_training_io as io

TAIL_BYTES = 128 * 1024


def drain(pipe, console, tail, stats):
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    console_alive = True
    while chunk := pipe.read1(8192):
        stats["observed_bytes"] += len(chunk)
        tail.extend(chunk)
        del tail[:-TAIL_BYTES]
        if console_alive:
            try:
                console.write(decoder.decode(chunk))
                console.flush()
            except (OSError, UnicodeError):
                console_alive = False
    if console_alive:
        try:
            console.write(decoder.decode(b"", final=True))
            console.flush()
        except (OSError, UnicodeError):
            pass


def run(command, cwd, env, folder, model):
    folder.mkdir(parents=True, exist_ok=False)
    logs = [("stdout", sys.stdout), ("stderr", sys.stderr)]
    tails = {name: bytearray() for name, _ in logs}
    stats = {name: {"observed_bytes": 0} for name, _ in logs}
    code, launch_failure = None, None
    try:
        with subprocess.Popen(command, cwd=cwd, env={**env, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            readers = [Thread(target=drain, args=(getattr(proc, name), console, tails[name], stats[name])) for name, console in logs]
            for reader in readers:
                reader.start()
            try:
                code = proc.wait()
            except BaseException:
                proc.terminate()
                code = proc.wait()
                raise
            finally:
                for reader in readers:
                    reader.join()
    except OSError as exc:
        launch_failure = f"{type(exc).__name__}: {exc}"
    finally:
        for name, _ in logs:
            path = folder / f"{name}.tail.log"
            with path.open("xb") as stream:
                stream.write(tails[name])
            stats[name].update(file=path.name, sha256=io.sha(path), retained_bytes=len(tails[name]), truncated=stats[name]["observed_bytes"] > len(tails[name]))
        receipt = {"schema": "c5-worker-diagnostics-rc1", "model": model, "exit_code": code,
                   "status": "EXITED_ZERO" if code == 0 else "FAILED", "launch_failure": launch_failure, "logs": stats,
                   "action": "Inspect stderr.tail.log and stdout.tail.log before retrying the same run ID."}
        io.write_json(folder / "worker_diagnostics.json", receipt)
    io.require(code == 0, f"Worker {model} failed (exit {code}). Diagnostics: {folder / 'worker_diagnostics.json'}")
    return receipt
