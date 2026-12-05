"""Windows GUI (tkinter - ships with Python, no extra install)."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Optional

from . import APP_NAME, __version__, settings
from .executor import apply_plan, describe_log, list_undo_logs, undo
from .metadata import mediainfo_available
from .models import (CONFLICT, DONE, FAILED, INCOMPLETE, OK, REVIEW, SKIPPED,
                     UNCHANGED, PlanItem)
from .naming import clean
from .parse import AUTO, FORCE_MOVIE, FORCE_TV
from .planner import Options, build_plan

TYPE_CHOICES = {"Auto-detect (shows and movies)": AUTO,
                "Everything is a TV show": FORCE_TV,
                "Everything is a movie": FORCE_MOVIE}
ROW_TAGS = {OK: "ok", REVIEW: "review", CONFLICT: "conflict", INCOMPLETE: "incomplete",
            UNCHANGED: "muted", SKIPPED: "muted", DONE: "done", FAILED: "failed"}
TMDB_KEY_URL = "https://www.themoviedb.org/settings/api"


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / name


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} {__version__}")
        self.geometry("1280x780")
        self.minsize(900, 560)
        try:
            self.iconbitmap(default=str(resource("icon.ico")))
        except Exception:
            pass

        self.items: list[PlanItem] = []
        self.row_of: dict[str, PlanItem] = {}
        self.plan_opts: Optional[Options] = None
        self.worker: Optional[threading.Thread] = None
        self.cancel = threading.Event()
        self.q: queue.Queue = queue.Queue()

        s = settings.load()
        self.v_source = tk.StringVar(value=s.get("source", ""))
        self.v_dest = tk.StringVar(value=s.get("dest", ""))
        type_label = next((k for k, v in TYPE_CHOICES.items() if v == s.get("force", AUTO)),
                          next(iter(TYPE_CHOICES)))
        self.v_type = tk.StringVar(value=type_label)
        self.v_prefer_meta = tk.BooleanVar(value=s.get("prefer_metadata", True))
        self.v_split = tk.BooleanVar(value=s.get("split_folders", True))
        self.v_movies_folder = tk.StringVar(value=s.get("movies_folder", "Movies"))
        self.v_tv_folder = tk.StringVar(value=s.get("tv_folder", "TV Shows"))
        self.v_subs = tk.BooleanVar(value=s.get("include_subtitles", True))
        self.v_ep_titles = tk.BooleanVar(value=s.get("episode_titles", True))
        self.v_remove_empty = tk.BooleanVar(value=s.get("remove_empty", True))
        self.v_copy = tk.StringVar(value=s.get("mode", "move"))
        self.v_tmdb = tk.BooleanVar(value=s.get("use_tmdb", False))
        self.v_tmdb_key = tk.StringVar(value=s.get("tmdb_key", ""))
        self.v_tmdb_id = tk.BooleanVar(value=s.get("add_tmdb_id", False))
        self.v_show_all = tk.BooleanVar(value=s.get("show_all", True))
        self.v_status = tk.StringVar(value="Pick a folder and press Scan.")

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)

    # ================================================================== layout
    def _build(self):
        style = ttk.Style(self)
        for theme in ("vista", "clam"):  # native look on Windows, clean look on Linux
            if theme in style.theme_names():
                style.theme_use(theme)
                break
        style.configure("Treeview", rowheight=24)
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))

        pad = dict(padx=6, pady=3)
        top = ttk.Frame(self, padding=(10, 8, 10, 0))
        top.pack(fill="x")

        # ---- folders
        f = ttk.LabelFrame(top, text="Folders", padding=8)
        f.pack(fill="x")
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="Downloads folder:").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(f, textvariable=self.v_source).grid(row=0, column=1, sticky="ew", **pad)
        ttk.Button(f, text="Browse...", command=lambda: self._browse(self.v_source)).grid(row=0, column=2, **pad)
        ttk.Label(f, text="Put results in:").grid(row=1, column=0, sticky="w", **pad)
        ttk.Entry(f, textvariable=self.v_dest).grid(row=1, column=1, sticky="ew", **pad)
        ttk.Button(f, text="Browse...", command=lambda: self._browse(self.v_dest)).grid(row=1, column=2, **pad)
        ttk.Label(f, text="Leave empty to organise inside the downloads folder itself.",
                  foreground="#666").grid(row=2, column=1, sticky="w", padx=6)

        # ---- options
        o = ttk.LabelFrame(top, text="Options", padding=8)
        o.pack(fill="x", pady=(8, 0))
        left, mid, right = ttk.Frame(o), ttk.Frame(o), ttk.Frame(o)
        left.grid(row=0, column=0, sticky="nw", padx=(0, 24))
        mid.grid(row=0, column=1, sticky="nw", padx=(0, 24))
        right.grid(row=0, column=2, sticky="nw")
        o.columnconfigure(2, weight=1)

        row = ttk.Frame(left)
        row.pack(anchor="w", pady=2)
        ttk.Label(row, text="Content:").pack(side="left")
        ttk.Combobox(row, textvariable=self.v_type, values=list(TYPE_CHOICES), state="readonly",
                     width=30).pack(side="left", padx=6)
        ttk.Checkbutton(left, text="Trust embedded metadata / .nfo files over file names",
                        variable=self.v_prefer_meta).pack(anchor="w", pady=2)
        ttk.Checkbutton(left, text="Add episode titles to file names (when known)",
                        variable=self.v_ep_titles).pack(anchor="w", pady=2)
        ttk.Checkbutton(left, text="Move subtitles (.srt, .ass...) along with their video",
                        variable=self.v_subs).pack(anchor="w", pady=2)

        row = ttk.Frame(mid)
        row.pack(anchor="w", pady=2)
        ttk.Checkbutton(row, text="Sort into separate folders:", variable=self.v_split).pack(side="left")
        row = ttk.Frame(mid)
        row.pack(anchor="w", padx=(22, 0))
        ttk.Label(row, text="Movies").pack(side="left")
        ttk.Entry(row, textvariable=self.v_movies_folder, width=12).pack(side="left", padx=4)
        ttk.Label(row, text="Shows").pack(side="left", padx=(6, 0))
        ttk.Entry(row, textvariable=self.v_tv_folder, width=12).pack(side="left", padx=4)
        ttk.Checkbutton(mid, text="Delete folders that are left empty",
                        variable=self.v_remove_empty).pack(anchor="w", pady=2)
        row = ttk.Frame(mid)
        row.pack(anchor="w", pady=2)
        ttk.Radiobutton(row, text="Move files", value="move", variable=self.v_copy).pack(side="left")
        ttk.Radiobutton(row, text="Copy files (keeps originals)", value="copy",
                        variable=self.v_copy).pack(side="left", padx=10)

        ttk.Checkbutton(right, text="Look up official names, years and episode titles on TMDB",
                        variable=self.v_tmdb).pack(anchor="w", pady=2)
        row = ttk.Frame(right)
        row.pack(anchor="w", padx=(22, 0), pady=2)
        ttk.Label(row, text="API key:").pack(side="left")
        ttk.Entry(row, textvariable=self.v_tmdb_key, show="•", width=26).pack(side="left", padx=4)
        link = ttk.Label(row, text="get a free key", foreground="#0a64c8", cursor="hand2")
        link.pack(side="left", padx=4)
        link.bind("<Button-1>", lambda e: webbrowser.open(TMDB_KEY_URL))
        ttk.Checkbutton(right, text="Add [tmdbid-...] to folder names (best Jellyfin matching)",
                        variable=self.v_tmdb_id).pack(anchor="w", padx=(22, 0), pady=2)
        if not mediainfo_available():
            ttk.Label(right, text="MediaInfo not found: embedded tags won't be read.",
                      foreground="#b35900").pack(anchor="w", pady=2)

        # ---- action bar
        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        self.b_scan = ttk.Button(bar, text="1. Scan / Preview", command=self.scan, style="Accent.TButton")
        self.b_scan.pack(side="left")
        self.b_apply = ttk.Button(bar, text="2. Rename checked files", command=self.apply,
                                  style="Accent.TButton", state="disabled")
        self.b_apply.pack(side="left", padx=6)
        self.b_cancel = ttk.Button(bar, text="Cancel", command=self.cancel.set, state="disabled")
        self.b_cancel.pack(side="left")
        ttk.Button(bar, text="Undo a previous run...", command=self.undo_dialog).pack(side="right")
        ttk.Checkbutton(bar, text="Show skipped & unchanged files", variable=self.v_show_all,
                        command=self._fill).pack(side="right", padx=12)
        ttk.Button(bar, text="Uncheck all", command=lambda: self._set_all(False)).pack(side="right")
        ttk.Button(bar, text="Check all", command=lambda: self._set_all(True)).pack(side="right", padx=4)

        # ---- table
        tf = ttk.Frame(self, padding=(10, 0))
        tf.pack(fill="both", expand=True)
        cols = ("use", "status", "type", "original", "new", "source", "note")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="extended")
        heads = {"use": ("", 34), "status": ("Status", 80), "type": ("Type", 64),
                 "original": ("Current name", 300), "new": ("New name", 420),
                 "source": ("Info from", 90), "note": ("Notes", 220)}
        for c, (text, w) in heads.items():
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, minwidth=30, stretch=c in ("original", "new", "note"),
                             anchor="center" if c == "use" else "w")
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        self.tree.tag_configure("review", background="#fff6d5")
        self.tree.tag_configure("conflict", background="#ffdede")
        self.tree.tag_configure("incomplete", background="#ffe9d6")
        self.tree.tag_configure("failed", background="#ffc4c4")
        self.tree.tag_configure("done", background="#dcf5dc")
        self.tree.tag_configure("muted", foreground="#888")
        self.tree.tag_configure("sidecar", foreground="#555")

        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<space>", lambda e: self._toggle_selected())
        self.tree.bind("<Button-3>", self._on_right)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Check", command=lambda: self._set_selected(True))
        self.menu.add_command(label="Uncheck", command=lambda: self._set_selected(False))
        self.menu.add_separator()
        self.menu.add_command(label="Edit new name...", command=self._edit_selected)
        self.menu.add_command(label="Open containing folder", command=self._open_folder)

        hint = ttk.Label(self, foreground="#666", padding=(10, 2),
                         text="Click the box to include/exclude a file - double-click a row to type a "
                              "different new name - yellow rows are guesses worth a quick look.")
        hint.pack(fill="x")

        # ---- status bar
        sb = ttk.Frame(self, padding=(10, 4, 10, 8))
        sb.pack(fill="x")
        ttk.Label(sb, textvariable=self.v_status).pack(side="left")
        self.progress = ttk.Progressbar(sb, length=260, mode="determinate")
        self.progress.pack(side="right")

    # ================================================================ helpers
    def _browse(self, var: tk.StringVar):
        d = filedialog.askdirectory(initialdir=var.get() or self.v_source.get() or str(Path.home()))
        if d:
            var.set(os.path.normpath(d))

    def _read_options(self) -> Optional[Options]:
        src = self.v_source.get().strip().strip('"')
        if not src or not Path(src).is_dir():
            messagebox.showerror(APP_NAME, "Please choose a downloads folder that exists.")
            return None
        dest = self.v_dest.get().strip().strip('"')
        if self.v_tmdb.get() and not self.v_tmdb_key.get().strip():
            messagebox.showwarning(APP_NAME, "TMDB lookup is ticked but there's no API key.\n"
                                   "It will be skipped this time.")
        return Options(
            source=Path(src).resolve(),
            dest=Path(dest).resolve() if dest else None,
            force=TYPE_CHOICES.get(self.v_type.get(), AUTO),
            prefer_metadata=self.v_prefer_meta.get(),
            split_folders=self.v_split.get(),
            movies_folder=clean(self.v_movies_folder.get()) or "Movies",
            tv_folder=clean(self.v_tv_folder.get()) or "TV Shows",
            include_subtitles=self.v_subs.get(),
            episode_titles=self.v_ep_titles.get(),
            use_tmdb=self.v_tmdb.get(),
            tmdb_key=self.v_tmdb_key.get().strip(),
            add_tmdb_id=self.v_tmdb_id.get(),
        )

    def _save_settings(self):
        settings.save({
            "source": self.v_source.get(), "dest": self.v_dest.get(),
            "force": TYPE_CHOICES.get(self.v_type.get(), AUTO),
            "prefer_metadata": self.v_prefer_meta.get(), "split_folders": self.v_split.get(),
            "movies_folder": self.v_movies_folder.get(), "tv_folder": self.v_tv_folder.get(),
            "include_subtitles": self.v_subs.get(), "episode_titles": self.v_ep_titles.get(),
            "remove_empty": self.v_remove_empty.get(), "mode": self.v_copy.get(),
            "use_tmdb": self.v_tmdb.get(), "tmdb_key": self.v_tmdb_key.get(),
            "add_tmdb_id": self.v_tmdb_id.get(), "show_all": self.v_show_all.get(),
        })

    def _busy(self, busy: bool):
        self.b_scan.configure(state="disabled" if busy else "normal")
        self.b_cancel.configure(state="normal" if busy else "disabled")
        self.b_apply.configure(state="disabled" if busy or not self.items else "normal")
        self.configure(cursor="watch" if busy else "")

    def _run(self, fn, done):
        """Run fn in a background thread; call done(result) on the UI thread."""
        self.cancel.clear()
        self._busy(True)

        def progress(i, n, text):
            self.q.put(("progress", (i, n, text)))

        def work():
            try:
                self.q.put(("done", (done, fn(progress), None)))
            except Exception as e:  # report, don't crash the window
                self.q.put(("done", (done, None, e)))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "progress":
                    i, n, text = payload
                    if n:
                        self.progress.configure(mode="determinate", maximum=n, value=i)
                    else:
                        self.progress.configure(mode="indeterminate")
                        self.progress.step(5)
                    self.v_status.set(text)
                elif kind == "done":
                    done, result, err = payload
                    self._busy(False)
                    self.progress.configure(mode="determinate", value=0)
                    if err:
                        messagebox.showerror(APP_NAME, f"Something went wrong:\n\n{err}")
                        self.v_status.set("Error - see message.")
                    else:
                        done(result)
        except queue.Empty:
            pass
        self.after(80, self._poll)

    # ================================================================== scan
    def scan(self):
        opts = self._read_options()
        if not opts:
            return
        self._save_settings()
        self.plan_opts = opts
        self._run(lambda progress: build_plan(opts, progress, self.cancel), self._scan_done)

    def _scan_done(self, result):
        self.items, warnings = result
        self._fill()
        if warnings:
            messagebox.showwarning(APP_NAME, "\n\n".join(warnings))

    def _out_root(self) -> Path:
        o = self.plan_opts
        return (o.dest or o.source) if o else Path(".")

    def _fill(self):
        self.tree.delete(*self.tree.get_children())
        self.row_of.clear()
        if not self.plan_opts:
            return
        src_root, out_root = self.plan_opts.source, self._out_root()
        show_all = self.v_show_all.get()
        for it in self.items:
            if not show_all and it.status in (SKIPPED, UNCHANGED) and not it.is_sidecar:
                continue
            if not show_all and it.is_sidecar and it.parent and it.parent.status in (SKIPPED, UNCHANGED) \
                    and it.status == UNCHANGED:
                continue
            iid = self.tree.insert("", "end", values=self._values(it, src_root, out_root),
                                   tags=self._tags(it))
            self.row_of[iid] = it
        self._summary()

    def _values(self, it: PlanItem, src_root: Path, out_root: Path):
        def show(p: Optional[Path], root: Path) -> str:
            if not p:
                return ""
            try:
                return str(p.relative_to(root))
            except ValueError:
                return str(p)
        indent = "      ↳ " if it.is_sidecar else ""
        if it.is_sidecar:
            mark = "☑" if it.effective_enabled else "☐"
        else:
            mark = "☑" if it.enabled and it.dst else ("☐" if it.status not in (DONE,) else "✓")
        return (mark, it.status, it.kind, indent + show(it.src, src_root),
                indent + show(it.dst, out_root), it.info_source, it.note)

    def _tags(self, it: PlanItem):
        tags = [ROW_TAGS.get(it.status, "")]
        if it.is_sidecar:
            tags.append("sidecar")
        return tags

    def _refresh_rows(self):
        src_root, out_root = self.plan_opts.source, self._out_root()
        for iid, it in self.row_of.items():
            self.tree.item(iid, values=self._values(it, src_root, out_root), tags=self._tags(it))
        self._summary()

    def _summary(self):
        main = [it for it in self.items if not it.is_sidecar]
        go = [it for it in self.items if it.effective_enabled]
        review = sum(1 for it in main if it.effective_enabled and it.status == REVIEW)
        counts = {s: sum(1 for it in main if it.status == s)
                  for s in (CONFLICT, INCOMPLETE, SKIPPED, UNCHANGED)}
        parts = [f"{len(go)} files will be renamed"]
        if review:
            parts.append(f"{review} worth checking")
        parts += [f"{n} {s.lower()}" for s, n in counts.items() if n]
        self.v_status.set("  ·  ".join(parts))
        self.b_apply.configure(state="normal" if go else "disabled")

    # ============================================================== editing
    def _on_click(self, e):
        if self.tree.identify_region(e.x, e.y) != "cell":
            return
        if self.tree.identify_column(e.x) == "#1":
            iid = self.tree.identify_row(e.y)
            if iid:
                self._toggle(self.row_of[iid])
                self._refresh_rows()
                return "break"

    def _toggle(self, it: PlanItem, value: Optional[bool] = None):
        if it.is_sidecar:
            it = it.parent
        if not it or not it.dst or it.status in (DONE, UNCHANGED):
            return
        it.enabled = (not it.enabled) if value is None else value

    def _toggle_selected(self):
        for iid in self.tree.selection():
            self._toggle(self.row_of[iid])
        self._refresh_rows()

    def _set_selected(self, value: bool):
        for iid in self.tree.selection():
            self._toggle(self.row_of[iid], value)
        self._refresh_rows()

    def _set_all(self, value: bool):
        for it in self.items:
            if not it.is_sidecar and it.status in (OK, REVIEW):
                it.enabled = value
        self._refresh_rows()

    def _on_right(self, e):
        iid = self.tree.identify_row(e.y)
        if iid:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self.menu.tk_popup(e.x_root, e.y_root)

    def _on_double(self, e):
        if self.tree.identify_column(e.x) == "#1":
            return "break"
        iid = self.tree.identify_row(e.y)
        if iid:
            self.tree.selection_set(iid)
            self._edit_selected()

    def _edit_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        it = self.row_of[sel[0]]
        if it.is_sidecar or it.status in (DONE, SKIPPED):
            return
        root = self._out_root()
        if it.dst:
            try:
                current = str(it.dst.relative_to(root))
            except ValueError:
                current = str(it.dst)
        else:
            sub = self.plan_opts.tv_folder if it.kind == "episode" else self.plan_opts.movies_folder
            current = str(Path(sub if self.plan_opts.split_folders else "", it.src.name))
        new = simpledialog.askstring(
            APP_NAME, "New location (relative to the output folder).\n"
            "Use \\ between folders, e.g.  TV Shows\\Show (2020)\\Season 01\\Show (2020) S01E01.mkv",
            initialvalue=current, parent=self)
        if not new:
            return
        parts = [clean(p) for p in Path(new.strip().strip('"')).parts if clean(p)]
        if not parts:
            return
        if not Path(parts[-1]).suffix:
            parts[-1] += it.src.suffix
        it.dst = root.joinpath(*parts)
        it.status, it.enabled = REVIEW, True
        it.note = "edited by hand"
        # subtitles follow the new name
        for sc in self.items:
            if sc.is_sidecar and sc.parent is it:
                sc.dst = it.dst.with_name(it.dst.stem + sc.sidecar_suffix + sc.src.suffix.lower())
        self._refresh_rows()

    def _open_folder(self):
        sel = self.tree.selection()
        if not sel:
            return
        it = self.row_of[sel[0]]
        path = it.dst if it.status == DONE and it.dst else it.src
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
        except OSError:
            messagebox.showinfo(APP_NAME, str(path.parent))

    # ================================================================= apply
    def apply(self):
        go = [it for it in self.items if it.effective_enabled]
        if not go:
            return
        copy = self.v_copy.get() == "copy"
        verb = "copy" if copy else "move/rename"
        if not messagebox.askyesno(APP_NAME, f"Ready to {verb} {len(go)} files.\n\n"
                                   "You can undo this later with 'Undo a previous run'.\n\nGo ahead?"):
            return
        self._save_settings()
        opts = self.plan_opts
        remove_empty = self.v_remove_empty.get()
        self._run(lambda progress: apply_plan(self.items, source=opts.source, copy=copy,
                                              remove_empty=remove_empty, progress=progress,
                                              cancel=self.cancel), self._apply_done)

    def _apply_done(self, res):
        self._refresh_rows()
        msg = f"Done: {res.done} files."
        if res.removed_dirs:
            msg += f"\nRemoved {res.removed_dirs} empty folders."
        if res.failed:
            msg += f"\n\n{len(res.failed)} failed:\n" + "\n".join(
                f"  {p.name}: {e}" for p, e in res.failed[:15])
        msg += "\n\nIn Jellyfin, run 'Scan All Libraries' (or wait for its next scan) to pick up the changes."
        (messagebox.showwarning if res.failed else messagebox.showinfo)(APP_NAME, msg)
        self.v_status.set(msg.splitlines()[0] + " Press Scan again to see the current state.")
        self.b_apply.configure(state="disabled")

    # ================================================================== undo
    def undo_dialog(self):
        logs = list_undo_logs()
        if not logs:
            messagebox.showinfo(APP_NAME, "There is nothing to undo yet.")
            return
        win = tk.Toplevel(self)
        win.title("Undo a previous run")
        win.geometry("760x320")
        win.transient(self)
        ttk.Label(win, text="Pick a run to put back the way it was (newest first):",
                  padding=8).pack(anchor="w")
        lb = tk.Listbox(win, height=10)
        lb.pack(fill="both", expand=True, padx=8)
        for p in logs:
            lb.insert("end", describe_log(p))
        lb.selection_set(0)

        def go():
            sel = lb.curselection()
            if not sel:
                return
            log = logs[sel[0]]
            if not messagebox.askyesno(APP_NAME, "Move those files back to their original names "
                                       "and folders?", parent=win):
                return
            win.destroy()
            self._run(lambda progress: undo(log, progress), self._undo_done)

        b = ttk.Frame(win, padding=8)
        b.pack(fill="x")
        ttk.Button(b, text="Undo selected run", command=go).pack(side="right")
        ttk.Button(b, text="Close", command=win.destroy).pack(side="right", padx=6)

    def _undo_done(self, res):
        msg = f"Restored {res.done} files."
        if res.failed:
            msg += f"\n\n{len(res.failed)} could not be restored:\n" + "\n".join(
                f"  {p.name}: {e}" for p, e in res.failed[:15])
        (messagebox.showwarning if res.failed else messagebox.showinfo)(APP_NAME, msg)
        self.items = []
        self._fill()
        self.v_status.set(msg.splitlines()[0])

    def _on_close(self):
        self.cancel.set()
        self._save_settings()
        self.destroy()


def main(start_folder: Optional[str] = None):
    if sys.platform == "win32":
        try:  # crisp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    try:
        app = App()
    except tk.TclError as e:
        sys.exit(f"Could not open a window ({e}).\n"
                 "On a server without a desktop, use:  JellyfinRenamer --cli <folder>")
    if start_folder:
        app.v_source.set(os.path.normpath(start_folder))
    app.mainloop()
