"""SYNOPSIS: Animate the real Royal Challengers Bengaluru logo.
DESCRIPTION: Reconstruct the official PNG artwork one band of pixels at a time.
             Replay, open a different PNG, and export the completed image.
EXAMPLE: python RCBLogoCreation.py
         python RCBLogoCreation.py --image rcb-logo.png --delay-ms 15
NOTES: Python 3.8+, Tkinter. Artwork belongs to its respective rights holders.
       Default reference: Royal Challengers Bengaluru's 20 March 2024 article.
       The animation preserves the source image; it is not a hand-drawn logo.
"""
import argparse
import base64
import math
import queue
import struct
import threading
import urllib.request
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

OFFICIAL_LOGO_URL = (
    "https://www.royalchallengers.com/PRRCB01/public/styles/"
    "817x545_landscape/public/2024-03/RCB%20LOGO%20IMAGE%20%281%29.png"
    "?itok=iRGrL3UL"
)
MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 16_000_000
BG = "#101014"
GOLD = "#e5bd67"
RED = "#b90c27"


def read_png(path=None):
    """Read a local PNG or obtain the published RCB reference over HTTPS."""
    if path:
        with Path(path).expanduser().open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    else:
        request = urllib.request.Request(
            OFFICIAL_LOGO_URL,
            headers={"User-Agent": "RCBLogoCreation/1.0", "Accept": "image/png"},
        )
        with urllib.request.urlopen(request, timeout=15) as stream:
            raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Image exceeds 15 MiB.")
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise ValueError("Please choose a valid PNG image.")
    width, height = struct.unpack(">II", raw[16:24])
    if not width or not height or width * height > MAX_PIXELS or max(width, height) > 4096:
        raise ValueError("PNG dimensions exceed the supported limit.")
    return raw


class LogoStudio:
    def __init__(self, root, path=None, delay_ms=16, instant=False):
        self.root = root
        self.delay = delay_ms
        self.instant = instant
        self.source = None
        self.output = None
        self.canvas_item = None
        self.timer = None
        self.generation = 0
        self.events = queue.Queue()
        self.row = 0
        self.root.title("RCB Logo Creation")
        self.root.configure(bg=BG)
        width = min(1000, max(550, root.winfo_screenwidth() - 80))
        height = min(770, max(440, root.winfo_screenheight() - 140))
        self.root.geometry("{}x{}".format(width, height))
        self.root.minsize(500, 400)
        self.make_ui()
        self.root.bind("<r>", lambda _: self.replay())
        self.root.bind("<Escape>", lambda _: self.root.destroy())
        self.root.after(100, self.poll)
        self.load(path)

    def make_ui(self):
        header = tk.Frame(self.root, bg=BG, padx=22, pady=12)
        header.pack(fill="x")
        tk.Label(header, text="RCB", bg=BG, fg=GOLD, font=("Arial", 27, "bold")).pack(side="left")
        tk.Label(header, text="ROYAL CHALLENGERS BENGALURU", bg=BG, fg="#eeeeee",
                 font=("Arial", 11, "bold")).pack(side="left", padx=14)
        toolbar = tk.Frame(self.root, bg=BG, padx=18)
        toolbar.pack(side="bottom", fill="x", pady=12)
        self.status = tk.StringVar(value="Loading artwork…")
        self.progress = tk.DoubleVar(value=0)
        self.replay_btn = tk.Button(toolbar, text="Replay", command=self.replay, bg=RED, fg="white",
                                    activebackground="#d11c39", activeforeground="white", relief="flat", padx=16, pady=7,
                                    state="disabled")
        self.replay_btn.pack(side="left", padx=(0, 7))
        tk.Button(toolbar, text="Open PNG", command=self.open_png, bg="#303038", fg="white",
                  activebackground="#484852", activeforeground="white", relief="flat", padx=13, pady=7).pack(side="left")
        self.export_btn = tk.Button(toolbar, text="Save PNG", command=self.export, bg="#303038", fg="white",
                                    activebackground="#484852", activeforeground="white", relief="flat", padx=13, pady=7,
                                    state="disabled")
        self.export_btn.pack(side="left", padx=7)
        ttk.Progressbar(toolbar, variable=self.progress, maximum=100, length=110).pack(side="right")
        tk.Label(toolbar, textvariable=self.status, bg=BG, fg="#d0c6ae",
                 font=("Arial", 10), anchor="w").pack(side="right", fill="x", expand=True, padx=10)
        self.canvas = tk.Canvas(self.root, bg="#08080b", bd=0, highlightthickness=1,
                                highlightbackground="#3d3021")
        self.canvas.pack(fill="both", expand=True, padx=20, pady=(0, 4))
        self.canvas.bind("<Configure>", self.center)

    def center(self, _event=None):
        if self.canvas_item is not None:
            self.canvas.coords(self.canvas_item, self.canvas.winfo_width() / 2,
                               self.canvas.winfo_height() / 2)

    def load(self, path=None):
        self.generation += 1
        generation = self.generation
        self.cancel_animation()
        self.source = self.output = None
        self.canvas.delete("all")
        self.canvas_item = None
        self.replay_btn.configure(state="disabled")
        self.export_btn.configure(state="disabled")
        self.progress.set(0)
        self.status.set("Loading PNG…")

        def worker():
            try:
                self.events.put((generation, read_png(path), None))
            except Exception as exc:
                self.events.put((generation, None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            while True:
                generation, raw, error = self.events.get_nowait()
                if generation != self.generation:
                    continue
                if error:
                    self.status.set("Open a local PNG to continue.")
                    messagebox.showwarning(
                        "Image unavailable",
                        "The image could not be loaded. Download the official logo manually "
                        "and select Open PNG.\n\n" + error,
                        parent=self.root,
                    )
                    continue
                try:
                    full = tk.PhotoImage(data=base64.b64encode(raw).decode("ascii"))
                    self.root.update_idletasks()
                    # Preserve aspect ratio & original pixels where they fit. Very large images
                    # are subsampled, never stretched, for the on-screen reconstruction.
                    max_w = max(1, self.canvas.winfo_width() - 20)
                    max_h = max(1, self.canvas.winfo_height() - 20)
                    factor = max(1, math.ceil(max(full.width() / max_w, full.height() / max_h)))
                    self.source = full if factor == 1 else full.subsample(factor, factor)
                    self.replay_btn.configure(state="normal")
                    self.replay()
                except (tk.TclError, ValueError) as exc:
                    self.status.set("Unable to decode PNG.")
                    messagebox.showerror("Image error", str(exc), parent=self.root)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def cancel_animation(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def replay(self):
        if self.source is None:
            return
        self.cancel_animation()
        self.canvas.delete("all")
        self.output = tk.PhotoImage(width=self.source.width(), height=self.source.height())
        self.canvas_item = self.canvas.create_image(0, 0, image=self.output)
        self.center()
        self.row = 0
        self.progress.set(0)
        self.export_btn.configure(state="disabled")
        self.status.set("Creating logo…")
        self.draw_next_band()

    def draw_next_band(self):
        self.timer = None
        if self.source is None or self.output is None:
            return
        width, height = self.source.width(), self.source.height()
        rows_per_frame = height if self.instant else max(1, math.ceil(height / 160))
        end = min(height, self.row + rows_per_frame)
        # Native pixel copy preserves exact colour, typography, transparency and proportions.
        self.output.tk.call(str(self.output), "copy", str(self.source),
                            "-from", 0, self.row, width, end,
                            "-to", 0, self.row, "-compositingrule", "set")
        self.row = end
        self.progress.set(100 * end / height)
        if end < height:
            self.status.set("CREATING  {:3.0f}%".format(100 * end / height))
            self.timer = self.root.after(self.delay, self.draw_next_band)
        else:
            self.status.set("Completed  •  {} × {}".format(width, height))
            self.export_btn.configure(state="normal")

    def open_png(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("PNG images", "*.png")])
        if path:
            self.load(path)

    def export(self):
        if self.output is None or self.row != self.output.height():
            return
        path = filedialog.asksaveasfilename(parent=self.root, initialfile="RCB-Logo.png",
                                           defaultextension=".png", filetypes=[("PNG images", "*.png")])
        if path:
            try:
                self.output.write(path, format="png")
                self.status.set("PNG saved.")
            except (OSError, tk.TclError) as exc:
                messagebox.showerror("Save failed", str(exc), parent=self.root)


def main():
    parser = argparse.ArgumentParser(description="Animate the published RCB logo from PNG pixels.")
    parser.add_argument("--image", type=Path, help="Use a local PNG instead of the official website.")
    parser.add_argument("--delay-ms", type=int, default=16, help="Delay between pixel bands (1–200 ms).")
    parser.add_argument("--instant", action="store_true", help="Show the logo without the animation.")
    args = parser.parse_args()
    if not 1 <= args.delay_ms <= 200:
        parser.error("--delay-ms must be between 1 and 200.")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        parser.exit(1, "A graphical desktop with Tkinter is required: " + str(exc) + "\n")
    LogoStudio(root, args.image, args.delay_ms, args.instant)
    root.mainloop()


if __name__ == "__main__":
    main()
