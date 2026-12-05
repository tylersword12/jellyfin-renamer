"""Build Jellyfin-friendly names.

TV:     <Show> (<Year>) [tmdbid-X]/Season 01/<Show> (<Year>) S01E02[-E03][ - Episode Title].ext
Movies: <Title> (<Year>) [tmdbid-X]/<Title> (<Year>)[ - 1080p][-part1].ext
See https://jellyfin.org/docs/general/server/media/shows and /movies
"""
from __future__ import annotations

import re
from pathlib import PurePath
from typing import Optional

from .models import Guess

_INVALID = re.compile(r'[<>"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}
MAX_COMPONENT = 180  # keep well inside Windows' 255-char name limit


def clean(name: str) -> str:
    """Make a string safe to use as a Windows file or folder name."""
    s = name.replace(": ", " - ").replace(":", "-")
    s = _INVALID.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.rstrip(". ")
    if s.upper().split(".")[0] in _RESERVED:
        s = "_" + s
    if len(s) > MAX_COMPONENT:
        s = s[:MAX_COMPONENT].rstrip(". ")
    return s


def nice_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip(" -._")
    if title.islower() or (title.isupper() and len(title) > 4):
        title = " ".join(w[:1].upper() + w[1:].lower() for w in title.split(" "))
    return title


def base_name(title: str, year: Optional[int]) -> str:
    return clean(f"{title} ({year})" if year else title)


def folder_name(title: str, year: Optional[int], tmdb_id: Optional[int], add_id: bool) -> str:
    name = base_name(title, year)
    if add_id and tmdb_id:
        name += f" [tmdbid-{tmdb_id}]"
    return name


def season_folder(season: int) -> str:
    return f"Season {season:02d}"


def episode_code(season: int, episodes: list[int]) -> str:
    code = f"S{season:02d}E{episodes[0]:02d}"
    if len(episodes) > 1 and episodes[-1] != episodes[0]:
        code += f"-E{episodes[-1]:02d}"
    return code


def episode_path(g: Guess, ext: str, *, add_id: bool, with_title: bool) -> PurePath:
    show = base_name(g.title, g.year)
    folder = folder_name(g.title, g.year, g.tmdb_id, add_id)
    if g.season is not None and g.episodes:
        name = f"{show} {episode_code(g.season, g.episodes)}"
        season = g.season
    else:  # date-based (daily shows)
        name = f"{show} {g.air_date.isoformat()}"
        season = g.air_date.year
    if with_title and g.episode_title:
        name += f" - {g.episode_title}"
    if g.version:
        name += f" - {g.version}"
    return PurePath(folder, season_folder(season), clean(name) + ext.lower())


def movie_path(g: Guess, ext: str, *, add_id: bool) -> PurePath:
    folder = folder_name(g.title, g.year, g.tmdb_id, add_id)
    name = base_name(g.title, g.year)
    if g.version:
        name += f" - {g.version}"
    if g.part:
        name += f"-part{g.part}"
    return PurePath(folder, clean(name) + ext.lower())
