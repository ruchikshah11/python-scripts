"""SYNOPSIS: Desktop Git repository management dashboard.
DESCRIPTION: Tkinter/ttk inventory with filters, status, history, reports and
             confirmed Git actions; Git commands run on a background thread.
EXAMPLE: python GitRepositoryManagerGUI.py --root "D:/Projects/Git"
NOTES: A graphical display and Tkinter are required.
"""
import queue
import threading
from pathlib import Path
from .core import GitError, redact
from .reports import write_report

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
except ImportError as exc:
    raise GitError("Tkinter is unavailable. Install Python with Tcl/Tk support.") from exc


class RepositoryApp:
    def __init__(self, window, manager, logger, root):
        self.window = window
        self.manager = manager
        self.logger = logger
        self.results = []
        self.visible = {}
        self._last_selection = None
        self.busy = False
        self.events = queue.Queue()
        self.root_var = tk.StringVar(value=str(root))
        self.depth_var = tk.StringVar(value="5")
        self.search_var = tk.StringVar()
        self.filter_var = tk.StringVar(value="All")
        self.footer_var = tk.StringVar(value="Choose a folder and select Scan.")
        self.summary_var = tk.StringVar(value="No inventory loaded")
        self.window.title("Git Repository Manager")
        self.window.geometry("1150x740")
        self.window.minsize(800, 580)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.report_callback_exception = self.callback_error
        self._build()
        self.window.after(100, self._poll)

    def _build(self):
        style = ttk.Style(self.window)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"))
        style.configure("Heading.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("Treeview", rowheight=27)
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        frame = ttk.Frame(self.window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Git Repository Manager", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Discover, inspect and manage local Git working trees").pack(anchor="w", pady=(2, 12))
        lookup = ttk.Frame(frame)
        lookup.pack(fill="x")
        ttk.Label(lookup, text="Workspace").pack(side="left", padx=(0, 6))
        self.root_entry = ttk.Entry(lookup, textvariable=self.root_var)
        self.root_entry.pack(side="left", fill="x", expand=True)
        self.browse_button = ttk.Button(lookup, text="Browse…", command=self.browse)
        self.browse_button.pack(side="left", padx=6)
        ttk.Label(lookup, text="Depth").pack(side="left", padx=(8, 4))
        self.depth_entry = ttk.Spinbox(lookup, from_=0, to=30, width=5, textvariable=self.depth_var)
        self.depth_entry.pack(side="left")
        self.scan_button = ttk.Button(lookup, text="Scan", style="Accent.TButton", command=self.scan)
        self.scan_button.pack(side="left", padx=(8, 0))
        ttk.Label(frame, textvariable=self.summary_var, style="Heading.TLabel").pack(anchor="w", pady=(15, 6))

        filters = ttk.Frame(frame)
        filters.pack(fill="x", pady=(0, 6))
        ttk.Label(filters, text="Search").pack(side="left", padx=(0, 5))
        self.search_entry = ttk.Entry(filters, textvariable=self.search_var, width=32)
        self.search_entry.pack(side="left")
        ttk.Label(filters, text="State").pack(side="left", padx=(14, 5))
        self.filter_box = ttk.Combobox(filters, textvariable=self.filter_var, state="readonly",
                                       values=("All", "Clean", "Dirty", "Conflict", "Error"), width=12)
        self.filter_box.pack(side="left")
        self.search_var.trace_add("write", lambda *_: self.render_rows())
        self.filter_var.trace_add("write", lambda *_: self.render_rows())
        self.export_button = ttk.Button(filters, text="Export inventory…", command=self.export)
        self.export_button.pack(side="right")

        pane = ttk.Panedwindow(frame, orient="vertical")
        pane.pack(fill="both", expand=True)
        table_frame = ttk.Frame(pane)
        detail_frame = ttk.Frame(pane, padding=(0, 8, 0, 0))
        pane.add(table_frame, weight=3)
        pane.add(detail_frame, weight=2)

        columns = ("name", "branch", "state", "ahead", "behind", "changes", "path")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        definitions = (("Repository", 165), ("Branch", 150), ("State", 90), ("Ahead", 65),
                       ("Behind", 65), ("Changes", 75), ("Path", 440))
        for col, (label, width) in zip(columns, definitions):
            self.table.heading(col, text=label, command=lambda c=col: self.sort(c))
            self.table.column(col, width=width, minwidth=50, stretch=col in ("name", "path"),
                              anchor="center" if col in ("ahead", "behind", "changes") else "w")
        self.table.grid(row=0, column=0, sticky="nsew")
        vbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        hbar = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        self.table.tag_configure("Clean", foreground="#166534")
        self.table.tag_configure("Dirty", foreground="#9a4c08")
        self.table.tag_configure("Conflict", foreground="#a61b1b")
        self.table.tag_configure("Error", foreground="#a61b1b")
        self.table.bind("<<TreeviewSelect>>", self.on_select)
        self.table.bind("<Double-1>", lambda _event: self.inspect())

        actions = ttk.Frame(detail_frame)
        actions.pack(fill="x", pady=(0, 8))
        self.action_buttons = []
        for label, fn in (
            ("Inspect / refresh", self.inspect),
            ("Fetch", lambda: self.action("fetch")),
            ("Pull", lambda: self.action("pull")),
            ("Push", lambda: self.action("push")),
            ("Switch branch…", lambda: self.branch_dialog(False)),
            ("New branch…", lambda: self.branch_dialog(True)),
        ):
            btn = ttk.Button(actions, text=label, command=fn)
            btn.pack(side="left", padx=(0, 6))
            self.action_buttons.append(btn)
        detail_wrap = ttk.Frame(detail_frame)
        detail_wrap.pack(fill="both", expand=True)
        self.detail = tk.Text(detail_wrap, wrap="none", height=9, font=("Consolas", 10),
                              padx=10, pady=8, state="disabled", relief="solid", borderwidth=1,
                              bg="#f7f8fa", fg="#172033")
        dv = ttk.Scrollbar(detail_wrap, orient="vertical", command=self.detail.yview)
        dh = ttk.Scrollbar(detail_wrap, orient="horizontal", command=self.detail.xview)
        self.detail.configure(yscrollcommand=dv.set, xscrollcommand=dh.set)
        dv.pack(side="right", fill="y")
        dh.pack(side="bottom", fill="x")
        self.detail.pack(side="left", fill="both", expand=True)
        statusbar = ttk.Frame(frame)
        statusbar.pack(fill="x", pady=(10, 0))
        ttk.Label(statusbar, textvariable=self.footer_var).pack(side="left", fill="x", expand=True)
        self.progress = ttk.Progressbar(statusbar, mode="indeterminate", length=120)
        self.progress.pack(side="right")
        self._sort_col = "name"
        self._sort_reverse = False
        self.set_detail("Select a repository to see its working-tree status.")
        self._sync_controls()

    def browse(self):
        path = filedialog.askdirectory(parent=self.window, initialdir=self.root_var.get() or str(Path.home()))
        if path:
            self.root_var.set(path)

    def _selected(self):
        choices = self.table.selection()
        return self.visible.get(choices[0]) if choices else None

    def _sync_controls(self):
        enabled = not self.busy
        for control in (self.root_entry, self.depth_entry, self.browse_button, self.scan_button,
                        self.search_entry):
            control.configure(state="normal" if enabled else "disabled")
        self.filter_box.configure(state="readonly" if enabled else "disabled")
        self.export_button.configure(state="normal" if enabled and self.results else "disabled")
        for control in self.action_buttons:
            control.configure(state="normal" if enabled and self._selected() is not None else "disabled")

    def set_detail(self, text):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def render_rows(self, preferred=None):
        current = self._selected()
        selected_path = preferred or (current.path if current else None)
        query = self.search_var.get().casefold().strip()
        state_filter = self.filter_var.get()
        repos = [r for r in self.results if (state_filter == "All" or r.state == state_filter)
                 and query in (" ".join((r.name, r.path, r.branch, r.state))).casefold()]
        def key(repo):
            value = len(repo.changes) if self._sort_col == "changes" else getattr(repo, self._sort_col)
            if self._sort_col in ("ahead", "behind", "changes"):
                return -1 if value is None else value
            return str(value).casefold()
        repos.sort(key=key, reverse=self._sort_reverse)
        self.table.delete(*self.table.get_children())
        self.visible = {}
        for repo in repos:
            iid = self.table.insert("", "end", values=(repo.name, repo.branch or "—", repo.state,
                     "—" if repo.ahead is None else repo.ahead, "—" if repo.behind is None else repo.behind,
                     len(repo.changes), repo.path), tags=(repo.state,))
            self.visible[iid] = repo
            if repo.path == selected_path:
                self.table.selection_set(iid)
                self.table.focus(iid)
                self.table.see(iid)
        counts = {state: sum(r.state == state for r in self.results) for state in ("Clean", "Dirty", "Conflict", "Error")}
        self.summary_var.set("{} repositories  |  {} clean  |  {} dirty  |  {} conflicts  |  {} errors  |  Showing {}".format(
            len(self.results), counts["Clean"], counts["Dirty"], counts["Conflict"], counts["Error"], len(repos)))
        self.on_select(force=True)

    def sort(self, col):
        if self.busy:
            return
        self._sort_reverse = not self._sort_reverse if self._sort_col == col else False
        self._sort_col = col
        self.render_rows()

    def on_select(self, _event=None, force=False):
        if self.busy:
            return
        repo = self._selected()
        self._sync_controls()
        path = repo.path if repo else None
        if not force and path == self._last_selection:
            return
        self._last_selection = path
        self.set_detail(self.status_text(repo) if repo else "Select a repository to see its working-tree status.")

    @staticmethod
    def status_text(repo):
        if repo.error:
            return "{}\n\nERROR: {}".format(repo.path, repo.error)
        lines = [repo.path, "Branch: {}   |   Upstream: {}   |   Commit: {}".format(
            repo.branch, repo.upstream or "None", repo.commit),
            "State: {}   |   Staged: {}   Unstaged: {}   Untracked: {}   Conflicts: {}".format(
                repo.state, repo.staged, repo.unstaged, repo.untracked, repo.conflicts), ""]
        for ch in repo.changes:
            lines.append("{}{}  {}{}".format(ch.index, ch.worktree,
                          repr(ch.original_path) + " -> " if ch.original_path else "", repr(ch.path)))
        if not repo.changes:
            lines.append("No pending file changes.")
        return "\n".join(lines)

    def _start(self, caption, work, success):
        if self.busy:
            return
        self.busy = True
        self.footer_var.set(caption)
        self._sync_controls()
        self.progress.start(12)
        self.logger.info("GUI background operation started")
        def worker():
            try:
                self.events.put((True, success, work()))
            except Exception as exc:
                self.logger.error("GUI operation failed (%s)", type(exc).__name__)
                self.events.put((False, success, redact(str(exc))))
        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            ok, success, result = self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.progress.stop()
            self._sync_controls()
            if ok:
                try:
                    success(result)
                    self.logger.info("GUI background operation completed")
                except Exception as exc:
                    self.logger.error("GUI display update failed (%s)", type(exc).__name__)
                    self.footer_var.set("Could not display result.")
                    messagebox.showerror("Error", redact(str(exc)), parent=self.window)
            else:
                self.footer_var.set("Operation failed. Inspect status before retrying.")
                messagebox.showerror("Git Repository Manager",
                                     result + "\n\nCorrelationID: " + self.logger.extra["correlation_id"],
                                     parent=self.window)
        self.window.after(100, self._poll)

    def scan(self):
        try:
            root = Path(self.root_var.get()).expanduser()
            depth = int(self.depth_var.get())
            if not 0 <= depth <= 30:
                raise ValueError("Depth must be between 0 and 30.")
        except ValueError as exc:
            messagebox.showerror("Invalid scan options", str(exc), parent=self.window)
            return
        def done(repos):
            self.results = repos
            self.render_rows()
            self.footer_var.set("Scan complete. Ahead/behind uses locally known upstream refs.")
        self._start("Scanning working trees…", lambda: self.manager.inventory(root, depth), done)

    def _fresh_details(self, path):
        status = self.manager.status(path)
        branches = self.manager.branches(path)
        history = self.manager.history(path, 15)
        remotes = self.manager.remotes(path)
        detail = self.status_text(status)
        detail += "\n\nLOCAL BRANCHES\n" + ("\n".join(
            ("* " if b.current else "  ") + b.name + (" -> " + b.upstream if b.upstream else "")
            for b in branches) or "(none)")
        detail += "\n\nREMOTES\n" + (", ".join(remotes) or "(none)")
        detail += "\n\nRECENT COMMITS\n" + ("\n".join(
            "{}  {}  {}  {}".format(c.short_hash, c.date[:10], c.author, c.subject)
            for c in history) or "(no commits)")
        return status, detail

    def _replace(self, status):
        self.results = [status if r.path == status.path else r for r in self.results]
        self.render_rows(status.path)

    def inspect(self):
        repo = self._selected()
        if not repo:
            return
        def done(value):
            status, detail = value
            self._replace(status)
            self.set_detail(detail)
            self.footer_var.set("Repository details refreshed.")
        self._start("Inspecting repository…", lambda: self._fresh_details(repo.path), done)

    def action(self, action, name=None, create=False):
        repo = self._selected()
        if not repo or self.busy:
            return
        description = ("create branch " + name if create else "switch to " + name) if name else action
        if action != "fetch" and not messagebox.askyesno(
                "Confirm " + description, "Run {} on:\n{}\n\nCurrent recorded branch: {}\n"
                "For pull, push and switch, pending changes must be committed or stashed first.".format(
                    description, repo.path, repo.branch), parent=self.window):
            return
        def work():
            output = self.manager.switch(repo.path, name, create=create) if name else getattr(self.manager, action)(repo.path)
            try:
                status = self.manager.status(repo.path)
                return output, status, None
            except Exception as exc:
                return output, None, redact(str(exc))
        def done(value):
            output, status, warning = value
            if status:
                self._replace(status)
                self.set_detail(output + "\n\n" + self.status_text(status))
            else:
                self.set_detail(output + "\n\nRefresh failed: " + warning)
            self.footer_var.set(output + (" Status refresh failed." if warning else ""))
        self._start("Running {}…".format(description), work, done)

    def branch_dialog(self, create):
        if not self._selected():
            return
        name = simpledialog.askstring("New branch" if create else "Switch branch",
                                      "Enter the local branch name:", parent=self.window)
        if name:
            self.action("switch", name=name, create=create)

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.window, title="Export entire inventory",
                                          defaultextension=".csv",
                                          filetypes=[("CSV report", "*.csv"), ("JSON report", "*.json")])
        if not path:
            return
        # Same no-overwrite behavior as CLI, even if native dialog offers replacement.
        snapshot = list(self.results)
        self._start("Exporting report…", lambda: write_report(snapshot, path, Path(path).suffix.lower()[1:]),
                    lambda saved: self.footer_var.set("Exported to " + str(saved)))

    def callback_error(self, exc_type, exc, _trace):
        self.logger.error("GUI callback failed (%s)", exc_type.__name__)
        messagebox.showerror("Application error", redact(str(exc)) + "\n\nCorrelationID: " +
                             self.logger.extra["correlation_id"], parent=self.window)

    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress", "Wait for the current operation to finish.", parent=self.window)
            return
        self.window.destroy()


def launch(manager, logger, root):
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        raise GitError("Could not open Tkinter. A graphical desktop session is required.") from exc
    RepositoryApp(window, manager, logger, root)
    window.mainloop()
