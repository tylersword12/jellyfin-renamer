import os

import pytest

from jfrenamer import executor, naming
from jfrenamer.models import CONFLICT, INCOMPLETE, OK, REVIEW, SKIPPED, UNCHANGED
from jfrenamer.planner import Options, build_plan
from tests.sample_library import make


@pytest.fixture(autouse=True)
def _appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))


def plan_for(root, **kw):
    items, _ = build_plan(Options(source=root, **kw))
    return {str(it.src.relative_to(root)).replace(os.sep, "/"): it for it in items}


def rel(it, root):
    return str(it.dst.relative_to(root)).replace(os.sep, "/") if it.dst else None


def test_tv_and_movies(tmp_path):
    root = make(tmp_path / "dl")
    p = plan_for(root)
    assert rel(p["Breaking.Bad.S01E01.720p.BluRay.x264-DEMAND.mkv"], root) == \
        "TV Shows/Breaking Bad/Season 01/Breaking Bad S01E01.mkv"
    assert rel(p["Breaking.Bad.S01E01.720p.BluRay.x264-DEMAND.en.srt"], root) == \
        "TV Shows/Breaking Bad/Season 01/Breaking Bad S01E01.en.srt"
    # lower-case folder name harmonised with the other episode
    assert rel(p["breaking bad/Season 2/Breaking.Bad.S02E03.1080p.mkv"], root) == \
        "TV Shows/Breaking Bad/Season 02/Breaking Bad S02E03.mkv"
    assert rel(p["The.Office.US.S03E05E06.HDTV.x264.mkv"], root).endswith("S03E05-E06.mkv")
    assert rel(p["Doctor.Who.2005.S01E02.mkv"], root) == \
        "TV Shows/Doctor Who (2005)/Season 01/Doctor Who (2005) S01E02.mkv"
    assert rel(p["Some Show/Season 3/05 - The Episode.mkv"], root) == \
        "TV Shows/Some Show/Season 03/Some Show S03E05 - The Episode.mkv"
    assert rel(p["Inception.2010.1080p.BluRay.x264/Inception.2010.1080p.BluRay.x264.mkv"], root) == \
        "Movies/Inception (2010)/Inception (2010).mkv"
    assert rel(p["Inception.2010.1080p.BluRay.x264/Inception.2010.1080p.BluRay.x264.en.forced.srt"], root) == \
        "Movies/Inception (2010)/Inception (2010).en.forced.srt"
    assert rel(p["Kill.Bill.Vol.1.2003.CD2.avi"], root) == \
        "Movies/Kill Bill Vol. 1 (2003)/Kill Bill Vol. 1 (2003)-part2.avi"
    assert rel(p["Harry.Potter.and.the.Deathly.Hallows.Part.2.2011.mkv"], root).startswith(
        "Movies/Harry Potter and the Deathly Hallows Part 2 (2011)/")
    assert p["Some Anime - 05 [1080p].mkv"].status == REVIEW
    assert p["Shogun.2024.S01.Special.mkv"].status == INCOMPLETE
    assert p["Inception.2010.1080p.BluRay.x264/sample-inception.mkv"].status == SKIPPED
    assert p["Big Movie (2019)/Featurettes/Making Of.mkv"].status == SKIPPED


def test_two_versions_get_labels(tmp_path):
    root = make(tmp_path / "dl")
    p = plan_for(root)
    a = rel(p["The.Matrix.1999.720p/The.Matrix.1999.720p.mkv"], root)
    b = rel(p["The.Matrix.1999.2160p/The.Matrix.1999.2160p.mkv"], root)
    assert a == "Movies/The Matrix (1999)/The Matrix (1999) - 720p.mkv"
    assert b == "Movies/The Matrix (1999)/The Matrix (1999) - 2160p.mkv"
    assert rel(p["The.Matrix.1999.720p/Subs/2_English.srt"], root).endswith("720p.en.srt")


def test_conflict_when_same_target(tmp_path):
    root = tmp_path / "dl"
    root.mkdir()
    for n in ["Show.S01E01.mkv", "Show.S01E01.PROPER.mkv"]:
        (root / n).write_bytes(b"x")
    p = plan_for(root)
    assert all(it.status == CONFLICT and not it.effective_enabled for it in p.values())


def test_no_split_and_dest(tmp_path):
    root = make(tmp_path / "dl")
    out = tmp_path / "library"
    items, _ = build_plan(Options(source=root, dest=out, split_folders=False))
    for it in items:
        if it.dst:
            assert out in it.dst.parents


def test_apply_is_idempotent_and_undo(tmp_path):
    root = make(tmp_path / "dl")
    before = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    items, _ = build_plan(Options(source=root))
    res = executor.apply_plan(items, source=root)
    assert res.done > 0 and not res.failed
    # second run: nothing left to do
    again, _ = build_plan(Options(source=root))
    todo = [it for it in again if it.effective_enabled]
    assert todo == [], [(str(t.src), str(t.dst)) for t in todo]
    assert any(it.status == UNCHANGED for it in again)
    # undo puts everything back
    log = executor.list_undo_logs()[0]
    r = executor.undo(log)
    assert not r.failed
    after = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    assert after == before


def test_force_movie(tmp_path):
    root = tmp_path / "dl"
    root.mkdir()
    (root / "Some.Film.2015.mkv").write_bytes(b"x")
    (root / "Weird Name 12.mkv").write_bytes(b"x")
    p = plan_for(root, force="movie")
    assert all(it.kind == "movie" for it in p.values())


def test_nfo_metadata_wins(tmp_path):
    root = tmp_path / "dl"
    root.mkdir()
    (root / "x123.mkv").write_bytes(b"x")
    (root / "x123.nfo").write_text(
        "<?xml version='1.0'?><episodedetails><showtitle>Real Show</showtitle>"
        "<season>2</season><episode>4</episode><title>Good One</title></episodedetails>")
    p = plan_for(root)
    assert rel(p["x123.mkv"], root) == "TV Shows/Real Show/Season 02/Real Show S02E04 - Good One.mkv"


def test_clean_windows_names():
    assert naming.clean('Star Wars: Episode IV "A New Hope"?') == "Star Wars - Episode IV A New Hope"
    assert naming.clean("CON") == "_CON"
    assert naming.clean("Trailing dots...") == "Trailing dots"


def test_case_only_rename(tmp_path):
    root = tmp_path / "dl"
    (root / "TV Shows" / "Firefly" / "Season 01").mkdir(parents=True)
    f = root / "TV Shows" / "Firefly" / "Season 01" / "firefly S01E01.mkv"
    f.write_bytes(b"x")
    items, _ = build_plan(Options(source=root))
    executor.apply_plan(items, source=root)
    assert (root / "TV Shows" / "Firefly" / "Season 01" / "Firefly S01E01.mkv").exists()


def test_tmdb_lookup(tmp_path, monkeypatch):
    from jfrenamer.tmdb import Tmdb

    def fake_get(self, path, **params):
        if path == "/search/tv":
            return {"results": [{"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}]}
        if path == "/tv/1396/season/1":
            return {"episodes": [{"episode_number": 1, "name": "Pilot"}]}
        if path == "/search/movie":
            return {"results": [{"id": 27205, "title": "Inception", "release_date": "2010-07-15"}]}
        return {}

    monkeypatch.setattr(Tmdb, "_get", fake_get)
    root = tmp_path / "dl"
    root.mkdir()
    (root / "breaking.bad.s01e01.mkv").write_bytes(b"x")
    (root / "Inception.mkv").write_bytes(b"x")
    p = plan_for(root, use_tmdb=True, tmdb_key="abc", add_tmdb_id=True)
    assert rel(p["breaking.bad.s01e01.mkv"], root) == \
        "TV Shows/Breaking Bad (2008) [tmdbid-1396]/Season 01/Breaking Bad (2008) S01E01 - Pilot.mkv"
    assert rel(p["Inception.mkv"], root) == \
        "Movies/Inception (2010) [tmdbid-27205]/Inception (2010).mkv"
    assert p["Inception.mkv"].status == OK


def test_tmdb_bad_key_is_reported(tmp_path, monkeypatch):
    from jfrenamer.tmdb import Tmdb, TmdbError

    def boom(self, path, **params):
        raise TmdbError("TMDB rejected the API key (401).")

    monkeypatch.setattr(Tmdb, "_get", boom)
    root = tmp_path / "dl"
    root.mkdir()
    (root / "Show.S01E01.mkv").write_bytes(b"x")
    items, warnings = build_plan(Options(source=root, use_tmdb=True, tmdb_key="bad"))
    assert warnings and "401" in warnings[0]
    assert items[0].status == OK


def test_cli_skip_review(tmp_path):
    from jfrenamer.cli import main
    root = tmp_path / "dl"
    root.mkdir()
    (root / "Some Anime - 05.mkv").write_bytes(b"x")      # Review (season assumed)
    (root / "Firefly.S01E01.mkv").write_bytes(b"x")       # OK
    assert main([str(root), "--apply", "--skip-review"]) == 0
    assert (root / "Some Anime - 05.mkv").exists()
    assert (root / "TV Shows" / "Firefly" / "Season 01" / "Firefly S01E01.mkv").exists()
