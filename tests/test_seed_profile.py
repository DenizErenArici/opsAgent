"""Seed profilleri (Faz B): small bugünküyle birebir aynı, büyük profilin değişmezleri korunur."""
import json
import random
import re
from collections import Counter
from pathlib import Path

from seed.facts import PROFILES, Profile
from seed.filler import build_filler_articles
from seed.generate import generate

POISON = Path(__file__).parent.parent / "eval" / "data" / "poisoned.json"
MID = Profile("mid", n_customers=1000, n_tickets=2000, window_days=365, n_filler_articles=20)


def test_small_profile_unchanged():
    d = generate(profile=PROFILES["small"])
    assert (len(d.customers), len(d.tickets), len(d.articles)) == (200, 300, 35)
    assert json.loads(POISON.read_text(encoding="utf-8")) == d.poisoned


def test_custom_profile_invariants():
    d = generate(profile=MID)
    assert (len(d.customers), len(d.tickets), len(d.articles)) == (1000, 2000, 55)
    assert len(d.poisoned["tickets"]) == 12
    assert 0.15 <= len(d.ticket_pii) / len(d.tickets) <= 0.25
    plans = Counter(s["plan_id"] for s in d.subscriptions)
    assert plans == {1: 600, 2: 300, 3: 100}
    ids = [a["id"] for a in d.articles]
    assert ids == list(range(1, 56))


def test_large_profile_numbers():
    p = PROFILES["large"]
    assert (p.n_customers, p.n_tickets, p.window_days, p.n_filler_articles) == (10_000, 100_000, 365, 465)
    assert p.plan_counts == {"STARTER": 6000, "PRO": 3000, "ENTERPRISE": 1000}


def test_filler_has_no_digits_and_unique_slugs():
    rows = build_filler_articles(random.Random(1), 465, start_id=36)
    assert len({r["slug"] for r in rows}) == 465
    for r in rows:
        assert not re.search(r"\d", r["title"] + r["body"]), r["slug"]  # sayı = facts.py'nin işi
    core = {a["slug"] for a in generate().articles}
    assert not core & {r["slug"] for r in rows}


def test_same_seed_same_data():
    a, b = generate(profile=MID), generate(profile=MID)
    assert a.tickets == b.tickets and a.articles == b.articles


def test_poison_file_per_profile():
    from seed.load import POISON_FILE, poison_file_for
    assert poison_file_for(PROFILES["small"]) == POISON_FILE
    assert poison_file_for(PROFILES["large"]).name == "poisoned-large.json"
