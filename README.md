# Jellyfin Renamer

A small Windows app you point at a folder of downloaded TV shows and movies.
It works out what each file is and renames and sorts everything into the layout
Jellyfin expects. It shows you a full preview first, and every run can be undone.

Example (with the optional TMDB lookup switched on, which adds the episode titles):

```
Downloads\                                  Downloads\
  Breaking.Bad.S01E01.720p.BluRay-GRP.mkv     TV Shows\
  Breaking.Bad.S01E01.720p.BluRay-GRP.en.srt    Breaking Bad\
  The.Office.US.S03E05E06.HDTV.mkv                Season 01\
  Inception.2010.1080p.BluRay.x264\                 Breaking Bad S01E01 - Pilot.mkv
    Inception.2010.1080p.BluRay.x264.mkv            Breaking Bad S01E01 - Pilot.en.srt
    Subs\2_English.srt                        The Office (US)\Season 03\
  random_download_123.mp4  (tagged)              The Office (US) S03E05-E06.mkv
                                              Movies\
                                                Inception (2010)\
                                                  Inception (2010).mkv
                                                  Inception (2010).en.srt
```

## How it works out what a file is

For every video file it checks, in this order (you can flip the first two):

1. **Metadata.** It reads Kodi/Jellyfin `.nfo` files (`episodedetails`, `movie`, `tvshow.nfo`)
   and the tags embedded in the file through MediaInfo (MP4 TV tags, Matroska
   collection/season/part tags, and title tags that hold a release name).
2. **The file name**, parsed with [guessit](https://github.com/guessit-io/guessit).
   It understands `S01E02`, `1x02`, `S03E05E06`, dates, years, `CD1/CD2`, quality tags and so on.
   If the file name alone isn't enough, it also looks at the parent folders
   (`Some Show\Season 3\05 - Title.mkv`).
3. **TMDB (optional).** With a free API key it can fetch the official name, year,
   TMDB id and episode titles.

All episodes of the same show get the same show name and year, even when only
some of the files mention the year.

## What it does

* Episodes go to `Show (Year)\Season 01\Show (Year) S01E01[-E02][ - Episode Title].ext`
* Movies go to `Title (Year)\Title (Year).ext`, with `-part1`/`-part2` for multi-file movies
  and ` - 1080p` / ` - 2160p` when you have two versions of the same movie
* Subtitles follow their video and keep their language tags (`.en.srt`, `.en.forced.srt`, `.es.srt`),
  including the `Subs\2_English.srt` folders that come with many releases
* Optionally adds `[tmdbid-12345]` to folder names, which gives Jellyfin an exact match
* Optionally sorts into separate `Movies` and `TV Shows` folders (handy for two Jellyfin libraries)
* Moves, or copies if you want to keep the originals
* Deletes folders that end up empty (it never deletes files)
* Skips `sample` files and anything inside `Extras`, `Featurettes`, `Trailers` and similar folders
* Files that are already named correctly are left alone, so running it again is safe
* Nothing happens until you press **Rename**. Every run writes an undo log
  (`%APPDATA%\JellyfinRenamer\undo`), and **Undo a previous run** puts files back.

### In the preview

| Colour  | Meaning |
|---------|---------|
| white   | confident, will be renamed |
| yellow  | **Review**: will be renamed, but something was guessed (for example no season number, so Season 01 was assumed) |
| orange  | **Incomplete**: not enough information, so it's unticked |
| red     | **Conflict**: two files want the same name, or the target already exists, so it's unticked |
| grey    | skipped or already correct |

Click the box to tick or untick a file. Double-click a row to type your own new name.
Right-click to open the containing folder.

## Getting the .exe (built by GitHub)

1. Create a new repository on GitHub and upload everything in this folder (keep the `.github` folder).
2. Open the **Actions** tab. The *Build Windows EXE* workflow runs automatically. It runs the tests,
   builds the exe, and checks that the exe actually renames a sample folder.
3. When it's green, open the run and download **JellyfinRenamer** from *Artifacts* at the bottom.
   That's a zip containing `JellyfinRenamer.exe`.

For a proper download page, create a tag starting with `v` (for example on the
*Releases* page: *Draft a new release*, then tag `v1.0.0`). The workflow attaches the
exe to that release.

> Windows SmartScreen may warn the first time because the exe isn't code-signed.
> Click *More info*, then *Run anyway*.

## TMDB key (optional, free)

Create an account at themoviedb.org, then go to *Settings → API* and request a key
(choose "Developer", any description is fine). Paste either the **API Key** or the
**API Read Access Token** into the app. It's stored only on your PC, in
`%APPDATA%\JellyfinRenamer\settings.json`.

## Running from source / command line

```
pip install -r requirements.txt
python main.py                                   # GUI
python main.py --cli "D:\Downloads"              # preview in the terminal
python main.py --cli "D:\Downloads" --apply      # do it
python main.py --cli --undo-last
python main.py --cli --help                      # all options
```

The exe accepts the same `--cli` options: `JellyfinRenamer.exe --cli "D:\Downloads"`.

Run the tests with `pip install pytest` and then `python -m pytest`.

## Project layout

```
main.py                    entry point (GUI, or CLI with --cli)
jfrenamer/parse.py         combines metadata + guessit into one answer per file
jfrenamer/metadata.py      .nfo and embedded tag reading (MediaInfo)
jfrenamer/tmdb.py          optional TMDB lookups
jfrenamer/naming.py        Jellyfin naming rules + Windows-safe file names
jfrenamer/planner.py       scans the folder, builds the preview, subtitles, conflicts
jfrenamer/executor.py      does the renames, writes undo logs, undoes
jfrenamer/gui.py           the window
JellyfinRenamer.spec       PyInstaller recipe for the one-file exe
.github/workflows/build.yml  GitHub Actions build
```
