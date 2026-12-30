"""Dosya yolları: istekten gelen metin dosya sistemine hiç sorulmaz (DECISIONS #71)."""
import ntpath
import os

import pytest

from app.web import spa


@pytest.mark.parametrize("path", ["%5C%5Cevil.invalid%5Cshare%5Cx", "//evil.invalid/share/x", "C:/evil/x",
                                  "..%5C..%5Cevil", "%2E%2E/%2E%2E/evil"])
def test_requested_path_never_reaches_the_file_system(anon_client, monkeypatch, path):
    # Windows'ta \\sunucu\paylasim yolunu sormak bile o sunucuya bağlanır (NTLM özeti sızar).
    asked = []

    def spy(module, name):
        real = getattr(module, name)

        def wrapped(p, *a, **k):
            if not isinstance(p, int) and "evil" in os.fspath(p):
                asked.append(p)
                raise FileNotFoundError(p)
            return real(p, *a, **k)
        monkeypatch.setattr(module, name, wrapped)

    for module, name in ((os, "stat"), (os, "lstat"), (os.path, "realpath"), (ntpath, "realpath")):
        spy(module, name)
    try:
        anon_client.get(f"/app/{path}")
    except FileNotFoundError:
        pass
    assert asked == []


def test_root_files_are_served_and_others_fall_back_to_index(anon_client, monkeypatch, tmp_path):
    for name in ("index.html", "favicon.svg"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    monkeypatch.setattr(spa, "DIST", tmp_path)
    assert anon_client.get("/app/favicon.svg").text == "favicon.svg"
    assert anon_client.get("/app/tickets/5").text == "index.html"
