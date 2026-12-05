"""Work out what a video file is, combining metadata and the file/folder name."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Optional

from guessit import guessit

from . import metadata
from .models import EPISODE, MOVIE, UNKNOWN, Guess
from .naming import nice_title

AUTO, FORCE_TV, FORCE_MOVIE = "auto", "tv", "movie"


def _guessit(text: str, force: str) -> dict:
    opts = {}
    if force == FORCE_TV:
        opts["type"] = "episode"
    elif force == FORCE_MOVIE:
        opts["type"] = "movie"
    try:
        return dict(guessit(text, opts))
    except Exception:
        return {}


def _as_list(v) -> list:
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _from_guessit(g: dict) -> dict:
    """Translate a guessit result into our field names."""
    if not g:
        return {}
    out: dict = {}
    gtype = g.get("type")
    title = g.get("title")
    if isinstance(title, list):
        title = title[0]
    if title:
        title = str(title)
        if gtype == "episode" and g.get("country") is not None:
            try:
                title += f" ({g['country'].alpha2})"
            except Exception:
                pass
        if gtype == "movie":
            # guessit strips "Part 2" / "Vol 1" out of movie titles
            if g.get("part") and not g.get("cd"):
                title += f" Part {g['part']}"
            if g.get("volume"):
                title += f" Vol. {_as_list(g['volume'])[0]}"
        out["title"] = title
    if g.get("year"):
        out["year"] = _as_list(g["year"])[0]
    seasons = _as_list(g.get("season"))
    episodes = [e for e in _as_list(g.get("episode")) if isinstance(e, int)]
    if seasons:
        out["season"] = seasons[0]
        if len(seasons) > 1:
            out["multi_season"] = True
    if episodes:
        out["episodes"] = sorted(episodes)
    if g.get("episode_title"):
        et = g["episode_title"]
        out["episode_title"] = str(et[0] if isinstance(et, list) else et)
    if isinstance(g.get("date"), date):
        out["air_date"] = g["date"]
    if gtype == "movie" and g.get("cd"):
        out["part"] = _as_list(g["cd"])[0]
    if g.get("screen_size"):
        out["version"] = str(g["screen_size"])
    if gtype == "episode" and (seasons or episodes or out.get("air_date")):
        out["kind"] = EPISODE
    elif gtype == "movie" and title:
        out["kind"] = MOVIE
    return out


_JF_FOLDER = re.compile(r"^(?P<title>.+?)(?: \((?P<year>\d{4})\))?(?: \[tmdbid-(?P<id>\d+)\])?$")
_SEASON_DIR = re.compile(r"^(?:season|series|s)[ ._-]*(\d{1,4})$|^specials$", re.I)
_PART = re.compile(r"-(?:part|cd|pt|disc|disk|dvd)(\d+)$", re.I)
_VERSION = re.compile(r" - (\w+)$")


def _already_organised(rel: Path, force: str) -> Optional[dict]:
    """Recognise files already in Jellyfin layout so re-runs leave them alone:
    'Title (Year)/Title (Year)[ - 1080p][-part1].ext' or
    'Show (Year)/Season 01/Show (Year) S01E02 - Name.ext'."""
    parts = rel.parts
    stem = Path(parts[-1]).stem
    if len(parts) >= 3 and _SEASON_DIR.match(parts[-2]) and force != FORCE_MOVIE:
        show_dir = _JF_FOLDER.match(parts[-3])
        base = show_dir.group("title") + (f" ({show_dir.group('year')})" if show_dir.group("year") else "")
        if not stem.lower().startswith(base.lower() + " "):
            return None
        g = _from_guessit(_guessit(f"{base}/{parts[-2]}/{parts[-1]}", FORCE_TV))
        if g.get("season") is None and not g.get("air_date"):
            return None
        g.update(kind=EPISODE, title=show_dir.group("title"))
        g.pop("version", None)
        if show_dir.group("year"):
            g["year"] = int(show_dir.group("year"))
        if show_dir.group("id"):
            g["tmdb_id"] = int(show_dir.group("id"))
        rest = stem[len(base):]
        m = re.search(r"S\d+E\d+(?:-E\d+)? - (.+)$", rest)
        if m:
            g["episode_title"] = m.group(1)
        return g
    if len(parts) >= 2 and force != FORCE_TV:
        mdir = _JF_FOLDER.match(parts[-2])
        if not mdir or not mdir.group("year"):
            return None
        base = f"{mdir.group('title')} ({mdir.group('year')})"
        if not stem.lower().startswith(base.lower()):
            return None
        rest = stem[len(base):]
        g = {"kind": MOVIE, "title": mdir.group("title"), "year": int(mdir.group("year"))}
        if mdir.group("id"):
            g["tmdb_id"] = int(mdir.group("id"))
        m = _PART.search(rest)
        if m:
            g["part"] = int(m.group(1))
            rest = rest[:m.start()]
        m = _VERSION.search(rest)
        if m:
            g["version"] = m.group(1)
            rest = rest[:m.start()]
        if rest.strip():
            return None  # something else in the name; let guessit decide
        return g
    return None


def guess_from_name(rel: Path, force: str = AUTO) -> dict:
    """Guess from the file name, using parent folder names if needed.

    rel is the path relative to the folder the user picked, so the user's
    own folder names (e.g. 'Downloads') are never part of the guess."""
    organised = _already_organised(rel, force)
    if organised:
        return organised
    file_g = _from_guessit(_guessit(rel.name, force))
    if len(rel.parts) == 1:
        return file_g

    complete = bool(file_g.get("title")) and (
        file_g.get("kind") == MOVIE
        or (file_g.get("season") is not None and file_g.get("episodes"))
        or file_g.get("air_date"))
    if complete:
        # Folder might still supply a year ("Doctor Who (2005)/...")
        if not file_g.get("year") and file_g.get("kind") == EPISODE:
            parent_g = _from_guessit(_guessit(rel.parts[-2] if len(rel.parts) < 3
                                              else rel.parts[-3], force))
            if parent_g.get("year") and parent_g.get("title", "").lower() == file_g["title"].lower():
                file_g["year"] = parent_g["year"]
        return file_g

    tail = "/".join(rel.parts[-3:])
    path_g = _from_guessit(_guessit(tail, force))
    merged = dict(path_g)
    for k, v in file_g.items():
        merged.setdefault(k, v)
    # "05 - The Episode.mkv" inside "Show/Season 3": filename title is the
    # episode title, path title is the show name.
    if (path_g.get("title") and file_g.get("title")
            and path_g["title"] != file_g["title"]
            and file_g.get("season") is None and path_g.get("season") is not None
            and not merged.get("episode_title")):
        merged["episode_title"] = file_g["title"]
    return merged


def analyse(video: Path, root: Path, *, force: str = AUTO,
            prefer_metadata: bool = True, read_tags: bool = True) -> Guess:
    rel = video.relative_to(root)
    sources: list[tuple[str, dict]] = []

    nfo = metadata.read_nfo(video)
    tags, raw_title = (metadata.read_embedded(video) if read_tags else ({}, None))
    name = guess_from_name(rel, force)
    title_g = _from_guessit(_guessit(raw_title, force)) if raw_title else {}
    # A raw title tag is only trusted if it looks like a proper release name
    if title_g and not (title_g.get("episodes") or title_g.get("year")):
        title_g = {}

    def strong(d: dict) -> bool:
        return bool(d.get("title")) and bool(d.get("episodes") or d.get("year") or d.get("air_date"))

    meta = [("nfo", nfo), ("tags", tags)]
    named = [("filename", name), ("title tag", title_g)]
    if title_g and strong(title_g) and not strong(name):
        named.reverse()  # "abc.mkv" with a real release name in its title tag
    sources = meta + named if prefer_metadata else named[:1] + meta + named[1:]
    sources = [(n, d) for n, d in sources if d]

    g = Guess()
    used: list[str] = []

    # Decide the kind first, from the highest-priority source that is sure
    kind: str = UNKNOWN
    if force == FORCE_TV:
        kind = EPISODE
    elif force == FORCE_MOVIE:
        kind = MOVIE
    else:
        for _, d in sources:
            if d.get("kind"):
                kind = d["kind"]
                break
    g.kind = kind

    def take(field: str):
        for src, d in sources:
            # Don't mix e.g. a movie NFO's title into an episode
            if d.get("kind") and d["kind"] != kind and field != "version":
                continue
            v = d.get(field)
            if v not in (None, "", []):
                if src not in used:
                    used.append(src)
                return v
        return None

    g.title = take("title")
    g.year = take("year")
    g.tmdb_id = take("tmdb_id")
    g.quality = name.get("version")
    if kind == EPISODE:
        g.season = take("season")
        g.episodes = take("episodes") or []
        g.episode_title = take("episode_title")
        g.air_date = take("air_date")
        if name.get("multi_season"):
            g.notes.append("file covers several seasons")
    elif kind == MOVIE:
        g.part = take("part")

    if g.title:
        g.title = nice_title(g.title)
    if g.episode_title:
        g.episode_title = g.episode_title.strip()
    g.sources = used
    return g


def apply_tmdb(g: Guess, tmdb, *, episode_titles: bool) -> Optional[str]:
    """Refine a guess with TMDB. Returns an error string, or None."""
    from .tmdb import TmdbError
    if not g.title:
        return None
    try:
        if g.kind == EPISODE:
            hit = tmdb.find_show(g.title, g.year)
            if not hit:
                g.notes.append("not found on TMDB")
                return None
            g.title, g.tmdb_id = nice_title(hit["title"]), hit["id"]
            g.year = hit["year"] or g.year
            if g.air_date and (g.season is None or not g.episodes):
                found = tmdb.episode_by_date(hit["id"], g.air_date)
                if found:
                    g.season, ep, name = found
                    g.episodes = [ep]
                    g.episode_title = g.episode_title or name
            if episode_titles and g.season is not None and g.episodes:
                name = tmdb.episode_title(hit["id"], g.season, g.episodes[0])
                if name:
                    if len(g.episodes) > 1:
                        last = tmdb.episode_title(hit["id"], g.season, g.episodes[-1])
                        if last and last != name:
                            name = f"{name} + {last}"
                    g.episode_title = name
        elif g.kind == MOVIE:
            hit = tmdb.find_movie(g.title, g.year)
            if not hit:
                g.notes.append("not found on TMDB")
                return None
            g.title, g.tmdb_id = nice_title(hit["title"]), hit["id"]
            g.year = hit["year"] or g.year
        if "tmdb" not in g.sources:
            g.sources.append("tmdb")
    except TmdbError as e:
        return str(e)
    return None
