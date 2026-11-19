"""Provider errors with actionable messages for every HTTP status family."""

from __future__ import annotations


_STATUS_INFO: dict[int, tuple[str, str, str]] = {
    400: ("Geçersiz istek", "Model, araç şeması veya gönderilen içerik API sözleşmesine uymuyor.", "İsteği ve tool şemasını kontrol et; otomatik tekrar denenmez."),
    401: ("Kimlik doğrulama başarısız", "API anahtarı eksik, hatalı veya süresi dolmuş.", "API anahtarını ve sağlayıcı ayarlarını kontrol et."),
    402: ("Ödeme gerekli", "Sağlayıcı hesap veya faturalandırma durumunu kabul etmedi.", "Hesap bakiyesi ve faturalandırmayı kontrol et."),
    403: ("Erişim reddedildi", "API anahtarı bu model veya işlem için yetkili değil.", "Model erişimini, proje izinlerini ve kota politikasını kontrol et."),
    404: ("Kaynak bulunamadı", "Model, endpoint veya istenen kaynak bulunamadı.", "Model kimliğini ve provider base URL ayarını kontrol et."),
    408: ("İstek zaman aşımına uğradı", "Sağlayıcı isteği zamanında tamamlayamadı.", "İstek yeniden denenebilir; timeout değerini artırabilirsin."),
    409: ("İstek çakışması", "Sağlayıcı aynı kaynak veya oturum üzerinde çakışma bildirdi.", "Oturumu veya isteği yeniden oluşturup tekrar dene."),
    413: ("İstek çok büyük", "Gönderilen konuşma geçmişi, tool çıktısı veya payload sınırı aşıyor.", "Geçmişi kısalt, çıktıyı sınırla veya yeni oturum başlat."),
    415: ("Desteklenmeyen içerik türü", "Sağlayıcı gönderilen medya veya içerik biçimini kabul etmiyor.", "İçerik türünü ve provider formatını kontrol et."),
    422: ("İşlenemeyen içerik", "İstek biçimsel olarak geçerli olsa da sağlayıcı tarafından doğrulanamadı.", "Model, parametre ve tool argümanlarını kontrol et."),
    429: ("İstek limiti aşıldı", "Kota veya kısa süreli hız limiti doldu.", "Darwin Retry-After/backoff uygular; gerekirse daha sonra tekrar dene."),
    500: ("Sağlayıcı iç hatası", "Sağlayıcı isteği işlerken beklenmeyen bir hata verdi.", "Geçici olabilir; Darwin yeniden denemeyi dener."),
    501: ("İşlem desteklenmiyor", "Sağlayıcı bu endpoint veya özelliği uygulamıyor.", "Başka bir model, endpoint veya provider kullan."),
    502: ("Sağlayıcı ağ geçidi hatası", "Sağlayıcı upstream servisten geçersiz yanıt aldı.", "Geçici olabilir; Darwin yeniden denemeyi dener."),
    503: ("Model geçici olarak kullanılamıyor", "Model yoğunluk, bakım veya geçici servis durumu nedeniyle yanıt veremedi.", "Darwin yeniden dener; model fallback tanımlıysa sıradaki modeli kullanır."),
    504: ("Sağlayıcı ağ geçidi zaman aşımı", "İstek upstream modele ulaşmadan veya yanıt dönmeden zaman aşımına uğradı.", "Geçici olabilir; tekrar dene veya timeout değerini artır."),
}


def _status_info(status_code: int) -> tuple[str, str, str]:
    if status_code in _STATUS_INFO:
        return _STATUS_INFO[status_code]
    if 400 <= status_code < 500:
        return ("İstemci isteği reddedildi", "Sağlayıcı istekte bir sorun buldu.", "İstek, kimlik bilgileri ve model ayarlarını kontrol et.")
    if 500 <= status_code < 600:
        return ("Sağlayıcı sunucu hatası", "Sağlayıcı isteği geçici veya kalıcı bir sunucu hatasıyla reddetti.", "Daha sonra tekrar dene veya fallback model kullan.")
    return ("Beklenmeyen HTTP yanıtı", "Sağlayıcı standart dışı bir HTTP durumu döndürdü.", "Sağlayıcı ayarlarını ve teknik ayrıntıyı kontrol et.")


class ProviderHTTPError(RuntimeError):
    def __init__(self, provider: str, status_code: int, detail: str = "") -> None:
        self.provider = provider
        self.status_code = int(status_code)
        self.detail = str(detail)
        super().__init__(f"{provider} API HTTP {self.status_code}: {self.detail}")

    @property
    def transient(self) -> bool:
        return self.status_code in {408, 429} or 500 <= self.status_code < 600

    @property
    def invalid_request(self) -> bool:
        return self.status_code == 400

    @property
    def title(self) -> str:
        return _status_info(self.status_code)[0]

    @property
    def explanation(self) -> str:
        return _status_info(self.status_code)[1]

    @property
    def action(self) -> str:
        return _status_info(self.status_code)[2]

    @property
    def retryable(self) -> bool:
        return self.transient

    def user_message(self) -> str:
        retry = "Evet" if self.retryable else "Hayır"
        detail = self.detail.strip()[:4000] or "Sağlayıcı ek teknik ayrıntı göndermedi."
        return (
            f"{self.provider} API HTTP {self.status_code} — {self.title}\n"
            f"Neden: {self.explanation}\n"
            f"Öneri: {self.action}\n"
            f"Otomatik tekrar: {retry}\n"
            f"Teknik ayrıntı: {detail}"
        )

    def __str__(self) -> str:
        return self.user_message()
