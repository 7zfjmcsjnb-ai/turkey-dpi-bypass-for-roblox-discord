"""İsteğe bağlı menü çubuğu uygulaması (rumps). Yönetici işlemleri `bypass-ctl` üzerinden osascript ile yapılır.

DOĞRULANMADI: macOS üzerinde çalıştırılmadı. rumps API'si için resmi dokümana bakın.
"""
import subprocess

import rumps

CTL = "/usr/local/bin/bypass-ctl"


def admin(cmd):
    script = f'do shell script "{cmd}" with administrator privileges'
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True)


class BypassApp(rumps.App):
    def __init__(self):
        super().__init__("Bypass", quit_button=None)
        self.menu = [rumps.MenuItem("Başlat / Start", callback=self.start),
                     rumps.MenuItem("Durdur / Stop", callback=self.stop),
                     rumps.MenuItem("Acil geri alma / Restore", callback=self.restore),
                     None,
                     rumps.MenuItem("Çıkış / Quit", callback=self.quit_app)]

    def start(self, _):
        r = admin(f"{CTL} start")
        rumps.notification("Bypass", "", "Başlatıldı" if r.returncode == 0 else (r.stderr or "hata")[:120])

    def stop(self, _):
        admin(f"{CTL} stop")
        rumps.notification("Bypass", "", "Durduruldu, DNS geri alındı")

    def restore(self, _):
        admin("/usr/local/bin/bypass restore")

    def quit_app(self, _):
        admin(f"{CTL} stop")      # çıkarken ayarları geri al
        rumps.quit_application()


if __name__ == "__main__":
    BypassApp().run()
