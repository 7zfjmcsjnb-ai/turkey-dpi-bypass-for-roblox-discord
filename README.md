<div align="center">

# 🛡️ Bypass

**Reach Discord, Roblox and other DPI-blocked sites without a VPN.**

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-GUI%20%2B%20CLI-0078D6)
![License](https://img.shields.io/badge/License-MIT-green)
![Telemetry](https://img.shields.io/badge/Telemetry-none-brightgreen)

🇬🇧 **English** · 🇹🇷 [Türkçe](README.tr.md)

</div>

---

## ✨ Features

| | |
|---|---|
| 🖥️ **Simple GUI** | One button to start and stop (interface in Turkish) |
| 📌 **Stays in the tray** | Closing the window does not stop it |
| 🌍 **All-sites mode** | Optionally route every website through Bypass |
| 🎮 **Full mode** | Makes the Discord app and Roblox website/API work |
| 🧠 **Self-tuning** | Tries several methods and remembers the one that works |
| 🔒 **Private** | No telemetry, listens only on your own computer |
| ♻️ **Self-cleaning** | Restores your DNS and proxy settings on exit |

## 🚀 Quick start (Windows)

1. Install [Python 3.8+](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.
2. Click **Code → Download ZIP** and extract it.
3. Run **`bypass-gui.bat`** and accept the administrator prompt.
4. Fully quit Discord (tray icon → Quit) and open it again. 🎉

> [!TIP]
> After closing the window, look for the icon near the clock (it may be under `^`).
> To quit completely, use **Tamamen kapat** or the tray menu's **Çıkış**.

## ⚙️ How it works

```mermaid
flowchart LR
    A[💻 Your app] --> B[🛡️ Bypass]
    B -->|DNS over HTTPS| C[🔎 Real IP address]
    B -->|Split TLS ClientHello| D[🚧 DPI filter]
    D --> E[🌐 Website]
```

1. **DNS:** addresses are resolved over encrypted DNS-over-HTTPS, so poisoned answers are avoided.
2. **Splitting:** the first TLS packet is cut into pieces, so the filter cannot read the site name in one go.
3. **Direct:** traffic goes straight to the site. There is no middle server.

## 🎛️ Options

| Option in the window | What it does |
|---|---|
| **Erişime engelli TÜM siteleri aç** | All-sites mode for browsers and other apps that use the system proxy |
| **Tam mod** | Changes system DNS for the Discord app and Roblox (needs admin) |
| **Profil** | Order in which methods are tried (`auto` or `vodafone`) |

## ⌨️ Command line

Prefer a console? Run `bypass-full.bat`, or use Python directly:

```sh
python bypass.py                  # local proxy + system PAC
python bypass.py --full           # full mode (admin/root)
python bypass.py --all-sites      # every website
python bypass.py --test           # find what works on your line
python bypass.py --restore        # restore settings
```

<details>
<summary><b>All parameters</b></summary>

| Parameter | Meaning |
|---|---|
| `--profile auto\|vodafone` | method order |
| `--strategy NAME` | force one method; `off` disables splitting |
| `--port N` | proxy port (default 8080) |
| `--no-system` | do not touch the system proxy |
| `--no-mitm` | disable the TLS 1.2 bridge |
| `--dns-mode` | Linux/macOS DNS method |
| `-v` | verbose output |

Methods: `tlsrec-tcp1`, `tcp1`, `tlsrec-mid-tcp2`, `multi`, `tcp-mid`, `disorder-tlsrec`, `disorder-tlsrec-mid`, `plain`.

</details>

## 🧩 Other platforms

Windows is the main platform. The others are **experimental**.

<details>
<summary><b>🐧 Linux</b></summary>

Needs systemd-resolved or NetworkManager for full mode.

```sh
sh packaging/linux/build-deb.sh 1.0.0 dist
sudo apt install ./dist/bypass_1.0.0_all.deb
sudo systemctl start bypass
sudo systemctl stop bypass      # restores DNS
```
</details>

<details>
<summary><b>🍎 macOS</b></summary>

```sh
sudo packaging/macos/install.sh
sudo bypass-ctl start
sudo bypass-ctl stop
```
See [signing notes](docs/macos-signing.md).
</details>

<details>
<summary><b>🤖 Android</b></summary>

Needs JDK 17, Android SDK, NDK 26.1.10909125, Gradle 8.7 and Python 3.12. Sign the APK before installing.

```sh
HEV_REF=<tag or commit> sh android/scripts/fetch-native.sh
gradle -p android assembleRelease
```
</details>

<details>
<summary><b>📱 iOS</b></summary>

Needs Xcode, a paid Apple Developer account and the Network Extension entitlement.

```sh
brew install xcodegen
cd ios && xcodegen generate && open Bypass.xcodeproj
```
</details>

## ❓ FAQ

<details>
<summary><b>Is this a VPN?</b></summary>
No. Your IP address is not hidden.
</details>

<details>
<summary><b>A site still does not open.</b></summary>
It may be blocked by IP address. Bypass cannot get around that; you need a VPN.
</details>

<details>
<summary><b>Roblox opens but I cannot play.</b></summary>
Game and voice traffic use UDP, which the main program does not handle.
</details>

<details>
<summary><b>My internet stopped working.</b></summary>
Quit Bypass, then run <code>restore-dns.bat</code>.
</details>

## 🔐 Security notes

- In full mode on Windows, a **TLS 1.2 bridge** is on by default for Discord's updater. It adds a temporary certificate to the Windows root store and removes it on exit. Disable it with `--no-mitm`.
- Missing packages (`cryptography`, `pystray`, `pillow`) are installed with `pip`.
- DNS queries go to Google, Cloudflare, OpenDNS and AdGuard resolvers, with plain DNS as a fallback.

## 🗂️ Project layout

```text
bypass.py        core engine
gui.py           window and tray icon
engine.py        background start/stop
platforms/       Windows, Linux and macOS settings
android/  ios/   mobile apps
packaging/       installers
tests/           automated tests
```

## 🤝 Contributing

Issues and pull requests are welcome. Run the tests first:

```sh
python -m unittest discover -s tests -t .
```

## 📄 License

[MIT](LICENSE) · [Third-party licenses](THIRD_PARTY_LICENSES.md)

Provided as is, without warranty. You are responsible for following the laws and terms that apply to you.
Not affiliated with Discord or Roblox.
