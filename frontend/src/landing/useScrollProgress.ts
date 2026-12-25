import { useEffect, useRef } from 'react'

// Yapışkan (sticky) bölümün kaydırma ilerlemesi: 0 = bölümün üstü ekranın üstünde, 1 = altı ekranın altında.
// Kaydırma başına en fazla bir hesap (requestAnimationFrame). Değer CSSOM ile yazılır (CSP: satır içi stil yok).
export function useScrollProgress<T extends HTMLElement>(onProgress: (p: number, el: T) => void) {
  const ref = useRef<T>(null)
  const cb = useRef(onProgress)
  useEffect(() => { cb.current = onProgress })
  useEffect(() => {
    const el = ref.current
    if (!el) return
    let frame = 0
    const update = () => {
      frame = 0
      const r = el.getBoundingClientRect()
      const total = r.height - window.innerHeight
      cb.current(total > 0 ? Math.min(1, Math.max(0, -r.top / total)) : 0, el)
    }
    const schedule = () => { if (!frame) frame = requestAnimationFrame(update) }
    update()
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    return () => {
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
      cancelAnimationFrame(frame)
    }
  }, [])
  return ref
}
