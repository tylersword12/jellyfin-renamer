"""Read information stored *inside* or *next to* a video file.

Sources:
  * Kodi/Jellyfin style .nfo files (episodedetails / movie / tvshow.nfo)
  * Embedded container tags via MediaInfo (MP4 tvsh/tvsn/tves atoms,
    Matroska COLLECTION / SEASON / PART tags, title tags)
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Optional

try:  # MediaInfo ships its own DLL in the Windows wheel
    from pymediainfo import MediaInfo
    _MEDIAINFO_OK = MediaInfo.can_parse()
except Exception:  # pragma: no cover - depends on platform
    MediaInfo = None
    _MEDIAINFO_OK = False


def mediainfo_available() -> bool:
    return _MEDIAINFO_OK


def _int(value) -> Optional[int]:
    if value is None:
        return None
    m = re.search(r"\d+", str(value))
    return int(m.group()) if m else None


def _date(value) -> Optional[date]:
    if not value:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


# --------------------------------------------------------------------------- NFO

def _parse_xml_nfo(path: Path) -> Optional[ET.Element]:
    """Kodi NFOs are XML, but scene release .nfo files are ASCII art. Some
    Kodi NFOs also have a URL appended after the XML. Be forgiving."""
    try:
        raw = path.read_bytes()[:2_000_000]
    except OSError:
        return None
    text = raw.decode("utf-8", errors="ignore")
    m = re.search(r"<(episodedetails|movie|tvshow)\b.*?</\1>", text, re.S | re.I)
    if not m:
        return None
    try:
        return ET.fromstring(m.group(0))
    except ET.ParseError:
        return None


def _text(el: ET.Element, tag: str) -> Optional[str]:
    child = el.find(tag)
    if child is not None and child.text and child.text.strip():
        return child.text.strip()
    return None


def _tmdb_from(el: ET.Element) -> Optional[int]:
    for uid in el.findall("uniqueid"):
        if (uid.get("type") or "").lower() == "tmdb" and uid.text:
            return _int(uid.text)
    return _int(_text(el, "tmdbid"))


def read_nfo(video: Path) -> dict:
    """Return dict with any of: kind, title, year, season, episodes,
    episode_title, air_date, tmdb_id."""
    info: dict = {}
    nfo = video.with_suffix(".nfo")
    root = _parse_xml_nfo(nfo) if nfo.is_file() else None
    if root is not None:
        tag = root.tag.lower()
        if tag == "episodedetails":
            info["kind"] = "episode"
            if _text(root, "showtitle"):
                info["title"] = _text(root, "showtitle")
            info["season"] = _int(_text(root, "season"))
            ep = _int(_text(root, "episode"))
            if ep is not None:
                info["episodes"] = [ep]
            info["episode_title"] = _text(root, "title")
            info["air_date"] = _date(_text(root, "aired"))
        elif tag == "movie":
            info["kind"] = "movie"
            info["title"] = _text(root, "title")
            released = _date(_text(root, "premiered")) or _date(_text(root, "releasedate"))
            info["year"] = _int(_text(root, "year")) or (released.year if released else None)
            info["tmdb_id"] = _tmdb_from(root)

    # tvshow.nfo in the show folder (one or two levels up)
    if info.get("kind") != "movie":
        for parent in (video.parent, video.parent.parent):
            tv = parent / "tvshow.nfo"
            if tv.is_file():
                show = _parse_xml_nfo(tv)
                if show is not None and show.tag.lower() == "tvshow":
                    info.setdefault("kind", "episode")
                    if not info.get("title"):
                        info["title"] = _text(show, "title")
                    premiered = _date(_text(show, "premiered"))
                    yr = _int(_text(show, "year")) or (premiered.year if premiered else None)
                    if yr:
                        info["year"] = yr
                    if _tmdb_from(show):
                        info["tmdb_id"] = _tmdb_from(show)
                break
    return {k: v for k, v in info.items() if v not in (None, "", [])}


# --------------------------------------------------------------------- embedded

def read_embedded(video: Path) -> tuple[dict, Optional[str]]:
    """Return (structured_tags, raw_title).

    structured_tags only contains values that come from proper TV/movie tag
    fields. raw_title is the free-text title tag, which is often just the
    release name and is handled separately by the caller.
    """
    if not _MEDIAINFO_OK:
        return {}, None
    try:
        mi = MediaInfo.parse(str(video), parse_speed=0)
    except Exception:
        return {}, None
    if not mi.general_tracks:
        return {}, None
    g = mi.general_tracks[0]

    info: dict = {}
    show = getattr(g, "collection", None) or getattr(g, "tvshow", None)
    season = _int(getattr(g, "season", None))
    episode = _int(getattr(g, "part", None)) or _int(getattr(g, "track_name_position", None))
    content = (getattr(g, "contenttype", None) or "").lower()
    title = getattr(g, "title", None) or getattr(g, "movie_name", None) or getattr(g, "track_name", None)

    if show and (season is not None or episode is not None or "tv" in content):
        info["kind"] = "episode"
        info["title"] = str(show).strip()
        if season is not None:
            info["season"] = season
        if episode is not None:
            info["episodes"] = [episode]
        if title:
            info["episode_title"] = str(title).strip()
        title = None  # consumed as the episode title
    elif "movie" in content and title:
        info["kind"] = "movie"
        info["title"] = str(title).strip()
        yr = _int(getattr(g, "recorded_date", None)) or _int(getattr(g, "released_date", None))
        if yr and 1880 < yr < 2100:
            info["year"] = yr
        title = None

    return info, (str(title).strip() if title else None)
