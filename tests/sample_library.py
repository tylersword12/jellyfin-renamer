"""Create a fake 'Downloads' folder full of typically-named files (empty files)."""
from pathlib import Path

FILES = [
    "Breaking.Bad.S01E01.720p.BluRay.x264-DEMAND.mkv",
    "Breaking.Bad.S01E01.720p.BluRay.x264-DEMAND.en.srt",
    "breaking bad/Season 2/Breaking.Bad.S02E03.1080p.mkv",
    "The.Office.US.S03E05E06.HDTV.x264.mkv",
    "Doctor.Who.2005.S01E01.Rose.mkv",
    "Doctor.Who.2005.S01E02.mkv",
    "Firefly - 01x01 - Serenity.mkv",
    "Some Show/Season 3/05 - The Episode.mkv",
    "Some Anime - 05 [1080p].mkv",
    "Shogun.2024.S01.Special.mkv",
    "Inception.2010.1080p.BluRay.x264/Inception.2010.1080p.BluRay.x264.mkv",
    "Inception.2010.1080p.BluRay.x264/Inception.2010.1080p.BluRay.x264.en.forced.srt",
    "Inception.2010.1080p.BluRay.x264/Inception.2010.1080p.BluRay.x264.nfo",
    "Inception.2010.1080p.BluRay.x264/sample-inception.mkv",
    "The.Matrix.1999.720p/The.Matrix.1999.720p.mkv",
    "The.Matrix.1999.720p/Subs/2_English.srt",
    "The.Matrix.1999.720p/Subs/3_Spanish.srt",
    "The.Matrix.1999.2160p/The.Matrix.1999.2160p.mkv",
    "Kill.Bill.Vol.1.2003.CD1.avi",
    "Kill.Bill.Vol.1.2003.CD2.avi",
    "Harry.Potter.and.the.Deathly.Hallows.Part.2.2011.mkv",
    "Big Movie (2019)/Featurettes/Making Of.mkv",
    "notes.txt",
]


def make(root: Path) -> Path:
    for rel in FILES:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\0" * 16)
    return root


if __name__ == "__main__":
    import sys
    make(Path(sys.argv[1]))
