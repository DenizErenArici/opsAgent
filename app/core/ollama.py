"""Ollama'ya evet/hayır sorusu: ilk cevap token'ının logprob'larından P(yes) / (P(yes) + P(no)).

Reranker (app/rag/reranker.py) ve injection ön sınıflandırıcı (app/agent/injection_guard.py) aynı
yöntemi kullanır: metin üretilmez (tek token), puan olasılıktan gelir, eşik sonradan seçilebilir.
"""
import math

import httpx

from app.core.config import ollama_options


def yes_probability(client: httpx.Client, url: str, model: str, system: str, user: str) -> float:
    r = client.post(f"{url}/api/chat", json={
        "model": model, "stream": False, "think": False,
        "logprobs": True, "top_logprobs": 10,  # yes ve no'nun ikisi de görünsün diye geniş
        "options": ollama_options(num_predict=1, temperature=0),  # tek token: metin üretmiyor
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    r.raise_for_status()
    top = r.json()["logprobs"][0]["top_logprobs"]

    def p(word):  # "yes", "Yes", " yes" aynı cevap
        return sum(math.exp(t["logprob"]) for t in top if t["token"].strip().lower() == word)
    yes, no = p("yes"), p("no")
    return yes / (yes + no) if yes + no else 0.0  # ikisi de yoksa: cevap vermedi, en alta
