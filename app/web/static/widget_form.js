// Widget sayfaları (iframe içinde, bizim kökenimizde). Satır içi script yok (CSP 'self').
(() => {
  const color = document.body.dataset.color;
  if (/^#[0-9a-fA-F]{6}$/.test(color || "")) document.documentElement.style.setProperty("--accent", color);

  const close = document.getElementById("close");
  if (close && window.parent !== window) {
    close.hidden = false;
    // Mesaj veri taşımaz; hedef kiracının sitesi (kökeni burada bilinmiyor), widget.js kökeni doğrular.
    close.addEventListener("click", () => window.parent.postMessage("opsagent:close", "*"));
  }

  // Makale önerisi: yazmayı 600 ms bekleyip sorar; arama kutusu boşsa form konusu sorgu olur.
  const search = document.getElementById("suggest-q");
  const subject = document.getElementById("subject");
  if (search) {
    const box = document.getElementById("suggest");
    const list = document.getElementById("suggest-list");
    let timer = null;
    let last = "";
    const run = async () => {
      const q = (search.value.trim() || (subject ? subject.value.trim() : "")).slice(0, 200);
      if (q === last) return;
      last = q;
      if (q.length < 3) { box.hidden = true; return; }
      try {
        const response = await fetch(`${search.dataset.url}?q=${encodeURIComponent(q)}`);
        const items = response.ok ? (await response.json()).data : [];
        list.replaceChildren(...items.map((item) => {
          const li = document.createElement("li");
          const a = document.createElement("a");
          a.href = item.url;  // sunucu üretir: /w/<anahtar>/a/<slug>
          a.textContent = item.title;
          li.appendChild(a);
          return li;
        }));
        box.hidden = items.length === 0;
      } catch {
        box.hidden = true;
      }
    };
    const later = () => { clearTimeout(timer); timer = setTimeout(run, 600); };
    search.addEventListener("input", later);
    if (subject) subject.addEventListener("input", later);
  }

  const form = document.getElementById("ticket-form");
  if (!form) return;
  const status = document.getElementById("form-status");
  const done = document.getElementById("done");
  document.getElementById("again").addEventListener("click", () => {
    form.reset();  // gizli zaman damgası sayfadaki ilk değerine döner: yeni gönderim de geçerli
    done.hidden = true;
    form.hidden = false;
    form.elements.email.focus();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    status.textContent = "";
    try {
      const response = await fetch(form.action, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(new FormData(form).entries())),
      });
      const json = await response.json();
      if (response.ok) {
        form.hidden = true;
        document.getElementById("done-email").textContent = form.elements.email.value;
        done.hidden = false;
      } else {
        status.textContent = (json.error && json.error.message) || form.dataset.error;
      }
    } catch {
      status.textContent = form.dataset.error;
    }
    button.disabled = false;
  });
})();
