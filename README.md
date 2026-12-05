# Jellyfin Renamer

A small app for **Windows and Linux** that you point at a folder of downloaded TV shows and movies.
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
  (`%APPDATA%\JellyfinRenamer\undo` on Windows, `~/.config/JellyfinRenamer/undo` on Linux),
  and **Undo a previous run** puts files back.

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

## Download

Get the latest version from the **Releases** page on the right of the GitHub repository:

| File | For |
|------|-----|
| `JellyfinRenamer.exe` | Windows 10/11 |
| `JellyfinRenamer-linux-x86_64.tar.gz` | Linux PCs and servers (Intel/AMD) |
| `JellyfinRenamer-linux-arm64.tar.gz` | Raspberry Pi 4/5 and other 64-bit ARM boards |

> Windows SmartScreen may warn the first time because the exe isn't code-signed.
> Click *More info*, then *Run anyway*.

## Linux

```bash
tar -xzf JellyfinRenamer-linux-x86_64.tar.gz      # or -arm64
sudo mv JellyfinRenamer /usr/local/bin/           # optional, so you can run it from anywhere
```

On a Linux **desktop**, run `JellyfinRenamer` and the same window opens as on Windows.

On a **server without a desktop** (the usual Jellyfin setup), it works from the terminal.
It previews by default and only changes files when you add `--apply`:

```bash
JellyfinRenamer /srv/downloads                               # preview what would happen
JellyfinRenamer /srv/downloads --apply                       # do it
JellyfinRenamer /srv/downloads --dest /srv/media --apply     # put results in your media folder
JellyfinRenamer --undo-last                                  # put the last run back
JellyfinRenamer --help                                       # all options
```

(`--cli` is optional on a server. On a desktop it forces terminal mode instead of the window.)

**Run it on a schedule.** `--skip-review` makes it rename only the files it is sure about
and leave anything it had to guess for you to look at. Example crontab line (`crontab -e`)
that runs every 30 minutes:

```
*/30 * * * * /usr/local/bin/JellyfinRenamer --cli /srv/downloads --dest /srv/media --apply --skip-review >> ~/jellyfin-renamer.log 2>&1
```

**Tips**

* Run it as a user who can write to both folders. After moving files, make sure the
  `jellyfin` user can still read them (for example `sudo chown -R jellyfin:jellyfin /srv/media`
  if that's how your library is set up).
* If Jellyfin runs in Docker, point the tool at the folders on the **host** (the ones you
  mounted into the container), not the paths inside the container.
* File names are kept Windows-safe even on Linux, so the library still works if you
  browse it over a Windows share (SMB).
* The Linux builds need glibc 2.35 or newer. That covers Ubuntu 22.04+, Debian 12+,
  Raspberry Pi OS Bookworm, Fedora 36+ and current Arch/Manjaro. On older systems,
  run it from source (see below).

## Building (GitHub Actions)

Every push to GitHub builds all three versions on the **Actions** tab. It runs the
tests, builds Windows, Linux x86_64 and Linux ARM64, and checks that each build
really renames a sample folder (and that the window opens on Linux). Download the
builds from a run's *Artifacts* section.

**Releases are automatic.** To publish a new version, change `__version__` in
`jfrenamer/__init__.py` (for example to `1.2.0`), optionally add `release-notes/v1.2.0.md`,
and push to main. When the builds pass, a `v1.2.0` release is published with all three
files attached. Pushes that don't change the version just build, without releasing.
Pushing a `v*` tag yourself also works.

## TMDB key (optional, free)

Create an account at themoviedb.org, then go to *Settings → API* and request a key
(choose "Developer", any description is fine). Paste either the **API Key** or the
**API Read Access Token** into the app. It's stored only on your computer, in
`%APPDATA%\JellyfinRenamer\settings.json` (Windows) or `~/.config/JellyfinRenamer/settings.json` (Linux).
From the command line, pass it with `--tmdb-key YOUR_KEY`.

## Running from source / command line

```
pip install -r requirements.txt
python main.py                                   # GUI
python main.py --cli "D:\Downloads"              # preview in the terminal
python main.py --cli "D:\Downloads" --apply      # do it
python main.py --cli --undo-last
python main.py --cli --help                      # all options
```

The Windows exe accepts the same `--cli` options: `JellyfinRenamer.exe --cli "D:\Downloads"`.
From source on Linux, use `python3 main.py`. You need Python 3.10+, and `python3-tk` for the window.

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
JellyfinRenamer.spec       PyInstaller recipe (single-file exe / Linux binary)
.github/workflows/build.yml  GitHub Actions: Windows + Linux x86_64 + Linux ARM64
```
