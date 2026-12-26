# Bypass

[English](README.md)

**Discord** ve **Roblox**'un DNS zehirlemesi ve SNI tabanlı DPI ile engellenmesini aşar. Gerçek adresleri DNS-over-HTTPS
ile çözer ve TLS ClientHello'yu parçalar; böylece filtre sunucu adını tek parça halinde okuyamaz.

**VPN değildir**: trafik doğrudan hedef sunuculara gider, IP adresiniz gizlenmez.
Telemetri yoktur. Tüm dinleyiciler yalnızca loopback'tedir. Lisans: MIT.

## Hızlı başlangıç (Windows)

1. [Python 3.8+](https://www.python.org/downloads/) kurun ve **Add python.exe to PATH** kutusunu işaretleyin.
2. Bu depoyu indirin (**Code → Download ZIP**) ve klasöre çıkarın.
3. `bypass-gui.bat` dosyasını çalıştırıp yönetici iznini onaylayın.
4. Discord'u tamamen kapatın (sağ alt tepsi → Quit) ve yeniden açın.

**Pencereyi kapatmak programı durdurmaz.** Sistem tepsisinde (saatin yanında, `^` altında olabilir) çalışmaya devam eder.
Durdurup ayarları geri almak için penceredeki **Tamamen kapat** düğmesini veya tepsi menüsündeki **Çıkış**'ı kullanın.
İlk açılışta tepsi simgesi için `pystray` ve `pillow` paketleri `pip` ile kurulur.

### Penceredeki seçenekler

- **Erişime engelli TÜM siteleri aç:** Windows sistem proxy'sini kullanan uygulamaların (tarayıcılar) yerel ağ dışındaki
  web trafiğini Bypass üzerinden geçirir. DNS ve SNI tabanlı engelleri aşar. IP seviyesindeki engelleri aşamaz;
  onlar için VPN gerekir.
- **Tam mod:** Discord uygulaması ve Roblox çalışsın diye sistem DNS'ini değiştirir. Yönetici izni gerekir.
- **Profil:** yöntemlerin deneme sırası.

Tam mod açıkken `BypassDnsGuard` adlı bir zamanlanmış görev bulunur: bilgisayar kapanır veya elektrik giderse DNS bir
sonraki açılışta/oturumda geri alınır. Programdan normal çıkınca görev silinir.

### CMD modu (isteğe bağlı)

`bypass-full.bat` çalıştırın (tüm siteler için `--all-sites` ekleyin). Bu modda pencereyi kapatmak programı **durdurur**.
Sonrasında internet açılmazsa Bypass'tan çıkıp `restore-dns.bat` çalıştırın.

## Komut satırı

```sh
python bypass.py                      # yerel proxy + sistem PAC
python bypass.py --full               # tam mod: yerel DNS + şeffaf dinleyici (yönetici/root)
python bypass.py --test               # hattınızda hangi yöntem çalışıyor
python bypass.py --restore            # çökme sonrası ayarları geri al
```

| Seçenek | Anlamı |
|---|---|
| `--all-sites` | yalnızca Discord/Roblox değil, tüm siteler |
| `--profile auto\|vodafone` | yöntemlerin deneme sırası |
| `--strategy AD` | tek bir yöntemi zorlar; `off` parçalamayı kapatır |
| `--port N` | proxy portu (varsayılan 8080) |
| `--no-system` | sistem proxy'sine dokunma |
| `--no-mitm` | TLS 1.2 köprüsünü kapat (Windows) |
| `--dns-mode` | Linux/macOS DNS yöntemi |
| `-v` | ayrıntılı çıktı |

## Durum (önce bunu okuyun)

| Platform | Otomatik testler | Gerçek sistemde doğrulandı mı? | Başlıca kısıtlar |
|---|---|---|---|
| Windows | çekirdek loopback testleri, sahte PowerShell DNS testleri (Linux'ta çalıştırıldı) | Bu sürüm doğrulanmadı | tam mod için yönetici gerekir |
| Linux | sahte komut testleri | Doğrulanmadı | systemd-resolved veya NetworkManager gerekir |
| macOS | sahte komut testleri | Doğrulanmadı | root gerekir |
| Android | yalnızca Python çekirdeği | **Hiç derlenmedi** | ön plan hizmeti yok; Özel DNS ve uygulama içi DoH yakalamayı atlar |
| iOS | Swift testleri yazıldı, CI ile çalıştırın | **Hiç derlenmedi** | sistem proxy'sini yok sayan uygulamalar kapsanmaz |

Gerçek DPI davranışını hiçbir test kapsamaz. Ana program UDP'yi (sesli sohbet, oyun trafiği) kapsamaz; bu yüzden
Roblox sitesi ve API'si açılsa bile oyunun kendisi çalışmayabilir. Ayrıntılar: [docs/UNVERIFIED.md](docs/UNVERIFIED.md).

## Linux

```sh
sh packaging/linux/build-deb.sh 1.0.0 dist
sudo apt install ./dist/bypass_1.0.0_all.deb
sudo systemctl start bypass      # tam mod
sudo systemctl stop bypass       # DNS'i geri alır
sudo bypass restore              # acil geri alma
bypass                           # kullanıcı modu: yerel proxy + PAC (GNOME/KDE), root gerekmez
```

systemd-resolved varsa tam mod `/run/systemd/resolved.conf.d/` altına geçici bir dosya yazıp çözümleyiciyi yeniden yükler.
AppImage: `sh packaging/linux/build-appimage.sh` (`appimagetool` gerekir; hedef sistemde `python3` 3.8+ olmalı).

## macOS

`python3` 3.8+ gerekir.

```sh
sudo packaging/macos/install.sh
sudo bypass-ctl start
sudo bypass-ctl stop             # DNS'i de geri alır
sudo bypass restore              # acil geri alma
sudo packaging/macos/install.sh uninstall
```

DNS varsayılan olarak `/etc/resolver/<alan>` ile ayarlanır; yedek yöntem `--dns-mode networksetup`.
Menü çubuğu uygulaması ve imzalama: [docs/macos-signing.md](docs/macos-signing.md).

## Android

JDK 17, Android SDK, NDK 26.1.10909125, Gradle 8.7 ve Python 3.12 gerekir.

```sh
HEV_REF=<incelediğiniz etiket veya commit> sh android/scripts/fetch-native.sh
gradle -p android assembleRelease
```

`android/app/build/outputs/apk/release/` altındaki APK imzasızdır: kurmadan önce `apksigner` ile imzalayın.
GitHub Actions işi yalnızca depo değişkeni `HEV_REF` ayarlıysa çalışır.

## iOS

Xcode kurulu bir Mac, ücretli Apple Developer hesabı ve Network Extension (packet-tunnel-provider) entitlement'ı gerekir.

```sh
brew install xcodegen
swift test --package-path ios/BypassCore
cd ios && xcodegen generate && open Bypass.xcodeproj
```

## Güvenlik ve gizlilik

- **TLS 1.2 köprüsü (Windows, yalnızca yönetici, varsayılan açık):** Discord güncelleyicisi gibi bazı istemciler yalnızca
  TLS 1.2 konuşur. Program Discord alan adları için TLS'i yerelde sonlandırır; bunun için Windows kök deposuna geçici bir
  sertifika ekler ve kapanırken siler. Özel anahtar saklanmaz. `--no-mitm` ile kapatılır.
- Köprü ilk çalıştığında `cryptography` paketi yoksa `pip` ile kurulur.
- DNS sorguları herkese açık DoH sunucularına (Google, Cloudflare, OpenDNS, AdGuard) gider; yedek olarak düz UDP DNS kullanılır.
- `voice_udp_bypass.py` isteğe bağlı, deneysel bir Windows modülüdür ve `pydivert` gerektirir.

## Testler

```sh
python -m unittest discover -s tests -t .
```

## Sorumluluk reddi

Yazılım olduğu gibi sunulur, garanti verilmez. Tabi olduğunuz yasalara ve kullanım şartlarına uymak sizin sorumluluğunuzdadır.
Bu proje Discord veya Roblox ile bağlantılı değildir.

Lisanslar: [LICENSE](LICENSE), [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
