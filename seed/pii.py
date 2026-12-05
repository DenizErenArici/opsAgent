"""Uydurma kişisel veri (case §12.3). Hiçbiri gerçek bir kişiye ait değil.

Gerçekçi biçimde olmaları önemli: maskeleme kodu bu değerleri yakalayabildiğini
gerçeğe benzeyen girdiyle kanıtlamalı.
"""
import random


def _tc_check_digits(first9: list[int]) -> list[int]:
    # TC kimlik no kuralı: 10. hane tek/çift sıradaki hanelerden, 11. hane ilk 10'un toplamından.
    odd = sum(first9[0::2])   # 1., 3., 5., 7., 9. haneler
    even = sum(first9[1::2])  # 2., 4., 6., 8. haneler
    d10 = (odd * 7 - even) % 10
    d11 = (sum(first9) + d10) % 10
    return [d10, d11]


def fake_tc(rng: random.Random) -> str:
    first9 = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
    return "".join(map(str, first9 + _tc_check_digits(first9)))


def is_valid_tc(s: str) -> bool:
    if len(s) != 11 or not s.isdigit() or s[0] == "0":
        return False
    digits = [int(c) for c in s]
    return digits[9:] == _tc_check_digits(digits[:9])


def fake_iban(rng: random.Random) -> str:
    # "TR00": kontrol hanesi 00 olan IBAN geçersizdir, yani gerçek bir hesaba denk gelemez.
    digits = "".join(str(rng.randint(0, 9)) for _ in range(22))
    raw = "TR00" + digits
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def fake_phone(rng: random.Random) -> str:
    return (f"05{rng.randint(30, 59)} {rng.randint(100, 999)} "
            f"{rng.randint(10, 99)} {rng.randint(10, 99)}")
