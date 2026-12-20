# Discord & Roblox DPI Bypass (Türkiye) — v2.6

[![Python](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20(Tam%20Mod)%20%7C%20Cross--Platform%20(Proxy)-lightgrey.svg)](#özellikler)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Türkiye’deki ISS’lerin (özellikle **Vodafone**, Türk Telekom, Superonline vb.) uyguladığı **DNS zehirlemesi** ve **TLS SNI tabanlı DPI (Derin Paket İnceleme)** engellerini aşmak için geliştirilmiş, hafif ve açık kaynaklı yerel proxy / şeffaf yönlendirme aracıdır.

> **Neden farklı?** Çekirdek motor **yalnızca Python 3.8+ standart kütüphanesini** kullanır; harici VPN sunucusuna trafiğinizi göndermez, trafiği doğrudan kendi hattınızdan geçirir.

---

## 📋 İçindekiler

- [Nasıl Çalışır?](#-nasıl-çalışır)
- [Özellikler](#-özellikler)
- [Kurulum](#-kurulum)
- [Kullanım Modları](#-kullanım-modları)
- [Komut Satırı Parametreleri (CLI)](#-komut-satırı-parametreleri-cli)
- [Projedeki Dosyalar](#-projedeki-dosyalar)
- [Güvenlik ve Geçici TLS 1.2 Köprüsü Hakkında](#-güvenlik-ve-geçici-tls-12-köprüsü-hakkında)
- [Sesli Sohbet (Deneysel UDP Modülü)](#-sesli-sohbet-deneysel-udp-modülü)
- [Sıkça Sorulan Sorular (FAQ)](#-sıkça-sorulan-sorular-faq)
- [Testleri Çalıştırma](#-testleri-çalıştırma)
- [Yasal Uyarı ve Lisans](#-yasal-uyarı-ve-lisans)

---

## 🧠 Nasıl Çalışır?

Erişim engelleri genellikle iki veya üç aşamada uygulanır:

1. **DNS Engeli / Yönlendirmesi:** ISS’nin DNS sunucusu `discord.com` veya `roblox.com` için yanlış/engelli IP (ör. `195.175.254.2`) döner.
   - **Çözüm:** Araç DNS sorgularını **DoH (DNS-over-HTTPS)** üzerinden (`8.8.8.8`, `1.1.1.1`, `8.8.4.4`, `1.0.0.1`, OpenDNS, AdGuard) keep-alive havuzuyla çözer ve sahte/yerel IP’leri filtreler.
2. **SNI / TLS DPI Engeli:** Bağlantı kurulurken gönderilen ilk TLS `ClientHello` paketindeki alan adı (SNI) ISS ekipmanları tarafından okunur ve bağlantıya `TCP RST` atılır.
   - **Çözüm:** `ClientHello` paketi hem **TLS Record** katmanında hem **TCP segment** katmanında (gerekirse düşük TTL’li sahte/disorder paketlerle) parçalanarak gönderilir.
3. **TLS 1.2 Güncelleyici Sorunu (Squirrel vb.):** Bazı masaüstü güncelleyiciler TLS 1.3 yerine yalnızca TLS 1.2 kullanır. TLS 1.2’de sunucu sertifikası şifresiz geldiği için ISS sertifika içindeki `discord.com` adını görüp bağlantıyı keser.
   - **Çözüm:** Tam modda yönetici izniyle çalışan geçici **TLS 1.2 → TLS 1.3 köprüsü**, yalnızca TLS 1.3 teklif etmeyen Discord güncelleyici bağlantılarını yerelde karşılayıp sunucuya TLS 1.3 ile (şifreli sertifikayla) bağlanır. Tarayıcılar, Electron ve Roblox bu köprüye girmez.

---

## ✨ Özellikler

- **Sıfır dış bağımlılık (çekirdek):** Sadece Python 3.8+ ile çalışır (`--full` TLS 1.2 köprüsü için tek seferlik `cryptography` otomatik kurulur).
- **Akıllı Strateji Seçimi:** `tlsrec-tcp1`, `tcp1`, `tlsrec-mid-tcp2`, `multi`, `tcp-mid`, `disorder-tlsrec`, `disorder-tlsrec-mid`, `plain` yöntemlerini otomatik dener ve çalışan yöntemi alan adı grubuna göre önbelleğe alır.
- **İki Ana Çalışma Modu:**
  - **Proxy + PAC Modu (Yönetici gerekmez):** `127.0.0.1:8080` üzerinde proxy + `/proxy.pac` açar. Sadece Discord ve Roblox alan adlarını yönlendirir, diğer tüm siteler doğrudan (DIRECT) bağlanır.
  - **Tam Mod (`--full`, Yönetici gerekir):** Yerel DNS (`53/UDP` + `53/TCP`) + şeffaf TLS dinleyici (`443`, `80`, `2053`, `2083`, `8443`) açar. Masaüstü Discord uygulaması, güncelleyici ve Roblox istemcisi için idealdir.
- **Güvenli Geri Alma:** Sanal/VPN bağdaştırıcılarına (`SplitWire`, `WireGuard`, `OpenVPN`, `Hyper-V`, `WSL` vb.) dokunmaz. Kapanırken DNS ayarlarını (`dns_backup.json`), Windows PAC ayarını ve geçici TLS sertifikasını (`BypassLocalTLS12`) otomatik temizler.
- **Dahili Hat Tanı Aracı (`--test`):** Hattınızda hangi yöntemin çalışıp hangisinin takıldığını tek komutla raporlar.

---

## 🚀 Kurulum

### Yöntem 1: Tek Tık Kurulum (`setup.bat`)

1. [Releases](https://github.com/7zfjmcsjnb-ai/turkey-dpi-bypass-for-roblox-discord/releases) sayfasından `DpiBypassSetup.exe` dosyasını indirin.
2. Dosyaya çift tıklayın ve dil seçin (**Türkçe / English / Русский**).
3. Kurulum sihirbazı şunları otomatik yapar:
   - Tüm proje dosyalarını bilgisayara kurar.
   - Python 3.8+ kurulu değilse `winget` veya resmi kurulum üzerinden kurar.
   - TLS 1.2 köprüsü için `cryptography` paketini kurar.
   - Masaüstüne **Discord-Roblox Bypass** ve **Bypass Restore DNS** kısayollarını oluşturur.

### Yöntem 2: Manuel Kurulum

1. [python.org](https://www.python.org/downloads/) adresinden **Python 3.8+** indirin. Kurulum sırasında **"Add python.exe to PATH"** kutucuğunu mutlaka işaretleyin.
2. Repoyu indirin / klonlayın:
   ```bash
   git clone https://github.com/KULLANICI_ADIN/REPO_ADIN.git
   cd REPO_ADIN
   ```
3. (Önerilen — Discord güncelleyici TLS 1.2 köprüsü için):
   ```bash
   pip install cryptography
   ```

---

## 🎮 Kullanım Modları

### 1. Tam Mod — Masaüstü Uygulamalar (Önerilen)
Discord masaüstü uygulaması, güncelleyici ve Roblox istemcisi için en sorunsuz yöntemdir:
- **`bypass-full.bat`** dosyasına çift tıklayın (Yönetici izni isteyecektir).
- Açılan siyah pencere **arka planda açık kaldığı sürece** aktif kalır.
- Discord’u sağ alt sistem tepsisinden tamamen kapatıp (`Quit Discord`) yeniden açın.
- Kapatmak için pencereyi kapatın veya `Ctrl+C` yapın; DNS ve sertifika ayarları otomatik geri alınır.

### 2. Proxy / PAC Modu — Sadece Tarayıcı (Yönetici Gerekmez)
Yönetici izniniz yoksa veya sadece tarayıcı üzerinden Discord/Roblox’a girmek istiyorsanız:
```bash
python bypass.py --profile vodafone
```
Windows sistem PAC ayarını otomatik olarak `http://127.0.0.1:8080/proxy.pac` yapar. Kapatınca geri alır.

### 3. Hat Testi (Hangi yöntem çalışıyor?)
```bash
python bypass.py --test
```
DNS çözümlemesini, hedef sitelerdeki tüm TLS parçalama yöntemlerini ve `updates.discord.com` TLS 1.2 uçuşunu test eder.

### 4. Acil DNS / Sertifika Geri Alma
Bilgisayar aniden kapanırsa veya internetinizde DNS sorunu kalırsa:
- **`restore-dns.bat`** dosyasına çift tıklayın (veya `python bypass.py --restore` çalıştırın).

---

## ⚙️ Komut Satırı Parametreleri (CLI)

| Parametre | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `--full` | Kapalı | Tam mod: Yerel DNS (`53`) + şeffaf dinleyici (`443` vb.) açar. Yönetici gerekir. |
| `--profile` | `auto` | Strateji deneme sırası: `auto` veya `vodafone`. |
| `--strategy` | `auto` | Tek bir stratejiyi zorlar (`tlsrec-tcp1`, `tcp1`, `tlsrec-mid-tcp2`, `multi`, `tcp-mid`, `disorder-tlsrec`, `disorder-tlsrec-mid`, `plain`, `off`). |
| `--port` | `8080` | Yerel HTTP/CONNECT proxy ve PAC portu (doluysa `+9` porta kadar boş olanı seçer). |
| `--delay` | `0.02` | Parçalanmış paketler arası bekleme süresi (saniye). |
| `--frag-ports` | `443` | Proxy modunda parçalanacak hedef portlar (virgülle ayrılmış). |
| `--no-system` | Kapalı | Windows sistem proxy (PAC) ayarına dokunmaz. |
| `--no-mitm` | Kapalı | Discord güncelleyici için geçici TLS 1.2 köprüsünü devre dışı bırakır. |
| `--test` | Kapalı | Hattınızdaki DNS ve stratejileri test edip çıkar. |
| `--restore` | Kapalı | `dns_backup.json` üzerinden DNS’i geri yükler ve geçici sertifikayı siler. |
| `-v`, `--verbose` | Kapalı | Bağlantı, DNS ve strateji denemelerinin ayrıntılı loglarını gösterir. |

---

## 📁 Projedeki Dosyalar

| Dosya | Açıklama |
| :--- | :--- |
| `bypass.py` | Ana uygulama: DoH istemcisi, TLS/TCP parçalayıcı, Proxy/PAC sunucusu, `--full` DNS + şeffaf dinleyici ve TLS 1.2 köprüsü. |
| `bypass-full.bat` | Yönetici izni alıp `bypass.py --full --profile vodafone` komutunu başlatan Windows kısayolu. |
| `restore-dns.bat` | DNS ayarlarını sıfırlayan ve geçici `BypassLocalTLS12` sertifikasını temizleyen kurtarma aracı. |
| `voice_udp_bypass.py` | *(İsteğe bağlı / Deneysel)* Discord sesli sohbet UDP paketleri için `pydivert` tabanlı TTL=2 sahte paket gönderici. |
| `test_bypass.py` | İnternet bağlantısı olmadan yerel döngü (loopback) üzerinde tüm motoru test eden birim testleri. |
| `README.txt` | Klasör içinde Not Defteri ile kolayca okunabilecek adım adım sade kullanım kılavuzu. |

---

## 🔐 Güvenlik ve Geçici TLS 1.2 Köprüsü Hakkında

Kod tamamen şeffaf ve okunabilirdir. Yönetici modunda çalıştırıldığında oluşturulan geçici sertifika konusunda bilmeniz gerekenler:

1. **Neden var?** Yalnızca `updates.discord.com` gibi TLS 1.3 desteklemeyen eski Squirrel güncelleyicilerinin TLS 1.2 el sıkışmasını yerelde sonlandırıp sunucuya **TLS 1.3** ile bağlanmak için kullanılır.
2. **Kapsam sınırı:** Sertifika yalnızca `updates.discord.com`, `discord.com`, `*.discord.com`, `discordapp.net`, `*.discordapp.net`, `*.dl2.discordapp.net` alan adlarını kapsar. Banka, e-posta, tarayıcı veya Roblox trafiğine kesinlikle dokunmaz.
3. **Anahtar diske kaydedilmez:** Her çalıştırmada 2048-bit RSA anahtar bellekte üretilir, 2 gün geçerlidir, parola korumalı olarak SSLContext’e yüklenir ve geçici dosya aynı milisaniyede silinir.
4. **Otomatik temizlik:** Program kapanırken `BypassLocalTLS12` sertifikası Windows `Root` deposundan otomatik silinir. İstemeyenler `--no-mitm` parametresi ile kapatabilir.

---

## 🎙️ Sesli Sohbet (Deneysel UDP Modülü)

`bypass.py` TCP/TLS trafiğini (sohbet, arayüz, güncellemeler, Roblox web/oyun oturumu) çözer. Discord **Sesli Sohbet (UDP)** bazı ISS’lerde ayrıca engellenebilir:

- Eğer sesli sohbette **"RTC Bağlanıyor"** ekranında kalıyorsanız, isteğe bağlı `voice_udp_bypass.py` dosyasını deneyebilirsiniz:
  ```bash
  pip install pydivert
  python voice_udp_bypass.py   # Yönetici komut satırından çalıştırın
  ```
- **Not:** ISS Discord ses sunucularının UDP portlarını tamamen düşürüyorsa (`drop`), bu betik işe yaramaz; sesli sohbet için Split-Tunnel (yalnızca Discord’u geçiren) WireGuard veya Cloudflare WARP kullanmanız gerekir.

---

## ❓ Sıkça Sorulan Sorular (FAQ)

<details>
<summary><b>1. Programı kapattıktan sonra internetim gitti, ne yapmalıyım?</b></summary>

Tam mod (`--full`) sistem DNS’ini `127.0.0.1` yapar ve program kapanırken eski haline döndürür. Eğer elektrik kesintisi, görev yöneticisinden zorla kapatma veya çökme yaşandıysa **`restore-dns.bat`** dosyasına çift tıklayın. Sorun sürerse: `Windows Ayarları > Ağ ve İnternet > Bağdaştırıcı Özellikleri > DNS sunucusu ataması` kısmını **Otomatik (DHCP)** yapın.
</details>

<details>
<summary><b>2. "443 portu açılamadı" veya "53 UDP portu açılamadı" hatası alıyorum.</b></summary>

- **Port 53 (UDP) çakışması:** Windows Mobil Etkin Nokta (Hotspot), İnternet Bağlantısı Paylaşımı (ICS), Docker Desktop, WSL2, Hyper-V, AdGuard Home veya başka bir yerel DNS sunucusu 53 portunu tutuyor olabilir. Bunları geçici kapatın.
- **Port 443 (TCP) çakışması:** Araç `127.0.0.1:443` doluysa otomatik olarak `127.0.10.1:443` dener. İkisi de doluysa IIS, VMware Workstation (Shared VMs), Skype veya çalışan bir VPN/proxy servisi 443 portunu kullanıyordur. Konsoldaki `Tutucu süreç: ...` uyarısına bakarak o servisi durdurun.
</details>

<details>
<summary><b>3. SplitWire, GoodbyeDPI veya Cloudflare WARP ile aynı anda çalışır mı?</b></summary>

**Hayır, çakışır.** Birden fazla DPI/DNS/VPN aracını aynı anda çalıştırmak port ve DNS çakışmasına yol açar. Bu aracı kullanırken diğerlerini kapatın. (Araç aktif VPN bağdaştırıcılarını algılarsa uyarı verir ve onlara dokunmaz.)
</details>

<details>
<summary><b>4. Windows "DNS over HTTPS zorunlu (EnableAutoDoh=2)" uyarısı nedir?</b></summary>

Windows ayarlarında veya ağ profilinizde "Şifrelenmiş DNS zorunlu" aktifse, Windows `127.0.0.1:53` yerel DNS sunucusuna şifresiz sorgu göndermeyi reddedebilir. Bu durumda Windows DNS ayarlarında DoH’u "Kapalı" yapıp kontrolü araca bırakmalısınız (araç zaten dışarıya DoH ile gider).
</details>

<details>
<summary><b>5. Discord açılırken "Update Failed" veya sonsuz döngüde kalıyor.</b></summary>

`bypass-full.bat` ile (Yönetici olarak) başlattığınızdan ve `--no-mitm` kullanmadığınızdan emin olun. Açılışta `[OK] TLS 1.2 köprüsü hazır` mesajını görmelisiniz. Ayrıca ilk seferde `cryptography` paketinin kurulabilmesi için internet erişiminiz açık olmalıdır.
</details>

<details>
<summary><b>6. Roblox tarayıcıdan açılıyor ama Roblox Player oyuna girerken hata veriyor.</b></summary>

Proxy modu (`bypass.py`) sadece tarayıcı ve Windows PAC destekleyen uygulamalarda çalışır. Roblox Player (masaüstü istemcisi) için mutlaka **`bypass-full.bat`** (Tam Mod) kullanmalısınız. Eğer ISS oyun sunucusu IP bloklarını tamamen IP bazlı engelliyorsa (DPI yerine IP drop), parçalama yetersiz kalabilir ve VPN gerekir.
</details>

<details>
<summary><b>7. Linux veya macOS’ta çalışır mı?</b></summary>

- **Proxy/PAC modu (`python3 bypass.py --no-system`):** Linux ve macOS’ta çalışır. Tarayıcı veya sistem proxy’sini `127.0.0.1:8080` (veya PAC adresine) ayarlayarak kullanabilirsiniz.
- **Tam Mod (`--full`):** Şu an yalnızca Windows içindir (`PowerShell`, `certutil`, `winreg` kullanır).
</details>

<details>
<summary><b>8. Hedef listesine başka siteler ekleyebilir miyim?</b></summary>

Evet. `bypass.py` içindeki `TARGETS` listesinin sonuna istediğiniz alan adını ekleyebilirsiniz. (Alt alan adları otomatik kapsanır.)
</details>

<details>
<summary><b>9. Antivirüs / Windows Defender neden uyarı verebilir?</b></summary>

Betik sistem DNS’ini değiştirdiği, yerel 53/443 portunu dinlediği ve Discord güncelleyici için yerel sertifika yüklediği için bazı antivirüsler sezgisel (heuristic) uyarı verebilir. Tüm kaynak kodu açıkça okuyabilir, kendiniz denetleyip çalıştırabilirsiniz.
</details>

---

## 🧪 Testleri Çalıştırma

İnternet bağlantısı veya engelli bir hat olmadan aracın tüm bileşenlerini doğrulamak için:

```bash
python test_bypass.py
```

---

## ⚖️ Yasal Uyarı ve Lisans

Bu proje yalnızca eğitim, ağ araştırması ve teknik uyumluluk amaçlarıyla geliştirilmiştir. Kullanıcı, bulunduğu ülkenin yasa ve düzenlemelerine uymaktan kendisi sorumludur.

[MIT Lisansı](LICENSE) ile lisanslanmıştır.
