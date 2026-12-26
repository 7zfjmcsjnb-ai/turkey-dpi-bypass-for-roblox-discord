<div align="center">

# 🛡️ Bypass

**Discord, Roblox ve DPI ile engellenen diğer sitelere VPN olmadan eriş.**

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-Aray%C3%BCz%20%2B%20CMD-0078D6)
![Lisans](https://img.shields.io/badge/Lisans-MIT-green)
![Telemetri](https://img.shields.io/badge/Telemetri-yok-brightgreen)

🇹🇷 **Türkçe** · 🇬🇧 [English](README.md)

</div>

---

## ✨ Özellikler

| | |
|---|---|
| 🖥️ **Kolay arayüz** | Tek düğmeyle başlat ve durdur |
| 📌 **Tepside çalışır** | Pencereyi kapatmak programı durdurmaz |
| 🌍 **Tüm siteler modu** | İstersen bütün siteler Bypass üzerinden geçer |
| 🎮 **Tam mod** | Discord uygulaması ile Roblox sitesi/API'si için |
| 🧠 **Kendini ayarlar** | Yöntemleri dener, çalışanı hatırlar |
| 🔒 **Gizlilik** | Telemetri yok, yalnızca kendi bilgisayarını dinler |
| ♻️ **İz bırakmaz** | Çıkarken DNS ve proxy ayarlarını geri alır |

## 🚀 Hızlı başlangıç (Windows)

1. [Python 3.8+](https://www.python.org/downloads/) kur ve **Add python.exe to PATH** kutusunu işaretle.
2. **Code → Download ZIP** ile indir ve klasöre çıkar.
3. **`bypass-gui.bat`** dosyasını çalıştır, yönetici iznini onayla.
4. Discord'u tamamen kapat (tepsi simgesi → Quit) ve yeniden aç. 🎉

> [!TIP]
> Pencereyi kapattıktan sonra simge saatin yanındadır (`^` altında olabilir).
> Tamamen çıkmak için **Tamamen kapat** düğmesini veya tepsi menüsündeki **Çıkış**'ı kullan.

## ⚙️ Nasıl çalışır?

```mermaid
flowchart LR
    A[💻 Uygulaman] --> B[🛡️ Bypass]
    B -->|HTTPS üzerinden DNS| C[🔎 Gerçek IP adresi]
    B -->|Parçalanmış TLS ClientHello| D[🚧 DPI filtresi]
    D --> E[🌐 Site]
```

1. **DNS:** adresler şifreli DNS-over-HTTPS ile çözülür, zehirlenmiş yanıtlar atlanır.
2. **Parçalama:** ilk TLS paketi bölünür, filtre site adını tek seferde okuyamaz.
3. **Doğrudan bağlantı:** trafik doğrudan siteye gider, arada sunucu yoktur.

## 🎛️ Seçenekler

| Penceredeki seçenek | Ne yapar? |
|---|---|
| **Erişime engelli TÜM siteleri aç** | Tarayıcılar ve sistem proxy'sini kullanan uygulamalar için tüm siteler |
| **Tam mod** | Discord uygulaması ve Roblox için sistem DNS'ini değiştirir (yönetici gerekir) |
| **Profil** | Yöntemlerin deneme sırası (`auto` veya `vodafone`) |

## ⌨️ CMD modu (isteğe bağlı)

Konsol istersen `bypass-full.bat` çalıştır ya da doğrudan Python kullan:

```sh
python bypass.py                  # yerel proxy + sistem PAC
python bypass.py --full           # tam mod (yönetici/root)
python bypass.py --all-sites      # tüm siteler
python bypass.py --test           # hattında neyin çalıştığını bul
python bypass.py --restore        # ayarları geri al
```

<details>
<summary><b>Tüm parametreler</b></summary>

| Parametre | Anlamı |
|---|---|
| `--profile auto\|vodafone` | yöntem sırası |
| `--strategy AD` | tek yöntemi zorla; `off` parçalamayı kapatır |
| `--port N` | proxy portu (varsayılan 8080) |
| `--no-system` | sistem proxy'sine dokunma |
| `--no-mitm` | TLS 1.2 köprüsünü kapat |
| `--dns-mode` | Linux/macOS DNS yöntemi |
| `-v` | ayrıntılı çıktı |

Yöntemler: `tlsrec-tcp1`, `tcp1`, `tlsrec-mid-tcp2`, `multi`, `tcp-mid`, `disorder-tlsrec`, `disorder-tlsrec-mid`, `plain`.

</details>

## 🧩 Diğer platformlar

Ana platform Windows'tur. Diğerleri **deneyseldir**.

<details>
<summary><b>🐧 Linux</b></summary>

Tam mod için systemd-resolved veya NetworkManager gerekir.

```sh
sh packaging/linux/build-deb.sh 1.0.0 dist
sudo apt install ./dist/bypass_1.0.0_all.deb
sudo systemctl start bypass
sudo systemctl stop bypass      # DNS'i geri alır
```
</details>

<details>
<summary><b>🍎 macOS</b></summary>

```sh
sudo packaging/macos/install.sh
sudo bypass-ctl start
sudo bypass-ctl stop
```
İmzalama için [notlara](docs/macos-signing.md) bak.
</details>

<details>
<summary><b>🤖 Android</b></summary>

JDK 17, Android SDK, NDK 26.1.10909125, Gradle 8.7 ve Python 3.12 gerekir. APK'yı kurmadan önce imzala.

```sh
HEV_REF=<etiket veya commit> sh android/scripts/fetch-native.sh
gradle -p android assembleRelease
```
</details>

<details>
<summary><b>📱 iOS</b></summary>

Xcode, ücretli Apple Developer hesabı ve Network Extension izni gerekir.

```sh
brew install xcodegen
cd ios && xcodegen generate && open Bypass.xcodeproj
```
</details>

## ❓ Sık sorulan sorular

<details>
<summary><b>Bu bir VPN mi?</b></summary>
Hayır. IP adresin gizlenmez.
</details>

<details>
<summary><b>Bir site hâlâ açılmıyor.</b></summary>
IP adresinden engellenmiş olabilir. Bypass bunu aşamaz, VPN gerekir.
</details>

<details>
<summary><b>Roblox açılıyor ama oyuna giremiyorum.</b></summary>
Oyun ve ses trafiği UDP kullanır; ana program UDP'yi kapsamaz.
</details>

<details>
<summary><b>İnternetim gitti.</b></summary>
Bypass'tan çık, sonra <code>restore-dns.bat</code> çalıştır.
</details>

## 🔐 Güvenlik notları

- Windows tam modda Discord güncelleyicisi için **TLS 1.2 köprüsü** varsayılan olarak açıktır. Windows kök deposuna geçici bir sertifika ekler ve çıkarken siler. `--no-mitm` ile kapatılır.
- Eksik paketler (`cryptography`, `pystray`, `pillow`) `pip` ile kurulur.
- DNS sorguları Google, Cloudflare, OpenDNS ve AdGuard sunucularına gider; yedek olarak düz DNS kullanılır.

## 🗂️ Proje yapısı

```text
bypass.py        çekirdek
gui.py           pencere ve tepsi simgesi
engine.py        arka planda başlat/durdur
platforms/       Windows, Linux ve macOS ayarları
android/  ios/   mobil uygulamalar
packaging/       kurulum paketleri
tests/           otomatik testler
```

## 🤝 Katkı

Sorun bildirimi ve pull request'ler açıktır. Önce testleri çalıştır:

```sh
python -m unittest discover -s tests -t .
```

## 📄 Lisans

[MIT](LICENSE) · [Üçüncü taraf lisansları](THIRD_PARTY_LICENSES.md)

Yazılım olduğu gibi sunulur, garanti verilmez. Tabi olduğun yasalara ve kullanım şartlarına uymak senin sorumluluğundadır.
Discord veya Roblox ile bağlantılı değildir.
