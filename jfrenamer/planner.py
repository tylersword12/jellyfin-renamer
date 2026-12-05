"""Scan a folder and build the list of renames (the "plan")."""
from __future__ import annotations

import os
import re
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from guessit import guessit

from . import naming
from .models import (CONFLICT, EPISODE, INCOMPLETE, MOVIE, OK, REVIEW, SKIPPED,
                     UNCHANGED, Guess, PlanItem)
from .parse import AUTO, analyse, apply_tmdb

VIDEO_EXT = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".ts", ".m2ts", ".mts",
             ".mpg", ".mpeg", ".webm", ".flv", ".ogv", ".3gp", ".divx", ".rmvb", ".vob"}
SUB_EXT = {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup", ".smi"}
SKIP_DIRS = {"$recycle.bin", "system volume information", "@eadir", ".grab", "video_ts",
             "bdmv", "certificate", "#recycle", ".trash", "lost+found"}
EXTRAS_DIRS = {"extras", "featurettes", "behind the scenes", "deleted scenes", "interviews",
               "scenes", "shorts", "trailers", "other", "clips", "specials features",
               "bonus", "sample", "samples"}
SUBS_DIRS = {"subs", "subtitles", "sub", "subtitle"}
SAMPLE_RE = re.compile(r"(^|[\W_])sample([\W_]|$)", re.I)
SAMPLE_MAX_BYTES = 350 * 1024 * 1024

Progress = Callable[[int, int, str], None]


@dataclass
class Options:
    source: Path
    dest: Optional[Path] = None           # None = organise inside source
    force: str = AUTO                     # auto / tv / movie
    prefer_metadata: bool = True
    read_tags: bool = True
    split_folders: bool = True            # put into "Movies" / "TV Shows"
    movies_folder: str = "Movies"
    tv_folder: str = "TV Shows"
    include_subtitles: bool = True
    episode_titles: bool = True           # add " - Episode Title" when known
    use_tmdb: bool = False
    tmdb_key: str = ""
    tmdb_language: str = "en-US"
    add_tmdb_id: bool = False             # add [tmdbid-123] to folder names


def same_path(a: Path, b: Path) -> bool:
    if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _key(p: Path) -> str:
    return os.path.normcase(os.path.abspath(p)).lower()


# ------------------------------------------------------------------------- scan

def scan(source: Path) -> tuple[list[Path], list[Path], list[tuple[Path, str]]]:
    videos, subs, skipped = [], [], []
    for dirpath, dirnames, filenames in os.walk(source):
        here = Path(dirpath)
        keep = []
        for d in dirnames:
            dl = d.lower()
            if dl in SKIP_DIRS or d.startswith("."):
                continue
            keep.append(d)
        dirnames[:] = sorted(keep)
        in_extras = any(p.lower() in EXTRAS_DIRS for p in here.relative_to(source).parts)
        for f in sorted(filenames):
            p = here / f
            ext = p.suffix.lower()
            if ext in VIDEO_EXT:
                if in_extras:
                    skipped.append((p, "inside an extras/sample folder - left as is"))
                elif SAMPLE_RE.search(p.stem) and _size(p) < SAMPLE_MAX_BYTES:
                    skipped.append((p, "sample file"))
                else:
                    videos.append(p)
            elif ext in SUB_EXT and not in_extras:
                subs.append(p)
    return videos, subs, skipped


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


# ---------------------------------------------------------------- consistency

def _show_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def _harmonise_shows(guesses: dict[Path, Guess]) -> None:
    """Make every episode of the same show use the same name and year, even
    if only some files had the year or the casing differs."""
    groups: dict[str, list[Guess]] = defaultdict(list)
    for g in guesses.values():
        if g.kind == EPISODE and g.title:
            groups[_show_key(g.title)].append(g)
    for items in groups.values():
        title = Counter(g.title for g in items).most_common(1)[0][0]
        years = Counter(g.year for g in items if g.year)
        ids = Counter(g.tmdb_id for g in items if g.tmdb_id)
        for g in items:
            g.title = title
            if years:
                g.year = years.most_common(1)[0][0]
            if ids:
                g.tmdb_id = ids.most_common(1)[0][0]


# ------------------------------------------------------------------ subtitles

def _sub_suffix_from_name(sub: Path) -> str:
    try:
        g = guessit(sub.name)
    except Exception:
        g = {}
    lang = g.get("subtitle_language") or g.get("language")
    if isinstance(lang, list):
        lang = lang[0] if lang else None
    code = str(lang) if lang is not None else ""
    if code in ("und", "None"):
        code = ""
    low = sub.stem.lower()
    parts = []
    if code:
        parts.append(code)
    if "forced" in low:
        parts.append("forced")
    if re.search(r"(^|[\W_])(sdh|hi|cc)([\W_]|$)", low):
        parts.append("sdh")
    return "".join("." + p for p in parts)


def _match_subtitles(subs: list[Path], videos: list[Path]) -> list[tuple[Path, Path, str]]:
    """Return (subtitle, video, suffix) triples."""
    by_dir: dict[Path, list[Path]] = defaultdict(list)
    for v in videos:
        by_dir[v.parent].append(v)
    matches = []
    for s in subs:
        d = s.parent
        sname = s.name.lower()

        def prefixed(cands):
            hits = [v for v in cands if sname.startswith(v.stem.lower() + ".")]
            return max(hits, key=lambda v: len(v.stem)) if hits else None

        v = prefixed(by_dir.get(d, []))
        if v:
            suffix = s.stem[len(v.stem):]
            matches.append((s, v, suffix))
            continue
        if d.name.lower() in SUBS_DIRS:                       # Movie/Subs/English.srt
            parent_vids = by_dir.get(d.parent, [])
            v = prefixed(parent_vids) or (parent_vids[0] if len(parent_vids) == 1 else None)
            if v:
                matches.append((s, v, _sub_suffix_from_name(s)))
            continue
        if d.parent.name.lower() in SUBS_DIRS:                # Show/Subs/<episode>/2_English.srt
            for v in by_dir.get(d.parent.parent, []):
                if v.stem.lower() == d.name.lower():
                    matches.append((s, v, _sub_suffix_from_name(s)))
                    break
            continue
        here = by_dir.get(d, [])
        if len(here) == 1:                                    # lone video in folder
            matches.append((s, here[0], _sub_suffix_from_name(s)))
    return matches


# ---------------------------------------------------------------------- build

def _target(g: Guess, video: Path, opts: Options) -> tuple[Optional[Path], str, str]:
    """Return (destination, status, note) for one video."""
    root = Path(opts.dest) if opts.dest else Path(opts.source)
    notes = list(g.notes)
    status = OK
    if g.kind == EPISODE:
        if not g.title:
            return None, INCOMPLETE, "could not work out the show name"
        if g.season is None and g.episodes:
            g.season = 1
            status = REVIEW
            notes.append("no season number found - assumed Season 01")
        if g.episodes and g.season is not None:
            pass
        elif g.air_date:
            status = REVIEW
            notes.append("date-based episode")
        elif g.season is not None:
            return None, INCOMPLETE, "found season but no episode number"
        else:
            return None, INCOMPLETE, "no season/episode number found"
        if "file covers several seasons" in notes:
            status = REVIEW
        if opts.split_folders:
            root = root / opts.tv_folder
        rel = naming.episode_path(g, video.suffix, add_id=opts.add_tmdb_id,
                                  with_title=opts.episode_titles)
    elif g.kind == MOVIE:
        if not g.title:
            return None, INCOMPLETE, "could not work out the movie title"
        if not g.year:
            status = REVIEW
            notes.append("no year found - Jellyfin matches better with one")
        if opts.split_folders:
            root = root / opts.movies_folder
        rel = naming.movie_path(g, video.suffix, add_id=opts.add_tmdb_id)
    else:
        return None, INCOMPLETE, "could not tell if this is a show or a movie"
    if "not found on TMDB" in notes:
        status = REVIEW
    return root / rel, status, "; ".join(notes)


def build_plan(opts: Options, progress: Optional[Progress] = None,
               cancel: Optional[threading.Event] = None) -> tuple[list[PlanItem], list[str]]:
    source = Path(opts.source)
    warnings: list[str] = []
    progress = progress or (lambda *_: None)

    progress(0, 0, "Scanning folder...")
    videos, subs, skipped = scan(source)
    total = len(videos)

    guesses: dict[Path, Guess] = {}
    for i, v in enumerate(videos, 1):
        if cancel and cancel.is_set():
            break
        progress(i, total, f"Reading {v.name}")
        guesses[v] = analyse(v, source, force=opts.force,
                             prefer_metadata=opts.prefer_metadata, read_tags=opts.read_tags)
    _harmonise_shows(guesses)

    if opts.use_tmdb and opts.tmdb_key.strip():
        from .tmdb import Tmdb
        tmdb = Tmdb(opts.tmdb_key, language=opts.tmdb_language)
        for i, (v, g) in enumerate(guesses.items(), 1):
            if cancel and cancel.is_set():
                break
            progress(i, total, f"Looking up {g.title or v.name} on TMDB")
            err = apply_tmdb(g, tmdb, episode_titles=opts.episode_titles)
            if err:
                warnings.append(err + " TMDB lookups were stopped.")
                break
        _harmonise_shows(guesses)
    elif opts.use_tmdb:
        warnings.append("TMDB is switched on but no API key is set, so it was skipped.")

    # ---- targets
    items: list[PlanItem] = []
    by_video: dict[Path, PlanItem] = {}
    for v, g in guesses.items():
        dst, status, note = _target(g, v, opts)
        item = PlanItem(src=v, dst=dst, kind=g.kind, status=status, note=note,
                        info_source=", ".join(g.sources) or "-", guess=g)
        items.append(item)
        by_video[v] = item

    # ---- two files want the same name: try telling them apart by quality
    clashes: dict[str, list[PlanItem]] = defaultdict(list)
    for it in items:
        if it.dst:
            clashes[_key(it.dst)].append(it)
    for group in clashes.values():
        if len(group) < 2:
            continue
        qualities = [it.guess.quality for it in group]
        if all(qualities) and len(set(qualities)) == len(qualities):
            for it in group:
                it.guess.version = it.guess.quality
                it.dst, _, _ = _target(it.guess, it.src, opts)
                it.status = REVIEW
                it.note = "; ".join(filter(None, [it.note, "several versions of the same item"]))
        else:
            for it in group:
                others = [o.src.name for o in group if o is not it]
                it.status, it.enabled = CONFLICT, False
                it.note = f"same target name as: {', '.join(others)}"

    # ---- already in place / target already exists
    for it in items:
        if not it.dst or it.status == CONFLICT:
            continue
        if str(it.src) == str(it.dst):
            it.status, it.enabled, it.note = UNCHANGED, False, "already named correctly"
        elif it.dst.exists() and not same_path(it.src, it.dst):
            it.status, it.enabled = CONFLICT, False
            it.note = "a different file already exists at the new location"

    # ---- subtitles follow their video
    sidecars: dict[Path, list[PlanItem]] = defaultdict(list)
    if opts.include_subtitles:
        taken: set[str] = set()
        for s, v, suffix in _match_subtitles(subs, list(by_video)):
            parent = by_video[v]
            if not parent.dst:
                continue
            dst = parent.dst.with_name(parent.dst.stem + suffix + s.suffix.lower())
            n = 2
            while _key(dst) in taken:
                dst = parent.dst.with_name(f"{parent.dst.stem}.{n}{suffix}{s.suffix.lower()}")
                n += 1
            taken.add(_key(dst))
            sc = PlanItem(src=s, dst=dst, kind="subtitle", status=OK, is_sidecar=True,
                          parent=parent, sidecar_suffix=suffix, info_source="follows video")
            if str(s) == str(dst):
                sc.status, sc.note = UNCHANGED, "already named correctly"
            elif dst.exists() and not same_path(s, dst):
                sc.status, sc.note = CONFLICT, "a different file already exists at the new location"
            sidecars[v].append(sc)

    for p, why in skipped:
        items.append(PlanItem(src=p, dst=None, kind="-", status=SKIPPED, note=why))

    # ---- order: by destination, subtitles right under their video
    order = {OK: 0, REVIEW: 0, UNCHANGED: 1, CONFLICT: 2, INCOMPLETE: 3, SKIPPED: 4}
    items.sort(key=lambda it: (order.get(it.status, 5), str(it.dst or it.src).lower()))
    final: list[PlanItem] = []
    for it in items:
        final.append(it)
        final.extend(sorted(sidecars.get(it.src, []), key=lambda s: str(s.dst).lower()))
    return final, warnings
