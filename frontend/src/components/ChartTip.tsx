import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { cn } from '../ui'

// Grafiklerde gezinme + değer kutusu (kütüphanesiz, elle SVG grafikler için). Fare en yakın öğeyi seçer,
// odakta ok tuşları gezer, Esc kapatır. Kutunun yeri CSS değişkeniyle: satır içi style özniteliği yok (CSP).
// Kullanım: <div className="relative"><svg {...nav.bind} className={cn(..., NAV)} />{nav.i !== null && <ChartTip .../>}</div>

export const NAV = 'touch-pan-y rounded outline-none focus-visible:ring-2 focus-visible:ring-accent/40'

export function useChartNav({ count, start, at, step }: {
  count: number
  /** Odaklanınca seçilecek öğe (ör. son gün, zirve hücre). */
  start: () => number
  /** SVG içindeki oransal konum (0..1) → öğe; null = boş alan, kutu kapanır. */
  at: (fx: number, fy: number) => number | null
  /** Ok tuşu → yeni öğe; verilmezse ←/→ bir öğe geri/ileri. */
  step?: (i: number, key: string) => number
}) {
  const [i, setI] = useState<number | null>(null)
  const clamp = (v: number) => Math.min(count - 1, Math.max(0, v))
  const bind = count === 0 ? {} : {
    tabIndex: 0,
    onPointerMove: (e: PointerEvent<SVGSVGElement>) => {
      const r = e.currentTarget.getBoundingClientRect()
      if (r.width && r.height) setI(at((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height))
    },
    onPointerLeave: () => setI(null),
    onFocus: () => setI((v) => v ?? start()),
    onBlur: () => setI(null),
    onKeyDown: (e: KeyboardEvent<SVGSVGElement>) => {
      if (e.key === 'Escape') return setI(null)
      if (!e.key.startsWith('Arrow')) return
      e.preventDefault()
      setI((v) => {
        const cur = v ?? start()
        return clamp(step ? step(cur, e.key) : cur + (e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0))
      })
    },
  }
  return { i, bind }
}

/** Değer kutusu; x, y grafiğin kabına göre oransal (0..1). Sağ kenara yakınsa sola, alta yakınsa yukarı açılır. */
export function ChartTip({ x, y = 0, title, children }: { x: number; y?: number; title: ReactNode; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    ref.current?.style.setProperty('--tip-x', `${x * 100}%`)
    ref.current?.style.setProperty('--tip-y', `${y * 100}%`)
  }, [x, y])
  return (
    <div ref={ref} role="status" className={cn(
      'pointer-events-none absolute top-[var(--tip-y)] left-[var(--tip-x)] z-10 w-max max-w-72 min-w-40 rounded-lg border border-line bg-card px-3 py-2.5 shadow-[0_8px_24px_rgba(0,0,0,0.10)]',
      x > 0.62 ? '-translate-x-[calc(100%+12px)]' : 'translate-x-3',
      y > 0.55 && '-translate-y-full',
    )}>
      <p className="text-xs text-ink-3">{title}</p>
      <ul className="mt-1.5 flex flex-col gap-1">{children}</ul>
    </div>
  )
}

/** Kutudaki satır: isteğe bağlı renk işareti (seri sınıfı), etiket, değer. strong: toplam gibi ayrılan satır. */
export function TipRow({ swatch, label, value, strong }: { swatch?: string; label: ReactNode; value: ReactNode; strong?: boolean }) {
  return (
    <li className={cn('flex items-center gap-2 text-[13px] text-ink-2', strong && 'mt-0.5 border-t border-line pt-1.5')}>
      {swatch && <svg aria-hidden width="8" height="8" className="shrink-0"><rect width="8" height="8" rx="2" className={swatch} /></svg>}
      <span className="flex-1">{label}</span>
      <span className={cn('font-mono tabular text-ink', strong && 'font-medium')}>{value}</span>
    </li>
  )
}
