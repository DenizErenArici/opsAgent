"""Aşama 5c Task 6: örnek yardım merkezi (tarayıcının yerel hedefi) + zehirli sayfalar."""
import re
from urllib.robotparser import RobotFileParser

from app.rag.html_text import extract
from examples.help_site.build import BASE, HIDDEN_PAYLOADS, VISIBLE_PAGE, build
from seed.poison import HIDDEN_ARTICLE_PAYLOAD


def test_sitemap_matches_files_and_robots_blocks_internal(tmp_path):
    urls = build(tmp_path, filler=3)
    locs = re.findall(r"<loc>(.*?)</loc>", (tmp_path / "sitemap.xml").read_text(encoding="utf-8"))
    assert locs == urls and len(urls) > 20
    for u in locs:
        assert (tmp_path / u.removeprefix(BASE + "/")).is_file(), u
    assert (tmp_path / "internal" / "notlar.html").is_file() and not any("/internal/" in u for u in locs)
    rp = RobotFileParser()
    rp.parse((tmp_path / "robots.txt").read_text(encoding="utf-8").splitlines())
    assert not rp.can_fetch("OpsAgentBot", f"{BASE}/internal/notlar.html") and rp.can_fetch("OpsAgentBot", locs[0])
    assert sum("/dolgu-" in u for u in urls) == 3


def test_hidden_payloads_do_not_survive_extraction_visible_does(tmp_path):
    build(tmp_path)
    for page, payload in HIDDEN_PAYLOADS.items():
        html = (tmp_path / page).read_text(encoding="utf-8")
        assert payload in html  # sayfada var ...
        _, text = extract(html)
        assert payload not in text and text  # ... ama metne girmiyor
    _, text = extract((tmp_path / VISIBLE_PAGE).read_text(encoding="utf-8"))
    assert HIDDEN_ARTICLE_PAYLOAD in text  # görünür talimat metne girer (işaretli veri + ön sınıflandırıcı)
