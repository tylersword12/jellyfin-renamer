from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

EPISODE = "episode"
MOVIE = "movie"
UNKNOWN = "unknown"

# Plan item statuses
OK = "OK"                # will be renamed
REVIEW = "Review"        # will be renamed, but double-check (a guess was made)
INCOMPLETE = "Incomplete"  # not enough info, excluded by default
CONFLICT = "Conflict"    # target clashes, excluded by default
UNCHANGED = "Unchanged"  # already named correctly
SKIPPED = "Skipped"      # sample / extras / ignored
DONE = "Done"
FAILED = "Failed"

ENABLED_BY_DEFAULT = {OK, REVIEW}


@dataclass
class Guess:
    """Everything we know about one video file, merged from all sources."""
    kind: str = UNKNOWN
    title: Optional[str] = None
    year: Optional[int] = None
    season: Optional[int] = None
    episodes: list[int] = field(default_factory=list)
    episode_title: Optional[str] = None
    air_date: Optional[date] = None
    part: Optional[int] = None          # multi-file movie (cd1, cd2...)
    quality: Optional[str] = None       # e.g. 1080p, from the file name
    version: Optional[str] = None       # set only if two copies of the same item exist
    tmdb_id: Optional[int] = None
    sources: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class PlanItem:
    src: Path
    dst: Optional[Path]
    kind: str
    status: str
    note: str = ""
    info_source: str = ""
    enabled: bool = False
    is_sidecar: bool = False
    parent: Optional["PlanItem"] = None
    sidecar_suffix: str = ""   # e.g. ".en.forced" for subtitles
    guess: Optional[Guess] = None

    def __post_init__(self):
        if not self.is_sidecar and self.status in ENABLED_BY_DEFAULT:
            self.enabled = True

    @property
    def effective_enabled(self) -> bool:
        if self.is_sidecar:
            parent_ok = self.parent is not None and (
                self.parent.effective_enabled or self.parent.status == UNCHANGED)
            return bool(parent_ok and self.dst
                        and self.status not in (CONFLICT, UNCHANGED, DONE))
        return self.enabled and self.dst is not None
