// Gövde çizilmeden önce temayı uygular (src/theme.ts ile aynı kural). Ayrı dosya: CSP satır içi script'e izin vermez.
(function () {
  var m = matchMedia('(prefers-color-scheme: dark)')
  function apply() {
    var t = localStorage.getItem('theme')
    document.documentElement.dataset.theme = t === 'dark' || (t !== 'light' && m.matches) ? 'dark' : 'light'
  }
  apply()
  m.addEventListener('change', apply)
})()
