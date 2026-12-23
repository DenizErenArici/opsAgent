// Giriş ekranları için ilerleyici iyileştirme: JS yoksa sayfa tek kod alanıyla aynen çalışır.
// 1) input[data-otp]: altı kutuya bölünür; asıl alan gizli kalır ve form onu gönderir.
// 2) button[data-cooldown]: "kodu yeniden gönder" N saniye pasif (asıl sınır sunucuda).
document.addEventListener('DOMContentLoaded', () => {
  const real = document.querySelector('input[data-otp]')
  if (real) {
    const form = real.form
    const box = document.createElement('div')
    box.className = 'otp'
    const inputs = []
    for (let i = 0; i < 6; i++) {
      if (i === 3) { const g = document.createElement('span'); g.className = 'gap'; box.append(g) }
      const b = document.createElement('input')
      b.inputMode = 'numeric'
      b.autocomplete = i === 0 ? 'one-time-code' : 'off'
      b.setAttribute('aria-label', `${i + 1}. hane`)
      inputs.push(b)
      box.append(b)
    }
    real.type = 'hidden'
    real.removeAttribute('pattern')
    real.after(box)
    document.querySelector('label[for="code"]')?.setAttribute('for', '')
    const sync = () => {
      real.value = inputs.map((b) => b.value).join('')
      inputs.forEach((b) => b.classList.toggle('filled', !!b.value))
    }
    const fill = (start, digits) => {
      digits.split('').forEach((d, k) => { if (inputs[start + k]) inputs[start + k].value = d })
      sync()
      inputs[Math.min(start + digits.length, 5)].focus()
      if (real.value.length === 6) form.requestSubmit()
    }
    inputs.forEach((b, i) => {
      b.addEventListener('input', () => {
        const digits = b.value.replace(/\D/g, '')
        b.value = ''
        if (digits) fill(digits.length === 6 ? 0 : i, digits.slice(0, 6 - i)); else sync()
      })
      b.addEventListener('keydown', (e) => {
        if (e.key === 'Backspace' && !b.value && i > 0) { inputs[i - 1].value = ''; inputs[i - 1].focus(); sync(); e.preventDefault() }
        if (e.key === 'ArrowLeft' && i > 0) inputs[i - 1].focus()
        if (e.key === 'ArrowRight' && i < 5) inputs[i + 1].focus()
      })
      b.addEventListener('paste', (e) => {
        const digits = (e.clipboardData?.getData('text') ?? '').replace(/\D/g, '').slice(0, 6)
        if (digits) { e.preventDefault(); fill(digits.length === 6 ? 0 : i, digits) }
      })
      b.addEventListener('focus', () => b.select())
    })
    form.addEventListener('submit', (e) => { sync(); if (real.value.length !== 6) { e.preventDefault(); inputs[real.value.length].focus() } })
    inputs[0].focus()
  }

  const resend = document.querySelector('button[data-cooldown]')
  if (resend) {
    const label = resend.textContent
    let left = Number(resend.dataset.cooldown)
    const tick = () => {
      resend.disabled = left > 0
      resend.textContent = left > 0 ? `Yeni kod ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} sonra` : label
      if (left-- > 0) setTimeout(tick, 1000)
    }
    tick()
  }
})
