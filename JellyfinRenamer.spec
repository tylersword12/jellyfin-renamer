# PyInstaller build recipe. Build with:  pyinstaller JellyfinRenamer.spec
# Produces a single dist/JellyfinRenamer.exe with everything inside it.
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
# guessit / babelfish / rebulk load data files at runtime; pymediainfo ships MediaInfo.dll
for pkg in ("guessit", "babelfish", "rebulk", "pymediainfo", "dateutil"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
datas += [("assets/icon.ico", "assets")]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "PIL", "numpy"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="JellyfinRenamer",
    console=False,          # GUI app: no black console window
    icon="assets/icon.ico",
    upx=False,              # UPX-packed exes trigger more antivirus false positives
    version="version_info.txt",
)
