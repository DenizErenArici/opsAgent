import { useEffect } from 'react'

// .reveal öğeleri ekrana girince data-in alır (CSS kayarak belirtir); bir kez, sonra izlenmez.
// IntersectionObserver yoksa (eski tarayıcı, test ortamı) hepsi hemen görünür.
export function useReveal() {
  useEffect(() => {
    const items = document.querySelectorAll<HTMLElement>('.reveal:not([data-in])')
    if (!('IntersectionObserver' in window)) {
      items.forEach((el) => el.setAttribute('data-in', ''))
      return
    }
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) { e.target.setAttribute('data-in', ''); io.unobserve(e.target) }
      }
    }, { rootMargin: '0px 0px -10% 0px' })
    items.forEach((el) => io.observe(el))
    return () => io.disconnect()
  }, [])
}
