# Bypass

[Türkçe](README.tr.md)

Gets around DNS poisoning and SNI-based DPI blocking of **Discord** and **Roblox**. It resolves real addresses over
DNS-over-HTTPS and splits the TLS ClientHello so that the filter cannot read the server name in one piece.

It is **not a VPN**: traffic goes straight to the target servers and your IP address is not hidden.
No telemetry. All listeners are loopback-only. MIT license.

## Quick start (Windows)

1. Install [Python 3.8+](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.
2. Download this repository (**Code → Download ZIP**) and extract it.
3. Run `bypass-gui.bat` and accept the administrator prompt.
4. Fully quit Discord (tray icon → Quit) and open it again.

**Closing the window does not stop the program.** It keeps running in the system tray (near the clock, possibly under `^`).
To stop it and restore your settings, use **Tamamen kapat** in the window or **Çıkış** in the tray menu.
The interface is in Turkish. The first launch installs `pystray` and `pillow` with `pip` for the tray icon.

### Options in the window

- **Erişime engelli TÜM siteleri aç** (open all blocked sites): routes all non-local web traffic of apps that use the
  Windows system proxy (browsers) through Bypass. It defeats DNS and SNI-based blocks. It cannot defeat IP-level blocks;
  those need a VPN.
- **Tam mod** (full mode): changes system DNS so that the Discord app and Roblox work. Needs administrator rights.
- **Profil**: order in which methods are tried.

While full mode is on, a scheduled task named `BypassDnsGuard` exists so that DNS is restored at the next boot or logon
if the PC is shut down or loses power. It is removed when you quit normally.

### Command-line mode (optional)

Run `bypass-full.bat` (add `--all-sites` for all sites). In this mode closing the window **does** stop the program.
If the internet stops working afterwards, quit Bypass and run `restore-dns.bat`.

## Command line

```sh
python bypass.py                      # local proxy + system PAC
python bypass.py --full               # full mode: local DNS + transparent listener (admin/root)
python bypass.py --test               # show which method works on your line
python bypass.py --restore            # restore settings after a crash
```

| Option | Meaning |
|---|---|
| `--all-sites` | handle every website, not only Discord/Roblox |
| `--profile auto\|vodafone` | order in which methods are tried |
| `--strategy NAME` | force one method; `off` disables splitting |
| `--port N` | proxy port (default 8080) |
| `--no-system` | do not touch the system proxy |
| `--no-mitm` | disable the TLS 1.2 bridge (Windows) |
| `--dns-mode` | Linux/macOS DNS method |
| `-v` | verbose output |

## Status (read this first)

| Platform | Automated tests | Tried on a real system? | Main limits |
|---|---|---|---|
| Windows | core loopback tests, fake PowerShell DNS tests (run on Linux) | Not verified for this version | needs admin for full mode |
| Linux | fake-command tests | Not verified | needs systemd-resolved or NetworkManager |
| macOS | fake-command tests | Not verified | needs root |
| Android | Python core only | **Never built** | no foreground service; Private DNS and in-app DoH escape capture |
| iOS | Swift tests written, run them via CI | **Never built** | apps that ignore the system proxy are not covered |

Behaviour against real DPI is not covered by any test. UDP (voice chat, game traffic) is not covered by the main program,
so Roblox gameplay may not work even when the website and API do. Details: [docs/UNVERIFIED.md](docs/UNVERIFIED.md).

## Linux

```sh
sh packaging/linux/build-deb.sh 1.0.0 dist
sudo apt install ./dist/bypass_1.0.0_all.deb
sudo systemctl start bypass      # full mode
sudo systemctl stop bypass       # restores DNS
sudo bypass restore              # emergency restore
bypass                           # user mode: local proxy + PAC (GNOME/KDE), no root
```

With systemd-resolved, full mode writes a temporary file to `/run/systemd/resolved.conf.d/` and reloads the resolver.
AppImage: `sh packaging/linux/build-appimage.sh` (needs `appimagetool`; the target needs `python3` 3.8+).

## macOS

Needs `python3` 3.8+.

```sh
sudo packaging/macos/install.sh
sudo bypass-ctl start
sudo bypass-ctl stop             # also restores DNS
sudo bypass restore              # emergency restore
sudo packaging/macos/install.sh uninstall
```

DNS uses `/etc/resolver/<domain>` by default; `--dns-mode networksetup` is the fallback.
Menu bar app and signing: [docs/macos-signing.md](docs/macos-signing.md).

## Android

Needs JDK 17, Android SDK, NDK 26.1.10909125, Gradle 8.7 and Python 3.12.

```sh
HEV_REF=<reviewed tag or commit> sh android/scripts/fetch-native.sh
gradle -p android assembleRelease
```

The APK in `android/app/build/outputs/apk/release/` is unsigned: sign it with `apksigner` before installing.
The GitHub Actions job runs only when the repository variable `HEV_REF` is set.

## iOS

Needs a Mac with Xcode, a paid Apple Developer account and the Network Extension (packet-tunnel-provider) entitlement.

```sh
brew install xcodegen
swift test --package-path ios/BypassCore
cd ios && xcodegen generate && open Bypass.xcodeproj
```

## Security and privacy

- **TLS 1.2 bridge (Windows, admin only, on by default):** some clients such as the Discord updater speak only TLS 1.2.
  For Discord domains the program terminates TLS locally using a temporary certificate that it adds to the Windows
  root store and removes on exit. The private key is not kept. Disable it with `--no-mitm`.
- The first run of the bridge installs the `cryptography` package with `pip` if it is missing.
- DNS queries are sent to public DoH resolvers (Google, Cloudflare, OpenDNS, AdGuard), with plain UDP DNS as a fallback.
- `voice_udp_bypass.py` is an optional, experimental Windows module that needs `pydivert`.

## Tests

```sh
python -m unittest discover -s tests -t .
```

## Disclaimer

Provided as is, without warranty. You are responsible for complying with the laws and terms of service that apply to you.
This project is not affiliated with Discord or Roblox.

Licenses: [LICENSE](LICENSE), [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
