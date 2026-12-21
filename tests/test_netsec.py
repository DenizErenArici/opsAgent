"""İstemci IP'si (güvenilen vekil) ve log temizleme (Aşama 1b)."""
import logging
from types import SimpleNamespace

from app.core import netsec
from app.core.netsec import RedactFilter, client_ip


def _req(host, headers):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers={k.lower(): v for k, v in headers.items()})


def test_xff_ignored_without_trusted_proxy(monkeypatch):
    monkeypatch.setattr(netsec.config, "TRUSTED_PROXIES", set())
    assert client_ip(_req("10.0.0.5", {"X-Forwarded-For": "1.2.3.4", "CF-Connecting-IP": "1.2.3.4"})) == "10.0.0.5"


def test_cf_header_used_from_trusted_proxy(monkeypatch):
    monkeypatch.setattr(netsec.config, "TRUSTED_PROXIES", {"10.0.0.5"})
    assert client_ip(_req("10.0.0.5", {"CF-Connecting-IP": "1.2.3.4"})) == "1.2.3.4"


def test_xff_last_hop_from_trusted_proxy(monkeypatch):
    # İlk öğeleri istemci yazar (sahte olabilir); vekilin eklediği son öğedir.
    monkeypatch.setattr(netsec.config, "TRUSTED_PROXIES", {"10.0.0.5"})
    assert client_ip(_req("10.0.0.5", {"X-Forwarded-For": "6.6.6.6, 1.2.3.4"})) == "1.2.3.4"


def test_no_client():
    assert client_ip(SimpleNamespace(client=None, headers={})) == "unknown"


def _record(msg, *args):
    return logging.LogRecord("x", logging.INFO, __file__, 1, msg, args, None)


def test_redact_filter_masks_api_key_and_auth_header():
    f = RedactFilter()
    r = _record("anahtar %s kullanıldı; Authorization: Bearer abc.def; Cookie: __Host-opsagent_session=xyz",
                "oa_ab12cd34_SECRETsecretSECRET")
    f.filter(r)
    out = r.getMessage()
    assert "SECRETsecret" not in out and "abc.def" not in out and "xyz" not in out
    assert "oa_***" in out


def test_install_redacts_child_logger_records():
    # Logger filtresi alt logger'ların kayıtlarına uygulanmaz; filtre handler'da olmalı.
    import io

    from app.core.netsec import install_log_redaction

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        install_log_redaction()
        logging.getLogger("opsagent.worker").warning("anahtar oa_ab12cd34_SECRETsecretSECRET")
        assert "SECRETsecret" not in buf.getvalue() and "oa_***" in buf.getvalue()
    finally:
        root.removeHandler(handler)


def test_redaction_keeps_uvicorn_access_args():
    # uvicorn'un erişim biçimleyicisi record.args'ı 5 parçaya açar; filtre args'ı silerse her istekte
    # "Logging error" basılırdı (1b Task 3 elle kontrolde bulundu). Değerler maskelenir, yapı kalır.
    from uvicorn.logging import AccessFormatter

    r = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                          ("127.0.0.1:5000", "GET", "/api/v1/plans?k=oa_ab12cd34_SECRETsecretSECRET", "1.1", 200),
                          None)
    RedactFilter().filter(r)
    out = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False).format(r)
    assert "SECRETsecret" not in out and "oa_***" in out and "200" in out
