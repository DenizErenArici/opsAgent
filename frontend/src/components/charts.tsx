import { useEffect, useState, type ReactNode } from 'react'
import { cn } from '../ui'

// Recharts grafiklerinin ortak parçaları (DECISIONS #65). Renkler Tailwind sınıfıyla: Recharts SVG öznitelik
// rengi (#ccc) yazar, sınıf onu ezer; sınıf saran gruba konduğu yerde alt elemanı hedefleyen sınıf kullanılır
// ([&_.recharts-line-curve]:stroke-s1). Satır içi style özniteliği yok (CSP).

/** Seri odağı + lejanttan gizleme. Odakta seri varsa diğerleri 0.2; son görünen seri gizlenmez (boş grafik olmasın). */
export function useSeriesFocus(keys: string[]) {
  const [active, setActive] = useState<string | null>(null)
  const [hidden, setHidden] = useState<Set<string>>(() => new Set())
  const toggle = (k: string) => setHidden((h) => {
    const next = new Set(h)
    if (next.has(k)) next.delete(k)
    else if (keys.filter((x) => !next.has(x)).length > 1) next.add(k)
    return next
  })
  const opacity = (k: string) => (active === null || active === k ? 1 : 0.2)
  return { active, hidden, setActive, toggle, opacity }
}

export type SeriesFocus = ReturnType<typeof useSeriesFocus>

/** Odakta değilse soluklaştıran sınıf (seri grubuna konur). */
export const fadeCls = (focus: SeriesFocus, k: string) => cn('transition-opacity duration-150', focus.opacity(k) < 1 && 'opacity-20')

export function useReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)'
  const get = () => typeof matchMedia === 'function' && matchMedia(query).matches
  const [reduce, setReduce] = useState(get)
  useEffect(() => {
    if (typeof matchMedia !== 'function') return
    const m = matchMedia(query)
    const on = () => setReduce(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return reduce
}

/** Animasyon ayarı: azaltılmış harekette kapalı. */
export const motion = (reduce: boolean) => ({ isAnimationActive: !reduce, animationDuration: 400 })

export function ChartLegend({ items, focus }: { items: { key: string; label: string; swatch: string }[]; focus: SeriesFocus }) {
  return (
    <span className="flex flex-wrap items-center gap-1">
      {items.map((s) => {
        const off = focus.hidden.has(s.key)
        return (
          <button key={s.key} type="button" aria-pressed={!off}
            onMouseEnter={() => focus.setActive(s.key)} onMouseLeave={() => focus.setActive(null)}
            onFocus={() => focus.setActive(s.key)} onBlur={() => focus.setActive(null)}
            onClick={() => focus.toggle(s.key)}
            className={cn('inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-xs text-ink-3 transition-opacity duration-150 hover:bg-raised focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:outline-none',
              (off || focus.opacity(s.key) < 1) && 'opacity-40', off && 'line-through')}>
            <svg aria-hidden width="8" height="8"><rect width="8" height="8" rx="2" className={s.swatch} /></svg>{s.label}
          </button>
        )
      })}
    </span>
  )
}

/** Eksen: çizgi yok, mono + tabular küçük yazı. */
export const AXIS = { tickLine: false, axisLine: false, tick: { className: 'fill-ink-3 font-mono text-[11px] tabular' } } as const
/** Izgara: sadece yatay, sönük. */
export const GRID = { vertical: false, className: '[&_line]:stroke-line' } as const
/** Grafik kabı: yüzey klavyeyle odaklanır (accessibilityLayer), odak halkası sadece klavyede. */
export const SURFACE = 'relative [&_.recharts-surface]:rounded [&_.recharts-surface]:outline-none [&_.recharts-surface:focus-visible]:ring-2 [&_.recharts-surface:focus-visible]:ring-accent/40'
/** İmleç: kesikli dikey çizgi. */
export const CURSOR = { className: 'stroke-ink-3', strokeDasharray: '3 3' }

/** Recharts Tooltip content'i içinde kutu: ChartTip görünümü, konumu Recharts verir. */
export function TipBox({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <div role="status" className="pointer-events-none w-max max-w-72 min-w-40 rounded-lg border border-line bg-card px-3 py-2.5 shadow-[0_8px_24px_rgba(0,0,0,0.10)]">
      <p className="text-xs text-ink-3">{title}</p>
      <ul className="mt-1.5 flex flex-col gap-1">{children}</ul>
    </div>
  )
}
