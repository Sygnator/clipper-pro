#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Prosty okienkowy program do przycinania filmów przez ffmpeg.

Wymagania:
1. Python 3.9+
2. ffmpeg i ffprobe dostępne w PATH
3. Opcjonalnie przeciąganie plików:
   pip install tkinterdnd2

Uruchomienie:
python video_cutter_gui.py
"""

import os
import re
import sys
import shlex
import shutil
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False

def resource_path(name):
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, name)
    return name

def seconds_to_time(value: float) -> str:
    value = max(0, float(value))
    hours = int(value // 3600)
    minutes = int((value % 3600) // 60)
    seconds = value % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:06.3f}"


def time_to_seconds(text: str) -> float:
    text = text.strip().replace(",", ".")
    if not text:
        return 0.0

    parts = text.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        pass

    raise ValueError("Nieprawidłowy format czasu. Użyj np. 12.5 albo 00:01:12.500")


class VideoCutterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Przycinanie filmów - ffmpeg")
        self.root.geometry("760x430")
        self.root.minsize(700, 390)

        self.video_path = None
        self.duration = 0.0
        self.process = None

        self.file_var = tk.StringVar()
        self.start_var = tk.StringVar(value="00:00:00.000")
        self.end_var = tk.StringVar(value="00:00:00.000")
        self.output_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Wybierz albo przeciągnij plik wideo.")
        self.progress_var = tk.DoubleVar(value=0)

        self.start_slider_var = tk.DoubleVar(value=0)
        self.end_slider_var = tk.DoubleVar(value=0)

        self.build_ui()
        self.check_ffmpeg()

    def build_ui(self):
        padding = {"padx": 10, "pady": 6}

        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True, padx=12, pady=12)

        drop_label = ttk.Label(
            frame,
            text="Upuść plik wideo tutaj albo kliknij „Wybierz plik”",
            anchor="center",
            relief="ridge",
            padding=18
        )
        drop_label.pack(fill="x", pady=(0, 10))

        if DND_AVAILABLE:
            drop_label.drop_target_register(DND_FILES)
            drop_label.dnd_bind("<<Drop>>", self.on_drop)
        else:
            drop_label.configure(
                text="Kliknij „Wybierz plik”. Przeciąganie wymaga: pip install tkinterdnd2"
            )

        row_file = ttk.Frame(frame)
        row_file.pack(fill="x")

        ttk.Label(row_file, text="Plik:").pack(side="left")
        ttk.Entry(row_file, textvariable=self.file_var).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(row_file, text="Wybierz plik", command=self.choose_file).pack(side="left")

        sliders = ttk.LabelFrame(frame, text="Zakres przycięcia")
        sliders.pack(fill="x", pady=12)

        ttk.Label(sliders, text="Start").grid(row=0, column=0, sticky="w", **padding)
        self.start_slider = ttk.Scale(
            sliders,
            from_=0,
            to=0,
            variable=self.start_slider_var,
            command=self.on_start_slider
        )
        self.start_slider.grid(row=0, column=1, sticky="ew", **padding)
        ttk.Entry(sliders, textvariable=self.start_var, width=16).grid(row=0, column=2, **padding)
        ttk.Button(sliders, text="Ustaw", command=self.apply_start_entry).grid(row=0, column=3, **padding)

        ttk.Label(sliders, text="Koniec").grid(row=1, column=0, sticky="w", **padding)
        self.end_slider = ttk.Scale(
            sliders,
            from_=0,
            to=0,
            variable=self.end_slider_var,
            command=self.on_end_slider
        )
        self.end_slider.grid(row=1, column=1, sticky="ew", **padding)
        ttk.Entry(sliders, textvariable=self.end_var, width=16).grid(row=1, column=2, **padding)
        ttk.Button(sliders, text="Ustaw", command=self.apply_end_entry).grid(row=1, column=3, **padding)

        sliders.columnconfigure(1, weight=1)

        row_out = ttk.Frame(frame)
        row_out.pack(fill="x", pady=(0, 10))

        ttk.Label(row_out, text="Nazwa/pliki wyjściowy:").pack(side="left")
        ttk.Entry(row_out, textvariable=self.output_var).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(row_out, text="Zapisz jako", command=self.choose_output).pack(side="left")

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=8)

        self.cut_button = ttk.Button(buttons, text="Przytnij", command=self.start_cut)
        self.cut_button.pack(side="left")

        self.cancel_button = ttk.Button(buttons, text="Anuluj", command=self.cancel_cut, state="disabled")
        self.cancel_button.pack(side="left", padx=8)

        self.progress = ttk.Progressbar(
            frame,
            variable=self.progress_var,
            maximum=100,
            mode="determinate"
        )
        self.progress.pack(fill="x", pady=(12, 4))

        ttk.Label(frame, textvariable=self.status_var).pack(fill="x")

        hint = (
            "Format czasu: sekundy, np. 12.5 albo HH:MM:SS.mmm, np. 00:01:12.500. "
            "Domyślnie używane jest szybkie cięcie bez rekompresji: -c copy."
        )
        ttk.Label(frame, text=hint, wraplength=720).pack(fill="x", pady=(16, 0))

    def check_ffmpeg(self):
        if not shutil.which(resource_path("ffmpeg.exe")) or not shutil.which(resource_path("ffprobe.exe")):
            messagebox.showwarning(
                "Brak ffmpeg",
                "Nie znaleziono ffmpeg albo ffprobe w PATH.\n"
                "Zainstaluj ffmpeg i dodaj go do zmiennej PATH."
            )

    def on_drop(self, event):
        # tkinterdnd2 może zwrócić ścieżkę w klamrach, gdy zawiera spacje.
        files = self.root.tk.splitlist(event.data)
        if files:
            self.load_file(files[0])

    def choose_file(self):
        path = filedialog.askopenfilename(
            title="Wybierz plik wideo",
            filetypes=[
                ("Pliki wideo", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                ("Wszystkie pliki", "*.*"),
            ]
        )
        if path:
            self.load_file(path)

    def choose_output(self):
        if not self.video_path:
            messagebox.showinfo("Brak pliku", "Najpierw wybierz plik wideo.")
            return

        suggested = self.output_var.get() or self.default_output_path()
        path = filedialog.asksaveasfilename(
            title="Zapisz jako",
            initialfile=Path(suggested).name,
            initialdir=str(Path(suggested).parent),
            defaultextension=Path(suggested).suffix,
            filetypes=[
                ("MP4", "*.mp4"),
                ("MKV", "*.mkv"),
                ("MOV", "*.mov"),
                ("Wszystkie pliki", "*.*"),
            ]
        )
        if path:
            self.output_var.set(path)

    def load_file(self, path):
        path = Path(path).expanduser().resolve()

        if not path.exists():
            messagebox.showerror("Błąd", "Plik nie istnieje.")
            return

        self.video_path = path
        self.file_var.set(str(path))
        self.status_var.set("Odczytuję długość filmu...")

        try:
            self.duration = self.get_duration(path)
        except Exception as exc:
            messagebox.showerror("Błąd ffprobe", str(exc))
            self.status_var.set("Nie udało się odczytać długości filmu.")
            return

        self.start_slider.configure(to=self.duration)
        self.end_slider.configure(to=self.duration)

        self.start_slider_var.set(0)
        self.end_slider_var.set(self.duration)

        self.start_var.set(seconds_to_time(0))
        self.end_var.set(seconds_to_time(self.duration))
        self.output_var.set(self.default_output_path())

        self.progress_var.set(0)
        self.status_var.set(f"Załadowano film. Długość: {seconds_to_time(self.duration)}")

    def default_output_path(self):
        src = Path(self.video_path)
        return str(src.with_name(f"clip_{src.name}"))

    def get_duration(self, path: Path) -> float:
        cmd = [
            resource_path("ffprobe.exe"),
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nokey=1:noprint_wrappers=1",
            str(path)
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(result.stdout.strip())

    def on_start_slider(self, _=None):
        start = self.start_slider_var.get()
        end = self.end_slider_var.get()

        if start > end:
            start = end
            self.start_slider_var.set(start)

        self.start_var.set(seconds_to_time(start))

    def on_end_slider(self, _=None):
        start = self.start_slider_var.get()
        end = self.end_slider_var.get()

        if end < start:
            end = start
            self.end_slider_var.set(end)

        self.end_var.set(seconds_to_time(end))

    def apply_start_entry(self):
        try:
            value = min(max(time_to_seconds(self.start_var.get()), 0), self.duration)
        except ValueError as exc:
            messagebox.showerror("Błędny start", str(exc))
            return

        if value > self.end_slider_var.get():
            value = self.end_slider_var.get()

        self.start_slider_var.set(value)
        self.start_var.set(seconds_to_time(value))

    def apply_end_entry(self):
        try:
            value = min(max(time_to_seconds(self.end_var.get()), 0), self.duration)
        except ValueError as exc:
            messagebox.showerror("Błędny koniec", str(exc))
            return

        if value < self.start_slider_var.get():
            value = self.start_slider_var.get()

        self.end_slider_var.set(value)
        self.end_var.set(seconds_to_time(value))

    def start_cut(self):
        if not self.video_path:
            messagebox.showinfo("Brak pliku", "Najpierw wybierz plik wideo.")
            return

        self.apply_start_entry()
        self.apply_end_entry()

        start = self.start_slider_var.get()
        end = self.end_slider_var.get()
        output = self.output_var.get().strip()

        if not output:
            messagebox.showerror("Brak nazwy", "Podaj plik wyjściowy.")
            return

        if end <= start:
            messagebox.showerror("Błędny zakres", "Koniec musi być później niż start.")
            return

        output_path = Path(output).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_path.exists():
            if not messagebox.askyesno("Plik istnieje", "Plik wyjściowy już istnieje. Nadpisać?"):
                return

        duration = end - start

        cmd = [
            resource_path("ffmpeg.exe"),
            "-y",
            "-ss", seconds_to_time(start),
            "-i", str(self.video_path),
            "-t", seconds_to_time(duration),
            "-c", "copy",
            "-progress", "pipe:1",
            "-nostats",
            str(output_path)
        ]

        self.progress_var.set(0)
        self.status_var.set("Rozpoczynam przycinanie...")
        self.cut_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")

        thread = threading.Thread(
            target=self.run_ffmpeg,
            args=(cmd, duration, output_path),
            daemon=True
        )
        thread.start()

    def run_ffmpeg(self, cmd, clip_duration, output_path):
        try:
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                universal_newlines=True,
                bufsize=1
            )

            out_time_pattern = re.compile(r"out_time_ms=(\d+)")
            progress_pattern = re.compile(r"progress=(\w+)")

            stderr_lines = []

            def read_stderr():
                if self.process and self.process.stderr:
                    for line in self.process.stderr:
                        stderr_lines.append(line)

            threading.Thread(target=read_stderr, daemon=True).start()

            for line in self.process.stdout:
                line = line.strip()

                match = out_time_pattern.match(line)
                if match:
                    out_time_seconds = int(match.group(1)) / 1_000_000
                    percent = min(100, max(0, (out_time_seconds / clip_duration) * 100))
                    self.root.after(0, self.update_progress, percent)

                progress_match = progress_pattern.match(line)
                if progress_match and progress_match.group(1) == "end":
                    self.root.after(0, self.update_progress, 100)

            return_code = self.process.wait()

            if return_code == 0:
                self.root.after(0, self.finish_ok, output_path)
            else:
                error_text = "".join(stderr_lines[-20:]).strip()
                self.root.after(0, self.finish_error, error_text or "ffmpeg zakończył się błędem.")

        except Exception as exc:
            self.root.after(0, self.finish_error, str(exc))
        finally:
            self.process = None

    def update_progress(self, percent):
        self.progress_var.set(percent)
        self.status_var.set(f"Przycinanie: {percent:.1f}%")

    def finish_ok(self, output_path):
        self.progress_var.set(100)
        self.status_var.set(f"Gotowe: {output_path}")
        self.cut_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        messagebox.showinfo("Gotowe", f"Film zapisany:\n{output_path}")

    def finish_error(self, error_text):
        self.cut_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.status_var.set("Błąd przycinania.")
        messagebox.showerror("Błąd ffmpeg", error_text)

    def cancel_cut(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.status_var.set("Anulowano.")
            self.cut_button.configure(state="normal")
            self.cancel_button.configure(state="disabled")


def main():
    RootClass = TkinterDnD.Tk if DND_AVAILABLE else tk.Tk
    root = RootClass()
    app = VideoCutterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
