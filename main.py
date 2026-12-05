"""Entry point. Starts the GUI, or the command-line mode with --cli."""
import multiprocessing
import sys


def _attach_console():
    """The exe is a windowed app; when started from cmd/PowerShell with --cli,
    hook up to that console so printed output is visible."""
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


def run():
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        _attach_console()
        from jfrenamer.cli import main
        sys.exit(main(sys.argv[2:]))
    from jfrenamer.gui import main
    main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
