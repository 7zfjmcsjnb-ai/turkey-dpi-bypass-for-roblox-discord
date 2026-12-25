package hev.htproxy

/**
 * hev-socks5-tunnel (MIT) için JNI bağlaması.
 *
 * DOĞRULANMADI: Paket/sınıf/metot adları ve imzaları, projenin README'sindeki Android bölümünden hatırlananlara
 * dayanır; derlemeden önce jni/hev-socks5-tunnel içindeki `src/hev-jni.c` ile birebir karşılaştırın.
 * Eşleşmiyorsa yalnızca bu dosyayı güncelleyin.
 */
class TProxyService {
    companion object {
        init {
            System.loadLibrary("hev-socks5-tunnel")
        }

        @JvmStatic external fun TProxyStartService(configPath: String, fd: Int)
        @JvmStatic external fun TProxyStopService()
        @JvmStatic external fun TProxyGetStats(): LongArray?
    }
}
