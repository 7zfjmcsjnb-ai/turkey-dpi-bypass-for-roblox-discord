# macOS imzalama ve notarizasyon (sizin yapacağınız adımlar)

Bu adımları ben çalıştırmadım ve çalıştıramam (Apple Developer hesabı ve macOS gerekir). Komutlar Apple'ın
resmi dokümanındaki akışa dayanır; kimlik/parola alanlarını kendi değerlerinizle değiştirin.

1. `cd packaging/macos/menubar && pip install py2app rumps && python3 setup.py py2app` → `dist/Bypass.app`
2. İmzala (Hardened Runtime ile):
   `codesign --force --deep --options runtime --timestamp --sign "Developer ID Application: AD (TAKIMID)" dist/Bypass.app`
3. Doğrula: `codesign --verify --deep --strict --verbose=2 dist/Bypass.app`
4. Zip: `ditto -c -k --keepParent dist/Bypass.app Bypass.zip`
5. Notarize: `xcrun notarytool submit Bypass.zip --apple-id ID --team-id TAKIMID --password UYGULAMA-PAROLASI --wait`
6. Zımbala: `xcrun stapler staple dist/Bypass.app`
7. Dağıtım için `.dmg`/`.pkg` içine koyup aynı şekilde imzalayıp notarize edin.

Not: Gömülü Python için py2app, kütüphane imzalarını ayrıca gerektirebilir; hata alırsanız `codesign` çıktısına
göre iç `.so/.dylib` dosyalarını da imzalayın. CLI sürümü (`install.sh`) imzasız çalışır; Gatekeeper yalnızca
indirilen `.app/.pkg` için devreye girer.
