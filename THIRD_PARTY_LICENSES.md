# Üçüncü taraf bileşenler / Third-party components

Proje lisansı: **MIT**. Aşağıdaki lisanslar bilgime dayanır ve bu ortamda **doğrulanmadı**; dağıtmadan önce her bileşenin resmi
lisans dosyasından teyit edin. GPL/AGPL bağımlılığı eklenmemiştir.

| Bileşen | Nerede | Beklenen lisans | Zorunlu mu |
|---|---|---|---|
| Python standart kütüphanesi | masaüstü çekirdeği | PSF | evet |
| cryptography | yalnızca Windows TLS 1.2 köprüsü (çalışma zamanında pip ile) | Apache-2.0 / BSD (çift) | hayır (opsiyonel, mevcut) |
| pydivert / WinDivert | yalnızca `voice_udp_bypass.py` (Windows, mevcut) | **LGPL-3.0 (pydivert), WinDivert LGPL/GPL çift lisans** | hayır (opsiyonel, mevcut, DEĞİŞTİRİLMEDİ) |
| Chaquopy | Android (gömülü Python) | MIT? | Android için |
| AndroidX, Kotlin stdlib | Android | Apache-2.0 | Android için |
| hev-socks5-tunnel (+ lwIP, yaml altmodülleri) | Android (yerel tun2socks) | MIT? (alt bileşenler farklı olabilir) | Android için |
| JUnit 4 | Android testleri | EPL-1.0 | hayır (yalnızca test) |
| py2app, rumps | macOS menü çubuğu (yalnızca derleme) | MIT?, BSD-3? | hayır |
| appimagetool | Linux AppImage (yalnızca derleme) | MIT? | hayır |
| XcodeGen | iOS proje üretimi (yalnızca derleme) | MIT? | hayır |
| Apple SDK / Network Extension | iOS | Apple geliştirici lisansı | iOS için |

Not: `pydivert` zaten mevcut ve isteğe bağlı bir Windows bileşenidir; bu çalışmada eklenmedi ve değiştirilmedi. Yeni bir
GPL ailesi bağımlılık gerekirse eklemeden önce sorulacaktır.
