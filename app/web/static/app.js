// Panelin tek script dosyası: CSP satır içi script ve onsubmit= izin vermez (script-src 'self').

// HTMX isteği sunucuya ulaşamazsa ya da 5xx dönerse üstte mesaj çıkar.
function showFlash(text) {
  var el = document.getElementById("flash");
  el.textContent = text;
  el.hidden = false;
}
document.addEventListener("htmx:responseError", function () {
  showFlash("Sunucu hatası oluştu. Sayfayı yenileyip tekrar deneyin.");
});
document.addEventListener("htmx:sendError", function () {
  showFlash("Sunucuya ulaşılamadı. Bağlantınızı kontrol edin.");
});

// data-busy-text taşıyan form gönderilince düğme kilitlenir (ajan görevi iki kez başlamasın).
document.addEventListener("submit", function (e) {
  var text = e.target.getAttribute && e.target.getAttribute("data-busy-text");
  var button = text && e.target.querySelector("button");
  if (button) {
    button.disabled = true;
    button.textContent = text;
  }
});
