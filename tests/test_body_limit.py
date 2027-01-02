"""Gövde sınırı (FastAPI max_body_size): giriş yapmamış istek büyük dosya okutamaz; dosyadan makale yolu geniş."""
MB = 1024 * 1024


def test_large_body_is_refused_before_auth(anon_client):
    r = anon_client.post("/api/v1/import/plans", files={"file": ("a.csv", b"x" * (4 * MB))})
    assert r.status_code == 413


def test_streamed_body_without_a_length_is_counted(anon_client):
    r = anon_client.post("/api/v1/agent/runs", content=(b"x" * MB for _ in range(5)),
                         headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_csv_and_article_files_within_their_own_limits_reach_auth(anon_client):
    assert anon_client.post("/api/v1/import/plans", files={"file": ("a.csv", b"x" * 2 * MB)}).status_code == 401
    assert anon_client.post("/api/v1/import/articles", files={"files": ("a.txt", b"x" * 9 * MB)}).status_code == 401
