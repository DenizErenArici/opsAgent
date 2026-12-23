"""Kabul kapısı: aynı anda en fazla MAX_IN_FLIGHT HTTP isteği uygulamaya girer, gerisi kapıda bekler.

Neden (1c yük testi): get_session bağlantıyı bağımlılıkta alır, uç nokta ayrı bir iş parçacığında
çalışır. Bağlantı tutan istekler iş parçacığı, iş parçacığı tutan istekler bağlantı beklerse kilitlenir
(200 kullanıcıda 30 sn zaman aşımları). İçeridekiler ≤ bağlantı havuzu ve ≤ iş parçacığı havuzu ise
içerideki her istek ikisini de bulur; kapıda bekleyen hiçbir şey tutmaz.
shortcut: süreç içi kapı; kalıcı çözüm async SQLAlchemy (istek iş parçacığı beklemez), planlı iş.
"""
import asyncio

MAX_IN_FLIGHT = 40  # ≤ engine havuzu (10 + 30) ve ≤ anyio iş parçacığı havuzu (40); tests/test_admission.py


class AdmissionGate:
    """Saf ASGI middleware. Bekleme süresi sınırsız: istemci kendi zaman aşımını uygular."""

    def __init__(self, app, limit: int = MAX_IN_FLIGHT):
        self.app, self.limit = app, limit
        self._loop = self._sem = None

    def _semaphore(self) -> asyncio.Semaphore:
        # asyncio nesnesi oluştuğu döngüye bağlıdır; testlerde her TestClient yeni döngü açar.
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._loop, self._sem = loop, asyncio.Semaphore(self.limit)
        return self._sem

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        async with self._semaphore():
            await self.app(scope, receive, send)
