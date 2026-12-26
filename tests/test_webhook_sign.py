"""Standard Webhooks imzası ve türetilmiş sır."""
from app.services.webhooks import secret_for, sign, verify

# Gerçek sır değil: Standard Webhooks ve Svix kütüphanelerinin herkese açık test vektörü
# (libraries/python/tests/test_webhooks.py). Hiçbir hesaba bağlı değil; imza hesabını doğrulamak için.
SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
MSG_ID = "msg_p5jXN8AQM9LWM0D4loKWxJek"
TS = 1614265330
BODY = b'{"test": 2432232314}'


def headers(sig, ts=TS):
    return {"webhook-id": MSG_ID, "webhook-timestamp": str(ts), "webhook-signature": sig}


def test_standard_webhooks_vector():
    assert sign(SECRET, MSG_ID, TS, BODY) == "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE="


def test_secret_stable_and_versioned():
    a = secret_for(1, 7, 1)
    assert a == secret_for(1, 7, 1) and a.startswith("whsec_")
    assert a != secret_for(1, 7, 2) and a != secret_for(2, 7, 1)


def test_verify_accepts_valid_and_multiple_signatures():
    sig = sign(SECRET, MSG_ID, TS, BODY)
    assert verify(SECRET, headers(sig), BODY, now=TS + 10)
    assert verify(SECRET, headers(f"v1,eyJvbGQi {sig}"), BODY, now=TS)  # sır çevirme döneminde iki imza


def test_verify_rejects_old_timestamp():
    assert not verify(SECRET, headers(sign(SECRET, MSG_ID, TS, BODY)), BODY, now=TS + 301)


def test_verify_rejects_tampered_body():
    assert not verify(SECRET, headers(sign(SECRET, MSG_ID, TS, BODY)), b'{"test": 1}', now=TS)
