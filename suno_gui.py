#!/usr/bin/env python3
"""Simple window: paste a public Suno playlist/song link, pick a folder, download MP3s."""
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

import suno_dl


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Suno Downloader")
        self.geometry("680x460")
        self.minsize(520, 360)
        self.q = queue.Queue()
        self.busy = False

        pad = {"padx": 10, "pady": 4}
        tk.Label(self, text="Ссылка на плейлист или трек Suno:").pack(anchor="w", **pad)
        self.url = tk.Entry(self)
        self.url.pack(fill="x", **pad)
        self.url.bind("<Return>", lambda e: self.start())
        self._add_paste_menu(self.url)

        tk.Label(self, text="Папка для сохранения:").pack(anchor="w", **pad)
        row = tk.Frame(self)
        row.pack(fill="x", **pad)
        default_dir = os.path.join(os.path.expanduser("~"), "Music", "Suno")
        self.folder = tk.StringVar(value=default_dir)
        tk.Entry(row, textvariable=self.folder).pack(side="left", fill="x", expand=True)
        tk.Button(row, text="Выбрать…", command=self.pick).pack(side="left", padx=(6, 0))

        row2 = tk.Frame(self)
        row2.pack(fill="x", **pad)
        self.btn = tk.Button(row2, text="Скачать", width=14, command=self.start)
        self.btn.pack(side="left")
        tk.Button(row2, text="Открыть папку", command=self.open_folder).pack(side="left", padx=6)
        self.status = tk.Label(row2, text="")
        self.status.pack(side="left", padx=6)

        self.bar = ttk.Progressbar(self, mode="determinate")
        self.bar.pack(fill="x", **pad)
        self.total_bar = ttk.Progressbar(self, mode="determinate")
        self.total_bar.pack(fill="x", **pad)

        self.log = tk.Text(self, height=12, state="disabled")
        self.log.pack(fill="both", expand=True, **pad)
        self.after(100, self.poll)

    def _add_paste_menu(self, entry):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Вставить", command=lambda: entry.event_generate("<<Paste>>"))
        entry.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

    def pick(self):
        d = filedialog.askdirectory(initialdir=self.folder.get() or os.path.expanduser("~"))
        if d:
            self.folder.set(d)

    def open_folder(self):
        d = self.folder.get()
        os.makedirs(d, exist_ok=True)
        if os.name == "nt":
            os.startfile(d)
        elif os.uname().sysname == "Darwin":
            os.system(f'open "{d}"')
        else:
            os.system(f'xdg-open "{d}"')

    def write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def poll(self):
        try:
            while True:
                kind, *args = self.q.get_nowait()
                if kind == "log":
                    self.write(args[0])
                elif kind == "track":
                    done, total = args
                    self.bar["value"] = 100 * done / total if total else 0
                elif kind == "overall":
                    i, n = args
                    self.total_bar["maximum"] = max(n, 1)
                    self.total_bar["value"] = i
                    self.status.config(text=f"{i} / {n}")
                elif kind == "done":
                    self.busy = False
                    self.btn.config(state="normal")
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def start(self):
        if self.busy:
            return
        url = self.url.get().strip()
        if not url:
            self.write("Вставьте ссылку.")
            return
        self.busy = True
        self.btn.config(state="disabled")
        self.bar["value"] = 0
        self.total_bar["value"] = 0
        threading.Thread(target=self.worker, args=(url, self.folder.get()), daemon=True).start()

    def worker(self, url, out_root):
        log = lambda m: self.q.put(("log", m))
        prog = lambda d, t: self.q.put(("track", d, t))
        try:
            kind, item_id = suno_dl.parse_link(url)
            if kind == "song":
                clip = suno_dl.http_get(f"{suno_dl.API}/clip/{item_id}")
                os.makedirs(out_root, exist_ok=True)
                self.q.put(("overall", 0, 1))
                suno_dl.download(clip, out_root, log=log, progress=prog)
                self.q.put(("overall", 1, 1))
            else:
                log("Получаю список треков…")
                name, clips = suno_dl.playlist_clips(item_id)
                out_dir = os.path.join(out_root, suno_dl.safe_name(name))
                os.makedirs(out_dir, exist_ok=True)
                log(f"Плейлист «{name}»: {len(clips)} треков → {out_dir}")
                for i, clip in enumerate(clips, 1):
                    self.q.put(("overall", i - 1, len(clips)))
                    suno_dl.download(clip, out_dir, i, log=log, progress=prog)
                self.q.put(("overall", len(clips), len(clips)))
            log("Готово.")
        except SystemExit as e:
            log(str(e))
        except Exception as e:
            log(f"Ошибка: {e}")
        finally:
            self.q.put(("done",))


if __name__ == "__main__":
    App().mainloop()
