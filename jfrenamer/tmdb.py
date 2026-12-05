"""Optional TMDB lookups to get the official show/movie name, year, TMDB id
and episode titles. Needs a free TMDB API key (v3 key or v4 read token)."""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

API = "https://api.themoviedb.org/3"


class TmdbError(Exception):
    pass


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


class Tmdb:
    def __init__(self, key: str, language: str = "en-US", timeout: float = 15):
        self.key = key.strip()
        self.language = language
        self.timeout = timeout
        self._cache: dict = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ http
    def _get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        params.setdefault("language", self.language)
        headers = {"Accept": "application/json", "User-Agent": "JellyfinRenamer"}
        if self.key.startswith("eyJ"):        # v4 "API Read Access Token"
            headers["Authorization"] = f"Bearer {self.key}"
        else:                                  # v3 API key
            params["api_key"] = self.key
        url = f"{API}{path}?{urllib.parse.urlencode(params)}"
        cache_key = (path, tuple(sorted((k, str(v)) for k, v in params.items() if k != "api_key")))
        with self._lock:
            if cache_key in self._cache:
                return self._cache[cache_key]
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise TmdbError("TMDB rejected the API key (401). Check it in the options.") from e
            if e.code == 404:
                data = {}
            else:
                raise TmdbError(f"TMDB error {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise TmdbError(f"Could not reach TMDB: {e}") from e
        with self._lock:
            self._cache[cache_key] = data
        return data

    def test(self) -> None:
        self._get("/configuration")

    # --------------------------------------------------------------- search
    @staticmethod
    def _pick(results: list, name: str, year: Optional[int], name_key: str, date_key: str):
        if not results:
            return None
        target = _norm(name)

        def score(r):
            s = 0
            names = {_norm(r.get(name_key) or ""), _norm(r.get("original_" + name_key) or "")}
            if target in names:
                s += 10
            ry = (r.get(date_key) or "")[:4]
            if year and ry.isdigit() and abs(int(ry) - year) <= 1:
                s += 5 if int(ry) == year else 2
            s += min(r.get("popularity", 0) or 0, 100) / 100  # tie-breaker
            return s

        # keep TMDB's order as a tie-breaker; it's already relevance-sorted
        return max(enumerate(results), key=lambda t: (score(t[1]), -t[0]))[1]

    def find_show(self, name: str, year: Optional[int] = None) -> Optional[dict]:
        data = self._get("/search/tv", query=name, first_air_date_year=year)
        res = data.get("results") or []
        if not res and year:
            res = self._get("/search/tv", query=name).get("results") or []
        hit = self._pick(res, name, year, "name", "first_air_date")
        if not hit:
            return None
        y = (hit.get("first_air_date") or "")[:4]
        return {"id": hit["id"], "title": hit.get("name") or name,
                "year": int(y) if y.isdigit() else None}

    def find_movie(self, title: str, year: Optional[int] = None) -> Optional[dict]:
        data = self._get("/search/movie", query=title, year=year)
        res = data.get("results") or []
        if not res and year:
            res = self._get("/search/movie", query=title).get("results") or []
        hit = self._pick(res, title, year, "title", "release_date")
        if not hit:
            return None
        y = (hit.get("release_date") or "")[:4]
        return {"id": hit["id"], "title": hit.get("title") or title,
                "year": int(y) if y.isdigit() else None}

    def episode_title(self, show_id: int, season: int, episode: int) -> Optional[str]:
        data = self._get(f"/tv/{show_id}/season/{season}")
        for ep in data.get("episodes") or []:
            if ep.get("episode_number") == episode:
                return ep.get("name") or None
        return None

    def episode_by_date(self, show_id: int, air_date) -> Optional[tuple[int, int, str]]:
        """For daily shows: find season/episode by air date."""
        show = self._get(f"/tv/{show_id}")
        iso = air_date.isoformat()
        for s in show.get("seasons") or []:
            sd = s.get("air_date") or ""
            if sd and sd[:4] > iso[:4]:
                continue
            season = self._get(f"/tv/{show_id}/season/{s['season_number']}")
            for ep in season.get("episodes") or []:
                if ep.get("air_date") == iso:
                    return s["season_number"], ep["episode_number"], ep.get("name") or ""
        return None
