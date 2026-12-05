"""Carry out a plan, keep an undo log, and undo it later."""
from __future__ import annotations

import json
import os
import shutil
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .models import DONE, FAILED, PlanItem
from .planner import same_path
from .settings import app_dir

Progress = Callable[[int, int, str], None]


def undo_dir() -> Path:
    p = app_dir() / "undo"
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Result:
    done: int = 0
    failed: list[tuple[Path, str]] = field(default_factory=list)
    removed_dirs: int = 0
    log: Optional[Path] = None


def _missing_parents(p: Path) -> list[Path]:
    out = []
    while not p.exists():
        out.append(p)
        if p.parent == p:
            break
        p = p.parent
    return out


def _move(src: Path, dst: Path, copy: bool) -> None:
    if copy:
        if dst.exists():
            raise FileExistsError("target already exists")
        shutil.copy2(src, dst)
        return
    if same_path(src, dst):
        # Only the letter case changes; Windows needs a two-step rename
        tmp = src.with_name(src.name + ".jfr-tmp")
        os.rename(src, tmp)
        os.rename(tmp, dst)
        return
    if dst.exists():
        raise FileExistsError("target already exists")
    try:
        os.rename(src, dst)
    except OSError:
        shutil.move(str(src), str(dst))  # different drive


def _prune_empty(dirs: set[Path], stop_at: Path) -> int:
    removed = 0
    stop = os.path.normcase(os.path.abspath(stop_at))
    for d in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        cur = d
        while True:
            here = os.path.normcase(os.path.abspath(cur))
            if here == stop or not here.startswith(stop + os.sep):
                break
            try:
                if cur.is_dir() and not any(cur.iterdir()):
                    cur.rmdir()
                    removed += 1
                else:
                    break
            except OSError:
                break
            cur = cur.parent
    return removed


def apply_plan(items: list[PlanItem], *, source: Path, copy: bool = False,
               remove_empty: bool = True, progress: Optional[Progress] = None,
               cancel: Optional[threading.Event] = None) -> Result:
    progress = progress or (lambda *_: None)
    todo = [it for it in items if it.effective_enabled]
    res = Result()
    moves: list[list[str]] = []
    created: list[str] = []
    touched_dirs: set[Path] = set()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = undo_dir() / f"undo-{stamp}.json"
    n = 2
    while log_path.exists():
        log_path = undo_dir() / f"undo-{stamp}-{n}.json"
        n += 1

    try:
        for i, it in enumerate(todo, 1):
            if cancel and cancel.is_set():
                break
            if it.is_sidecar and it.parent and it.parent.status == FAILED:
                continue
            progress(i, len(todo), f"{'Copying' if copy else 'Moving'} {it.src.name}")
            try:
                new_dirs = _missing_parents(it.dst.parent)
                it.dst.parent.mkdir(parents=True, exist_ok=True)
                created.extend(str(d) for d in reversed(new_dirs))
                _move(it.src, it.dst, copy)
                moves.append([str(it.src), str(it.dst)])
                touched_dirs.add(it.src.parent)
                it.status, it.enabled = DONE, False
                res.done += 1
            except Exception as e:  # keep going with the rest
                it.status, it.note = FAILED, str(e)
                res.failed.append((it.src, str(e)))
        if remove_empty and not copy:
            res.removed_dirs = _prune_empty(touched_dirs, Path(source))
    finally:
        if moves:
            log = {"created": datetime.now().isoformat(timespec="seconds"),
                   "mode": "copy" if copy else "move", "source": str(source),
                   "moves": moves, "created_dirs": created}
            log_path.write_text(json.dumps(log, indent=1), encoding="utf-8")
            res.log = log_path
    return res


# ------------------------------------------------------------------------ undo

def list_undo_logs() -> list[Path]:
    logs = [p for p in undo_dir().glob("undo-*.json")]
    return sorted(logs, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def describe_log(path: Path) -> str:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return path.name
    verb = "copied" if d.get("mode") == "copy" else "moved"
    return f"{d.get('created', '?')} - {len(d.get('moves', []))} files {verb} in {d.get('source', '?')}"


def undo(path: Path, progress: Optional[Progress] = None) -> Result:
    progress = progress or (lambda *_: None)
    data = json.loads(path.read_text(encoding="utf-8"))
    res = Result()
    if data.get("mode") == "copy":
        raise ValueError("That run copied files, so the originals were never moved. "
                         "Delete the copies yourself if you don't want them.")
    moves = data.get("moves", [])
    touched: set[Path] = set()
    for i, (src, dst) in enumerate(reversed(moves), 1):
        src_p, dst_p = Path(src), Path(dst)
        progress(i, len(moves), f"Restoring {src_p.name}")
        try:
            if not dst_p.exists():
                raise FileNotFoundError("file is no longer at its new location")
            src_p.parent.mkdir(parents=True, exist_ok=True)
            _move(dst_p, src_p, copy=False)
            touched.add(dst_p.parent)
            res.done += 1
        except Exception as e:
            res.failed.append((dst_p, str(e)))
    # remove folders this run created, if they are now empty
    for d in sorted((Path(p) for p in data.get("created_dirs", [])),
                    key=lambda p: len(p.parts), reverse=True):
        try:
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                res.removed_dirs += 1
        except OSError:
            pass
    path.rename(path.with_suffix(".undone"))
    return res
