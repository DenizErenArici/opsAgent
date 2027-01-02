"""Uygulama hataları. Servis katmanı bunları fırlatır; API katmanı HTTP cevabına çevirir.

Servis HTTP bilmez (ajan araçları da servisi çağırıyor); sadece "ne oldu" der.
Hangi HTTP kodu döneceği hatanın kendi üzerinde yazılı, tek bir yakalayıcı çevirir.
"""


class AppError(Exception):
    code = "APP_ERROR"
    status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status = 404


class InvalidTransitionError(AppError):
    """İzinli olmayan durum geçişi (örn. RESOLVED -> OPEN)."""
    code = "INVALID_TRANSITION"
    status = 409


class ConflictError(AppError):
    """Benzersiz olması gereken bir değer zaten var (örn. makale slug'ı)."""
    code = "CONFLICT"
    status = 409


class AlreadyRepliedError(ConflictError):
    """Onaylanan taslak yazıldıktan sonra talebe başka cevap onaylanmış. Panel bu koda göre "yine de onayla" gösterir."""
    code = "ALREADY_REPLIED"


class ForbiddenError(AppError):
    """Kimlik var ama izin yok: CSRF token tutmadı ya da rol yetmiyor."""
    code = "FORBIDDEN"
    status = 403


class AuthRequired(AppError):
    """Kimlik yok ya da geçersiz. API 401 döner; panel giriş sayfasına gider (frontend/src/api.ts)."""
    code = "UNAUTHORIZED"
    status = 401


class TenantRequired(AuthRequired):
    """Oturum var ama şirket seçilmemiş (birden fazla üyelik). Panel şirket seçimine gider."""
    code = "TENANT_REQUIRED"


class InvalidInputError(AppError):
    """Dış kaynaktan (herkese açık form) gelen alan geçersiz. Mesaj alanı söyler, kayıt varlığı hakkında bilgi vermez."""
    code = "INVALID_INPUT"
    status = 422


class TooManyRequestsError(AppError):
    code = "RATE_LIMITED"
    status = 429


class ServiceUnavailableError(AppError):
    """Geçici olarak verilemiyor (ör. demo sınırı dolu, demo şablonu yok)."""
    code = "UNAVAILABLE"
    status = 503
