# Changelog

## [Unreleased] - çok platformlu sürüm
### Eklendi (Windows)
- Arayüz (`bypass-gui.bat`, `gui.py`, `engine.py`): pencere kapatılınca sistem tepsisinde çalışmaya devam eder.
- "Tüm siteler" seçeneği (`--all-sites`).
- `BypassDnsGuard` görevi: tam mod açıkken kapanma/elektrik kesintisi sonrası DNS geri alınır.

### Düzeltildi
- Linux: `resolvectl dns lo` loopback'te reddedildiği için resolved drop-in yöntemine geçildi; servis root ile çalışır (polkit kuralı kaldırıldı).
- Linux: nmcli çıktısı yerel dilde bozuluyordu (`LC_ALL=C`); IPv6 DNS atlatması; `sudo` ile PAC yanlış kullanıcıya yazılıyordu.
- Windows/macOS: 127.0.0.1'in "eski DNS" diye yedeklenmesi; atomik olmayan yedek; bozuk yedeğin sessizce silinmesi.
- Çekirdek: ikinci kopyanın çalışan kopyayı bozması; `--strategy off` tam modda yok sayılıyordu; hedef dışı/kendine döngü
  bağlantıları; bölünmüş ClientHello'da bayt kaybı; SNI sınır kontrolü; görev referansları; `--port` doğrulaması.
- Mobil: başarısız başlatma önbellekte kalıyordu; zaman aşımları; temiz kapanış.
- Android: ANR, VPN kurulamazsa çekirdeğin açık kalması, arayüz durumu.
- iOS: `findSNI` çökmesi, çok kayıtlı ClientHello, `CONNECT :` çökmesi, DoH yarışı ve özel IP filtresi, observer sızıntısı.
- macOS: daemon her açılışta kendiliğinden başlıyordu.
- CI: `.deb` sürümü `main` dalında derlemeyi kırıyordu; Python 3.8 matrisi; Android işi `HEV_REF` yoksa atlanır.

### Eklendi
- `platforms/` katmanı (Windows / Linux / macOS) ve `i18n.py` (TR/EN/RU/DE). Çekirdek `bypass.py` artık yalnızca `backend()` üzerinden
  DNS, sistem proxy, konsol kapanış olayları ve port tanısıyla konuşur.
- Linux: systemd-resolved alan bazlı DNS (`lo` üzerinde `~alan` yönlendirme), NetworkManager yedeği, GNOME/KDE PAC,
  `bypass restore`, systemd birimi (`ExecStopPost`), polkit kuralı, `.deb`, AppImage (zipapp) betikleri.
- macOS: `/etc/resolver` alan bazlı DNS (yedek: `networksetup`), PAC, LaunchDaemon, `bypass-ctl`, menü çubuğu iskeleti,
  imzalama/notarizasyon belgesi.
- Mobil çekirdek (`bypass_mobile.py`): sahte-IP havuzu, DNS yakalama, yerel SOCKS5 (TCP CONNECT + UDP ASSOCIATE).
- Android Gradle projesi (Kotlin + Chaquopy + hev-socks5-tunnel) ve iOS projesi (Swift, NEPacketTunnelProvider, XcodeGen).
- GitHub Actions: testler, Linux paketleri, macOS, Android (imzasız APK), iOS (imzasız xcodebuild).
- Testler: platform katmanı için sahte-komut testleri, çökme (SIGKILL) sonrası `--restore` testi, mobil çekirdek testleri.
### Değişti
- Windows'a özgü kod aynen `platforms/windows.py` içine taşındı (`BACKUP` yolu proje kökü olarak korundu).
- Varsayılan TTL artık soketin kendi değerinden okunur (okunamazsa eski 128/64 sabitleri).
- `--dns-mode` seçeneği (Linux/macOS).
- Test düzeni: `python -m unittest discover -s tests -t .`; Windows DNS testindeki 3 patch hedefi `platforms.windows`'a taşındı.
### Notlar
- Windows installer'ı (`installer.py`) `i18n.py` ve `platforms/` klasörünü de kurmalıdır.
- Doğrulanmayanlar için bkz. `docs/UNVERIFIED.md`.
