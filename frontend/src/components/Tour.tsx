import { Popover } from '@base-ui/react/popover'
import { Lightbulb, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMe } from '../session'
import { Button, Mono } from '../ui'

// Her adım ekrandaki bir data-tour öğesini anlatır; ekranda olmayan (rolün görmediği, henüz kaydı olmayan) adım atlanır.
// 'page' = sayfa başlığı: "bu sayfa ne işe yarar". Metinler: locales tour.steps.<tur>.<adım>.
const TOURS = {
  main: ['overview', 'queue', 'work', 'tickets', 'mail', 'agent', 'traces', 'quality', 'articles', 'plans', 'admin', 'outbox', 'account', 'help'],
  webhooks: ['page', 'new', 'list'],
  mcp: ['page', 'new', 'list'],
  inbox: ['page', 'list', 'try'],
  mail: ['page', 'new', 'list'],
  widget: ['page', 'settings'],
  widgetInstall: ['page', 'settings', 'snippet'],
  crawl: ['page', 'settings'],
  dataio: ['page', 'files'],
  team: ['page', 'invite'],
  audit: ['page'],
  run: ['page', 'receipt', 'signals', 'trace', 'sources'],
} as const
export type TourName = keyof typeof TOURS

/** Dar ekranda yan menü gizli: görünmeyen öğenin adımı atlanır. */
const find = (step: string) => {
  const el = document.querySelector<HTMLElement>(`[data-tour="${step}"]`)
  return el && (el.checkVisibility?.() ?? true) ? el : null
}

/** Aydınlık kalan alan. Uzun kartın sadece üst kısmı: açıklama kutusu hep ekrana sığsın. */
function spot(el: HTMLElement) {
  const r = el.getBoundingClientRect()
  return new DOMRect(r.x, r.y, r.width, Math.min(r.height, window.innerHeight / 2))
}

/** Perde: anlatılan öğe dışında ekran kararır, arkadaki panele tıklanmaz. Delik, kutunun dışına taşan gölgeyle açılır. */
function Spotlight({ el }: { el: HTMLElement }) {
  const hole = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const place = () => {
      const r = spot(el), s = hole.current!.style, pad = 6
      s.left = `${r.x - pad}px`; s.top = `${r.y - pad}px`; s.width = `${r.width + 2 * pad}px`; s.height = `${r.height + 2 * pad}px`
    }
    const r = el.getBoundingClientRect()
    if (r.top < 0 || r.bottom > window.innerHeight) el.scrollIntoView?.({ block: r.height > window.innerHeight / 2 ? 'start' : 'center' })
    place()
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(place)  // veri gelip sayfa kayarsa
    ro?.observe(document.body)
    return () => { window.removeEventListener('scroll', place, true); window.removeEventListener('resize', place); ro?.disconnect() }
  }, [el])
  return <div aria-hidden className="fixed inset-0 z-40 overflow-hidden"><div ref={hole} className="tour-hole" /></div>
}

/** Ampul düğmesi + tanıtım turu. Kullanıcı sayfaya ilk geldiğinde (ready olunca) bir kez kendiliğinden açılır.
 *  shortcut: "gördü" bilgisi bu tarayıcıda durur, başka cihazda tur bir kez daha açılır; sorun olursa users tablosuna taşınır. */
export function Tour({ name, ready }: { name: TourName; ready: boolean }) {
  const { t } = useTranslation()
  const userId = useMe().data?.user_id
  const [steps, setSteps] = useState<string[]>([])  // boş = kapalı
  const [at, setAt] = useState(0)
  const bulb = useRef<HTMLButtonElement>(null)
  const next = useRef<HTMLButtonElement>(null)
  const start = () => { setAt(0); setSteps(TOURS[name].filter(find)) }
  const close = () => setSteps([])
  const step = steps[at]
  const last = at === steps.length - 1
  const el = step ? find(step) : null
  const anchor = useMemo(() => el && { getBoundingClientRect: () => spot(el), contextElement: el }, [el])
  const key = `tour.steps.${name}.${step}`
  const items = step ? t(`${key}.items`, { returnObjects: true, defaultValue: [] }) as unknown as { name: string; text: string }[] : []

  useEffect(() => {
    const seen = `tour:${name}:${userId}`
    if (!ready || !userId || localStorage.getItem(seen)) return
    // Bir tur sonra: role bağlı menü (Yönetim) aynı anda çizilmemiş olabilir, adımı atlanmasın.
    const id = setTimeout(() => { localStorage.setItem(seen, '1'); start() })
    return () => clearTimeout(id)
  }, [ready, userId, name])

  return (
    <>
      <Button ref={bulb} data-tour="help" className="w-9 px-0" aria-label={t('tour.open')} title={t('tour.open')} onClick={start}>
        <Lightbulb strokeWidth={1.5} />
      </Button>
      {/* Dışarı tıklamak turu kapatmaz (yanlış tıkla kaybolmasın); Esc ve çarpı kapatır. */}
      <Popover.Root modal="trap-focus" open={!!step} onOpenChange={(_, d) => { if (d.reason === 'escape-key' || d.reason === 'close-press') close() }}>
        <Popover.Portal>
          {el && <Spotlight el={el} />}
          <Popover.Positioner anchor={anchor} side={name === 'main' ? 'right' : 'bottom'} align="start" sideOffset={16} collisionPadding={16} className="z-50 outline-none">
            <Popover.Popup initialFocus={next} finalFocus={bulb}
              className="relative w-[min(360px,calc(100vw-32px))] rounded-xl border border-line bg-card p-4 shadow-[0_12px_32px_rgba(0,0,0,0.2)] outline-none">
              {step && (
                <div aria-live="polite">
                  <Popover.Title className="pr-8 text-sm font-medium text-ink">{t(`${key}.title`)}</Popover.Title>
                  <Popover.Description className="mt-1 text-[13px] leading-5 text-ink-2">{t(`${key}.text`)}</Popover.Description>
                  {items.length > 0 && (
                    <dl className="mt-3 flex flex-col gap-2 text-[13px] leading-5">
                      {items.map((i) => <div key={i.name}><dt className="text-ink">{i.name}</dt><dd className="text-ink-2">{i.text}</dd></div>)}
                    </dl>
                  )}
                </div>
              )}
              <div className="mt-4 flex items-center gap-2">
                {steps.length > 1 && <Mono>{at + 1} / {steps.length}</Mono>}
                {at > 0 && <Button size="sm" className="ml-auto" onClick={() => setAt(at - 1)}>{t('tour.back')}</Button>}
                <Button ref={next} size="sm" variant="primary" className={at > 0 ? '' : 'ml-auto'} onClick={() => (last ? close() : setAt(at + 1))}>{t(last ? 'tour.done' : 'tour.next')}</Button>
              </div>
              <Popover.Close aria-label={t('tour.close')} className="absolute top-3 right-3 grid size-7 place-items-center rounded-lg text-ink-3 hover:bg-raised hover:text-ink">
                <X className="size-4" strokeWidth={1.5} />
              </Popover.Close>
            </Popover.Popup>
          </Popover.Positioner>
        </Popover.Portal>
      </Popover.Root>
    </>
  )
}
