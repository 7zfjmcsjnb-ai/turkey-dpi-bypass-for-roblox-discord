"""Küçük çok dilli metin sözlüğü (TR/EN/RU/DE) - platform katmanı mesajları için.

Yapı: STRINGS[dil][anahtar]; eksik anahtar -> EN -> TR -> anahtarın kendisi.
Dil seçimi: BYPASS_LANG ortam değişkeni, yoksa LANG/LC_ALL, yoksa EN.
(Not: mevcut Windows çekirdek mesajları Türkçe kalmıştır; bu modül yeni katmanlar içindir.)
"""
import os

LANGS = ("tr", "en", "ru", "de")

STRINGS = {
    "tr": {
        "full_started": "Tam mod açık. Discord'u tamamen kapatıp yeniden aç; Roblox'u doğrudan başlatabilirsin.",
        "need_root": "Bu işlem için yönetici (root) yetkisi gerekir: sudo ile çalıştır.",
        "full_unsupported": "--full bu platformda desteklenmiyor.",
        "dns_applied_domains": "Alan bazlı DNS açık ({n} alan adı yalnızca yerel sunucuya yönlendirildi); kapanırken otomatik geri alınacak.",
        "dns_applied_all": "Sistem DNS'i 127.0.0.1'e çevrildi, kapanırken otomatik geri alınacak.",
        "dns_restored": "DNS ayarları geri alındı.",
        "dns_restore_failed": "DNS geri yükleme sırasında hata oluştu; 'restore' komutunu tekrar çalıştır.",
        "no_backup": "Geri alınacak yedek yok, ayarların zaten normal.",
        "pac_set": "Sistem proxy ayarı (PAC) açıldı, kapanırken geri alınacak.",
        "pac_restored": "Sistem proxy ayarı geri alındı.",
        "pac_unsupported": "Bu masaüstünde sistem proxy otomatik ayarlanamadı; PAC adresini elle gir: {url}",
        "linux_no_resolver": "Desteklenen DNS yöneticisi bulunamadı (systemd-resolved veya NetworkManager gerekir).",
        "cmd_failed": "Komut başarısız: {cmd}: {err}",
        "mac_service_none": "Etkin ağ hizmeti bulunamadı.",
        "port_busy": "{port} portu açılamadı.",
        "mobile_private_dns": "Android 'Özel DNS' açık görünüyor; DNS yakalanamayabilir. Ayarlardan kapat veya 'Otomatik' yap.",
        "mobile_start": "Başlat",
        "mobile_stop": "Durdur",
    },
    "en": {
        "full_started": "Full mode is on. Fully quit and restart Discord; you can launch Roblox directly.",
        "need_root": "This action needs administrator (root) rights: run it with sudo.",
        "full_unsupported": "--full is not supported on this platform.",
        "dns_applied_domains": "Domain-scoped DNS is on ({n} domains routed to the local server only); it will be reverted on exit.",
        "dns_applied_all": "System DNS now points to 127.0.0.1; it will be reverted on exit.",
        "dns_restored": "DNS settings were restored.",
        "dns_restore_failed": "Restoring DNS failed; run the 'restore' command again.",
        "no_backup": "Nothing to restore; your settings are already normal.",
        "pac_set": "System proxy (PAC) enabled; it will be reverted on exit.",
        "pac_restored": "System proxy setting restored.",
        "pac_unsupported": "Could not set the system proxy automatically on this desktop; enter the PAC URL manually: {url}",
        "linux_no_resolver": "No supported DNS manager found (systemd-resolved or NetworkManager required).",
        "cmd_failed": "Command failed: {cmd}: {err}",
        "mac_service_none": "No active network service found.",
        "port_busy": "Could not open port {port}.",
        "mobile_private_dns": "Android 'Private DNS' looks enabled; DNS capture may not work. Turn it off or set it to 'Automatic'.",
        "mobile_start": "Start",
        "mobile_stop": "Stop",
    },
    "ru": {
        "full_started": "Полный режим включён. Полностью закройте и снова запустите Discord; Roblox можно запускать напрямую.",
        "need_root": "Для этого действия нужны права администратора (root): запустите через sudo.",
        "full_unsupported": "--full не поддерживается на этой платформе.",
        "dns_applied_domains": "Включён DNS по доменам ({n} доменов направлено только на локальный сервер); при выходе настройки будут возвращены.",
        "dns_applied_all": "Системный DNS указывает на 127.0.0.1; при выходе настройка будет возвращена.",
        "dns_restored": "Настройки DNS восстановлены.",
        "dns_restore_failed": "Не удалось восстановить DNS; запустите команду 'restore' ещё раз.",
        "no_backup": "Восстанавливать нечего, настройки уже в норме.",
        "pac_set": "Системный прокси (PAC) включён; при выходе будет возвращён.",
        "pac_restored": "Настройка системного прокси восстановлена.",
        "pac_unsupported": "Не удалось автоматически настроить системный прокси; укажите адрес PAC вручную: {url}",
        "linux_no_resolver": "Не найден поддерживаемый менеджер DNS (нужен systemd-resolved или NetworkManager).",
        "cmd_failed": "Команда не выполнена: {cmd}: {err}",
        "mac_service_none": "Активная сетевая служба не найдена.",
        "port_busy": "Не удалось открыть порт {port}.",
        "mobile_private_dns": "Похоже, включён 'Частный DNS' Android; перехват DNS может не работать. Отключите его или выберите 'Автоматически'.",
        "mobile_start": "Запустить",
        "mobile_stop": "Остановить",
    },
    "de": {
        "full_started": "Vollmodus aktiv. Discord vollständig beenden und neu starten; Roblox kann direkt gestartet werden.",
        "need_root": "Diese Aktion benötigt Administratorrechte (root): mit sudo ausführen.",
        "full_unsupported": "--full wird auf dieser Plattform nicht unterstützt.",
        "dns_applied_domains": "Domainbasiertes DNS ist aktiv ({n} Domains nur an den lokalen Server geleitet); wird beim Beenden zurückgesetzt.",
        "dns_applied_all": "System-DNS zeigt auf 127.0.0.1; wird beim Beenden zurückgesetzt.",
        "dns_restored": "DNS-Einstellungen wurden wiederhergestellt.",
        "dns_restore_failed": "DNS-Wiederherstellung fehlgeschlagen; den Befehl 'restore' erneut ausführen.",
        "no_backup": "Nichts wiederherzustellen; die Einstellungen sind bereits normal.",
        "pac_set": "System-Proxy (PAC) aktiviert; wird beim Beenden zurückgesetzt.",
        "pac_restored": "System-Proxy-Einstellung wiederhergestellt.",
        "pac_unsupported": "System-Proxy konnte auf diesem Desktop nicht automatisch gesetzt werden; PAC-URL manuell eintragen: {url}",
        "linux_no_resolver": "Kein unterstützter DNS-Manager gefunden (systemd-resolved oder NetworkManager nötig).",
        "cmd_failed": "Befehl fehlgeschlagen: {cmd}: {err}",
        "mac_service_none": "Kein aktiver Netzwerkdienst gefunden.",
        "port_busy": "Port {port} konnte nicht geöffnet werden.",
        "mobile_private_dns": "Android 'Privates DNS' scheint aktiv; DNS-Erfassung funktioniert eventuell nicht. Ausschalten oder auf 'Automatisch' stellen.",
        "mobile_start": "Starten",
        "mobile_stop": "Stoppen",
    },
}


def current_lang():
    for var in ("BYPASS_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = (os.environ.get(var) or "").lower()
        if v[:2] in LANGS:
            return v[:2]
    return "en"


def t(key, **kw):
    lang = current_lang()
    for code in (lang, "en", "tr"):
        s = STRINGS.get(code, {}).get(key)
        if s is not None:
            return s.format(**kw) if kw else s
    return key
