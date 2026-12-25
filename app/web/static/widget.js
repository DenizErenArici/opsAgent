// OpsAgent destek widget'ı: kiracının sitesine tek satırla eklenir.
// <script src=".../static/widget.js" data-key="wk_..." data-placement="launcher|inline" data-origin="https://..." defer>
// Form bizim kökenimizdeki iframe'de açılır: kiracı sayfası formdaki veriyi okuyamaz.
(() => {
  const script = document.currentScript;
  if (!script) return;
  const { key, origin } = script.dataset;
  const placement = script.dataset.placement === "inline" ? "inline" : "launcher";
  const color = /^#[0-9a-fA-F]{6}$/.test(script.dataset.color || "") ? script.dataset.color : "#2f5d50";
  if (!key || !/^https?:\/\/[^/]+$/.test(origin || "")) return;

  const frame = document.createElement("iframe");
  frame.src = `${origin}/w/${encodeURIComponent(key)}`;
  frame.title = "Destek";
  Object.assign(frame.style, { border: "0", width: "100%", height: "100%", display: "block" });

  if (placement === "inline") {
    const box = document.createElement("div");
    Object.assign(box.style, { width: "100%", maxWidth: "560px", height: "640px" });
    box.appendChild(frame);
    script.parentNode.insertBefore(box, script);
    return;
  }

  const panel = document.createElement("div");
  Object.assign(panel.style, {
    position: "fixed", right: "20px", bottom: "88px", width: "380px", maxWidth: "calc(100vw - 40px)",
    height: "560px", maxHeight: "calc(100vh - 120px)", borderRadius: "12px", overflow: "hidden",
    boxShadow: "0 8px 24px rgb(0 0 0 / 0.16)", background: "#fff", display: "none", zIndex: "2147483000",
  });
  panel.appendChild(frame);

  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-label", "Destek");
  button.setAttribute("aria-expanded", "false");
  Object.assign(button.style, {
    position: "fixed", right: "20px", bottom: "20px", width: "56px", height: "56px", borderRadius: "28px",
    border: "0", background: color, color: "#fff", cursor: "pointer", zIndex: "2147483000",
    boxShadow: "0 4px 12px rgb(0 0 0 / 0.2)", display: "grid", placeItems: "center",
  });
  // Sabit SVG (sohbet balonu); dışarıdan veri içermez.
  button.innerHTML = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';

  const toggle = (open) => {
    panel.style.display = open ? "block" : "none";
    button.setAttribute("aria-expanded", String(open));
  };
  button.addEventListener("click", () => toggle(panel.style.display === "none"));
  window.addEventListener("message", (event) => {
    if (event.origin === origin && event.data === "opsagent:close") toggle(false);
  });
  document.body.appendChild(panel);
  document.body.appendChild(button);
})();
