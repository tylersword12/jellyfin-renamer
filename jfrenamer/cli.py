"""Command-line mode (handy for testing and scripting).

    python main.py --cli "D:\\Downloads"              # preview only
    python main.py --cli "D:\\Downloads" --apply      # do it
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .executor import apply_plan, list_undo_logs, undo
from .models import REVIEW
from .planner import Options, build_plan


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="JellyfinRenamer --cli", epilog=(
        "examples:\n"
        "  JellyfinRenamer --cli /srv/downloads                 preview\n"
        "  JellyfinRenamer --cli /srv/downloads --dest /srv/media --apply\n"
        "  JellyfinRenamer --cli --undo-last"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description="Rename and sort shows/movies for Jellyfin.")
    ap.add_argument("source", nargs="?", help="folder to organise")
    ap.add_argument("--dest", help="put organised files here instead of inside the source folder")
    ap.add_argument("--type", choices=["auto", "tv", "movie"], default="auto")
    ap.add_argument("--apply", action="store_true", help="actually rename (default is preview)")
    ap.add_argument("--copy", action="store_true", help="copy instead of move")
    ap.add_argument("--no-split", action="store_true", help="don't create Movies/TV Shows folders")
    ap.add_argument("--filename-first", action="store_true", help="trust file names over metadata")
    ap.add_argument("--no-episode-titles", action="store_true")
    ap.add_argument("--no-subs", action="store_true")
    ap.add_argument("--keep-empty", action="store_true", help="don't remove emptied folders")
    ap.add_argument("--skip-review", action="store_true",
                    help="only rename files it is sure about (good for scheduled runs)")
    ap.add_argument("--tmdb-key", default="")
    ap.add_argument("--tmdb-id", action="store_true", help="add [tmdbid-N] to folder names")
    ap.add_argument("--undo-last", action="store_true")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)

    if a.undo_last:
        logs = list_undo_logs()
        if not logs:
            print("Nothing to undo.")
            return 1
        r = undo(logs[0])
        print(f"Restored {r.done} files, {len(r.failed)} failed.")
        return 0 if not r.failed else 2
    if not a.source:
        ap.print_help()
        return 0
    if not Path(a.source).is_dir():
        ap.error(f"folder not found: {a.source}")

    src = Path(a.source).resolve()
    opts = Options(source=src, dest=Path(a.dest).resolve() if a.dest else None, force=a.type,
                   prefer_metadata=not a.filename_first, split_folders=not a.no_split,
                   include_subtitles=not a.no_subs, episode_titles=not a.no_episode_titles,
                   use_tmdb=bool(a.tmdb_key), tmdb_key=a.tmdb_key, add_tmdb_id=a.tmdb_id)
    items, warnings = build_plan(opts)
    if a.skip_review:
        for it in items:
            if it.status == REVIEW and not it.is_sidecar:
                it.enabled = False
    for w in warnings:
        print("WARNING:", w, file=sys.stderr)
    root = opts.dest or src
    for it in items:
        mark = "x" if it.effective_enabled else " "
        new = str(it.dst.relative_to(root)) if it.dst and it.dst.is_relative_to(root) else (str(it.dst) if it.dst else "")
        indent = "    " if it.is_sidecar else ""
        print(f"[{mark}] {it.status:<10} {indent}{it.src.relative_to(src)}")
        if new:
            print(f"    {'':<10} {indent}-> {new}")
        if it.note:
            print(f"    {'':<10} {indent}   ({it.note}) [{it.info_source}]")
    n = sum(1 for it in items if it.effective_enabled)
    if not a.apply:
        print(f"\n{n} files would be renamed. Run again with --apply to do it.")
        return 0
    r = apply_plan(items, source=src, copy=a.copy, remove_empty=not a.keep_empty)
    print(f"\nDone: {r.done} files, {len(r.failed)} failed, {r.removed_dirs} empty folders removed.")
    for p, e in r.failed:
        print(f"  FAILED {p}: {e}")
    if r.log:
        print(f"Undo log: {r.log}")
    return 0 if not r.failed else 2
