"""Tkinter desktop interface. File operations run in a worker thread."""
from __future__ import annotations
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from organizer import organize_directory
from file_scanner import scan_directory, find_duplicates
from report_generator import write_reports

class OrganizerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Smart File Organizer")
        root.geometry("820x560")
        root.minsize(680, 460)
        self.directory = tk.StringVar()
        self.status = tk.StringVar(value="Choose a folder to get started.")
        self._build()

    def _build(self):
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Smart File Organizer", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Organize files, find duplicates, and export inventory reports.").pack(anchor="w", pady=(2, 14))
        row = ttk.Frame(outer)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.directory).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self.browse).pack(side="left", padx=(8, 0))
        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=12)
        ttk.Button(actions, text="Preview organization", command=lambda: self.run_task(self.organize, False)).pack(side="left")
        ttk.Button(actions, text="Organize files", command=self.confirm_organize).pack(side="left", padx=8)
        ttk.Button(actions, text="Scan & export reports", command=lambda: self.run_task(self.scan)).pack(side="left")
        ttk.Button(actions, text="Find duplicates", command=lambda: self.run_task(self.duplicates)).pack(side="left", padx=8)
        self.output = tk.Text(outer, height=18, wrap="word", state="disabled", font=("Consolas", 9))
        self.output.pack(fill="both", expand=True)
        ttk.Label(outer, textvariable=self.status).pack(anchor="w", pady=(8, 0))

    def browse(self):
        chosen = filedialog.askdirectory()
        if chosen:
            self.directory.set(chosen)

    def selected_dir(self):
        path = Path(self.directory.get()).expanduser()
        if not path.is_dir():
            raise ValueError("Please choose a valid folder.")
        return path

    def show(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")

    def run_task(self, function, *args):
        try:
            path = self.selected_dir()
        except ValueError as exc:
            messagebox.showwarning("Folder required", str(exc))
            return
        self.status.set("Working…")
        def worker():
            try:
                result = function(path, *args)
                rendered = result if isinstance(result, str) else str(result)
                self.root.after(0, lambda: self.show(rendered))
                self.root.after(0, lambda: self.status.set("Completed."))
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror("Operation failed", str(exc)))
                self.root.after(0, lambda: self.status.set("Operation failed."))
        threading.Thread(target=worker, daemon=True).start()

    def organize(self, path, apply=False):
        results = organize_directory(path, apply=apply)
        lines = [f'{"MOVED" if r["moved"] else "PREVIEW"} | {r["source"]} -> {r["destination"]}' for r in results]
        return "\n".join(lines) or "No files found."

    def confirm_organize(self):
        if messagebox.askyesno("Confirm file move", "Move files into category folders? This changes their locations."):
            self.run_task(self.organize, True)

    def scan(self, path):
        records = scan_directory(path)
        reports = write_reports(records, path / "reports")
        large = [r for r in records if r["is_large"]]
        return f"Files scanned: {len(records)}\nLarge files (100 MB+): {len(large)}\n\nReports:\n" + "\n".join(map(str, reports))

    def duplicates(self, path):
        groups = find_duplicates(path)
        if not groups:
            return "No duplicate files found."
        lines = [f"Duplicate groups: {len(groups)}"]
        for i, group in enumerate(groups, 1):
            lines.append(f"\nGroup {i}:")
            lines.extend(f"  {p}" for p in group)
        return "\n".join(lines)

def launch_gui():
    root = tk.Tk()
    OrganizerApp(root)
    root.mainloop()
