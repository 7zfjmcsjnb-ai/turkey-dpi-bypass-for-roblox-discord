"""Bypass masaüstü arayüzü. Pencere kapatılınca sistem tepsisinde çalışmayı sürdürür.

    python gui.py            arayüzü aç
    python gui.py --launch   tepsi paketlerini hazırla, arayüzü konsolsuz (pythonw) başlat
"""
import json
import os
import queue
import socket
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bypass                                          # noqa: E402
import engine as eng                                   # noqa: E402
from platforms.base import atomic_write_json           # noqa: E402

DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Bypass")
SETTINGS = os.path.join(DATA_DIR, "gui_settings.json")
LOGFILE = os.path.join(DATA_DIR, "bypass.log")
CONTROL_PORT = 47613
DEFAULTS = {"all_sites": False, "full": True, "profile": "vodafone"}

STATE_TEXT = {
    eng.STOPPED: ("● Kapalı", "#888888"),
    eng.STARTING: ("● Başlatılıyor…", "#c98a00"),
    eng.RUNNING: ("● Çalışıyor", "#1a8f3c"),
    eng.STOPPING: ("● Durduruluyor…", "#c98a00"),
}


def load_settings():
    values = dict(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            data = json.load(f)
        for key, default in DEFAULTS.items():
            if isinstance(data.get(key), type(default)):
                values[key] = data[key]
    except (OSError, ValueError, AttributeError):
        pass
    if values["profile"] not in bypass.PROFILES:
        values["profile"] = DEFAULTS["profile"]
    return values


def save_settings(values):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        atomic_write_json(SETTINGS, values)
    except OSError as e:
        print(f"[UYARI] Ayarlar kaydedilemedi: {e}")


class LogWriter:
    """print() çıktısını arayüz kuyruğuna ve günlük dosyasına yazar (pythonw'de konsol yoktur)."""

    def __init__(self, events, path):
        self.events = events
        self.lock = threading.Lock()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.file = open(path, "w", encoding="utf-8", errors="replace")
        except OSError:
            self.file = None

    def write(self, text):
        if not text:
            return 0
        self.events.put(("log", text))
        with self.lock:
            if self.file is not None:
                if self.file.tell() > 1_000_000:       # sınırsız büyümesin
                    self.file.seek(0)
                    self.file.truncate()
                self.file.write(text)
                self.file.flush()
        return len(text)

    def flush(self):
        pass


def claim_single_instance(on_show, port=CONTROL_PORT):
    """(devam_et, soket). Zaten açık bir arayüz varsa onu öne getirir ve (False, None) döner."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        server.bind(("127.0.0.1", port))
        server.listen(4)
    except OSError:
        server.close()
        try:
            with socket.create_connection(("127.0.0.1", port), 2) as c:
                c.settimeout(2)
                c.sendall(b"bypass-show")
                if c.recv(16) == b"bypass-ok":
                    return False, None
        except OSError:
            pass
        return True, None                              # port başka bir programda

    def serve():
        while True:
            try:
                c, _ = server.accept()
            except OSError:
                return
            with c:
                try:
                    c.settimeout(2)
                    if c.recv(32) == b"bypass-show":
                        on_show()
                        c.sendall(b"bypass-ok")
                except OSError:
                    pass

    threading.Thread(target=serve, name="bypass-control", daemon=True).start()
    return True, server


def _tray_image(color):
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 60, 60), fill=color)
    draw.ellipse((22, 22, 42, 42), fill="white")
    return image


class Tray:
    def __init__(self, events, is_on):
        import pystray
        menu = pystray.Menu(
            pystray.MenuItem("Pencereyi göster", lambda icon, item: events.put(("show", None)), default=True),
            pystray.MenuItem(lambda item: "Durdur" if is_on() else "Başlat",
                             lambda icon, item: events.put(("toggle", None))),
            pystray.MenuItem("Çıkış (ayarları geri al)", lambda icon, item: events.put(("quit", None))),
        )
        self.icon = pystray.Icon("bypass", _tray_image("#888888"), "Bypass", menu)
        self.icon.run_detached()

    def update(self, state):
        text, color = STATE_TEXT[state]
        self.icon.icon = _tray_image(color)
        self.icon.title = "Bypass " + text[2:]
        self.icon.update_menu()

    def notify(self, message):
        try:
            self.icon.notify(message, "Bypass")
        except Exception:
            pass

    def stop(self):
        self.icon.stop()


class App:
    def __init__(self, root, events, admin):
        import tkinter as tk
        from tkinter import scrolledtext, ttk

        self.root, self.events, self.admin = root, events, admin
        self.quitting = False
        self.hinted = False
        self.engine = eng.Engine(lambda state: events.put(("state", state)))
        saved = load_settings()

        root.title("Bypass")
        root.minsize(460, 420)
        frame = ttk.Frame(root, padding=14)
        frame.pack(fill="both", expand=True)

        self.status = ttk.Label(frame, font=("Segoe UI", 15, "bold"))
        self.status.pack(anchor="w")
        self.button = ttk.Button(frame, command=self.toggle)
        self.button.pack(fill="x", pady=(8, 10))

        self.all_sites = tk.BooleanVar(value=saved["all_sites"])
        self.full = tk.BooleanVar(value=saved["full"] and admin)
        self.profile = tk.StringVar(value=saved["profile"])

        c1 = ttk.Checkbutton(frame, text="Erişime engelli TÜM siteleri aç", variable=self.all_sites)
        c1.pack(anchor="w")
        ttk.Label(frame, text="    Tarayıcılar için. IP seviyesindeki engeller aşılamaz.",
                  foreground="#777777").pack(anchor="w")
        c2 = ttk.Checkbutton(frame, text="Tam mod (Discord uygulaması ve Roblox)", variable=self.full)
        c2.pack(anchor="w", pady=(6, 0))
        if not admin:
            ttk.Label(frame, text="    Yönetici gerekir: bypass-gui.bat ile aç.",
                      foreground="#777777").pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text="Profil:").pack(side="left")
        c3 = ttk.Combobox(row, textvariable=self.profile, values=sorted(bypass.PROFILES), width=12)
        c3.pack(side="left", padx=6)
        self.options = [(c1, "normal"), (c3, "readonly")] + ([(c2, "normal")] if admin else [])
        if not admin:
            c2.configure(state="disabled")

        ttk.Label(frame, text="Ayarları değiştirmek için önce durdurun. Pencereyi kapatınca program "
                              "arka planda çalışmaya devam eder.",
                  wraplength=420, foreground="#777777").pack(anchor="w", pady=(8, 4))
        self.log = scrolledtext.ScrolledText(frame, height=8, state="disabled", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)
        ttk.Button(frame, text="Tamamen kapat", command=self.quit).pack(anchor="e", pady=(8, 0))

        try:
            self.tray = Tray(events, lambda: self.engine.state != eng.STOPPED)
        except Exception as e:
            self.tray = None
            print(f"[BİLGİ] Sistem tepsisi simgesi yok ({type(e).__name__}); kapatınca görev çubuğuna küçülür.")

        root.protocol("WM_DELETE_WINDOW", self.hide)
        root.protocol("WM_SAVE_YOURSELF", self.on_shutdown)    # Windows oturumu kapanırken
        self.apply_state(eng.STOPPED)

    # -------------------------------------------------------------- eylemler
    def toggle(self):
        if self.quitting:
            return
        if self.engine.state == eng.STOPPED:
            self.start()
        else:
            self.engine.stop()

    def start(self):
        values = {"all_sites": bool(self.all_sites.get()), "profile": self.profile.get(),
                  "full": bool(self.full.get()) if self.admin else load_settings()["full"]}
        save_settings(values)
        self.engine.start(eng.make_args(full=values["full"] and self.admin,
                                        all_sites=values["all_sites"], profile=values["profile"]))

    def hide(self):
        if self.tray is None:
            self.root.iconify()
            return
        self.root.withdraw()
        if not self.hinted:
            self.hinted = True
            self.tray.notify("Arka planda çalışıyor. Simge saatin yanında (^ altında olabilir).")

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit(self):
        self.quitting = True
        if self.engine.state == eng.STOPPED:
            self.finish()
        else:
            self.engine.stop()

    def finish(self):
        if self.tray is not None:
            self.tray.stop()
        self.root.destroy()

    def on_shutdown(self):
        self.engine.stop()
        self.engine.join(10)

    # -------------------------------------------------------------- olaylar
    def apply_state(self, state):
        text, color = STATE_TEXT[state]
        if state == eng.STOPPED and self.engine.failed:
            text, color = "● Başlatılamadı (günlüğe bakın)", "#c0392b"
            self.show()
        self.status.configure(text=text, foreground=color)
        self.button.configure(text="Başlat" if state == eng.STOPPED else "Durdur",
                              state="disabled" if state == eng.STOPPING else "normal")
        for widget, enabled in self.options:
            widget.configure(state=enabled if state == eng.STOPPED else "disabled")
        if self.tray is not None:
            self.tray.update(state)

    def append_log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        extra = int(self.log.index("end-1c").split(".")[0]) - 500
        if extra > 0:
            self.log.delete("1.0", f"{extra + 1}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def poll(self):
        for _ in range(200):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.append_log(value)
            elif kind == "state":
                self.apply_state(value)
                if value == eng.STOPPED and self.quitting:
                    self.finish()
                    return
            elif kind == "show":
                self.show()
            elif kind == "toggle":
                self.toggle()
            elif kind == "quit":
                self.quit()
        self.root.after(100, self.poll)


def ensure_tray_packages():
    try:
        import PIL       # noqa: F401
        import pystray   # noqa: F401
        return True
    except ImportError:
        pass
    print("Sistem tepsisi paketleri kuruluyor (tek seferlik)...")
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                        "pystray==0.19.5", "pillow"], timeout=300, check=True)
        return True
    except Exception as e:
        print(f"Kurulamadı ({e}). Arayüz tepsi simgesi olmadan açılacak.")
        return False


def launch():
    """Konsol penceresinde hazırlık yapar, sonra arayüzü konsoldan bağımsız başlatır."""
    try:
        import tkinter   # noqa: F401
    except ImportError:
        print("tkinter yok. Python kurulumunda 'tcl/tk and IDLE' seçeneğini işaretleyin.")
        return 1
    ensure_tray_packages()
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if sys.platform != "win32" or not os.path.exists(pythonw):
        return run()
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([pythonw, os.path.abspath(__file__)], creationflags=flags, cwd=HERE, close_fds=True)
    return 0


def run():
    events = queue.Queue()
    proceed, control = claim_single_instance(lambda: events.put(("show", None)))
    if not proceed:
        return 0
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = LogWriter(events, LOGFILE)
    try:
        import tkinter as tk
        root = tk.Tk()
        app = App(root, events, bypass.backend().is_privileged())
        root.after(50, app.start)
        root.after(100, app.poll)
        try:
            root.mainloop()
        finally:
            app.engine.stop()
            app.engine.join(60)
    except Exception:
        import traceback
        traceback.print_exc()
        return 1
    finally:
        if control is not None:
            control.close()
        sys.stdout, sys.stderr = old_out, old_err
    return 0


if __name__ == "__main__":
    sys.exit(launch() if "--launch" in sys.argv[1:] else run())
