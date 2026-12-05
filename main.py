"""Entry point.

    JellyfinRenamer                      open the window
    JellyfinRenamer "D:\\Downloads"       open the window with that folder filled in
    JellyfinRenamer --cli <folder> ...   command-line mode (see --cli --help)

On a Linux server without a desktop, command-line mode is used automatically.
"""
import multiprocessing
import os
import sys


def _attach_console():
    """The Windows exe is a windowed app; when started from cmd/PowerShell
    with --cli, hook up to that console so printed output is visible."""
    if sys.platform != "win32" or sys.stdout is not None:
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = sys.stdout
            print()
    except Exception:
        pass


def _has_display() -> bool:
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _cli(args) -> None:
    _attach_console()
    from jfrenamer.cli import main
    sys.exit(main(args))


def run():
    args = sys.argv[1:]
    if args and args[0] == "--cli":
        _cli(args[1:])
    if not _has_display():
        _cli(args)  # headless Linux server: command-line mode
    try:
        from jfrenamer.gui import main
    except ImportError as e:  # Python without tkinter
        print(f"The window can't open here ({e}). Using command-line mode.", file=sys.stderr)
        _cli(args)
    start = args[0] if args and os.path.isdir(args[0]) else None
    main(start)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
