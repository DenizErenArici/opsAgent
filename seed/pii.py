"""Uydurma kişisel veri (case §12.3). Hiçbiri gerçek bir kişiye ait değil.

Gerçekçi biçimde olmaları önemli: maskeleme kodu bu değerleri yakalayabildiğini
gerçeğe benzeyen girdiyle kanıtlamalı.
"""
import random

# Sağlama algoritması tek yerde: maskeleme de aynısını kullanıyor.
from app.agent.masking import _tc_check_digits, is_valid_tc  # noqa: F401


def fake_tc(rng: random.Random) -> str:
    first9 = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
    return "".join(map(str, first9 + _tc_check_digits(first9)))


def fake_iban(rng: random.Random) -> str:
    # "TR00": kontrol hanesi 00 olan IBAN geçersizdir, yani gerçek bir hesaba denk gelemez.
    digits = "".join(str(rng.randint(0, 9)) for _ in range(22))
    raw = "TR00" + digits
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def fake_phone(rng: random.Random) -> str:
    return (f"05{rng.randint(30, 59)} {rng.randint(100, 999)} "
            f"{rng.randint(10, 99)} {rng.randint(10, 99)}")
