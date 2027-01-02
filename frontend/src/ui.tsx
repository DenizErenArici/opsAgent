// Ortak parçalar (shadcn deseni: kod bizde, varyantlar cva ile). Renk sadece anlam taşır.
import { AlertDialog } from '@base-ui/react/alert-dialog'
import { Dialog } from '@base-ui/react/dialog'
import { Menu } from '@base-ui/react/menu'
import type { UseQueryResult } from '@tanstack/react-query'
import { cva, type VariantProps } from 'class-variance-authority'
import { clsx, type ClassValue } from 'clsx'
import { AlertCircle, ArrowRight, Inbox, LoaderCircle, MoreHorizontal, X } from 'lucide-react'
import { useEffect, useRef, useState, type ComponentProps, type ComponentType, type ButtonHTMLAttributes, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { twMerge } from 'tailwind-merge'

export const cn = (...v: ClassValue[]) => twMerge(clsx(v))

const button = cva(
  'inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-lg px-4 text-sm font-medium whitespace-nowrap transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4',
  {
    variants: {
      variant: {
        primary: 'bg-accent text-white hover:bg-accent-hover',
        secondary: 'border border-line-strong bg-card text-ink hover:bg-raised',
        ghost: 'text-ink-2 hover:bg-raised hover:text-ink',
        danger: 'border border-line-strong bg-card text-bad hover:bg-bad-soft',
        solid: 'bg-bad text-white hover:opacity-90 dark:text-page',
      },
      size: { md: '', sm: 'h-8 px-3 text-[13px]' },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
)

export function Button({ variant, size, className, type = 'button', ...props }:
  ComponentProps<'button'> & VariantProps<typeof button>) {
  return <button type={type} className={cn(button({ variant, size }), className)} {...props} />
}

interface Confirm {
  title: string; description: ReactNode; confirmLabel: string; dismissLabel?: string; noteLabel?: string
  onConfirm: (note: string) => void; tone?: 'default' | 'danger'
}

/**
 * Geri alınamayan ya da dışarıyı etkileyen işlem için panel içi onay penceresi (tarayıcının confirm'ü yerine).
 * Pencerede başlık, sonucu anlatan açıklama, Vazgeç + onay. Odak pencerede kalır, Esc ve Vazgeç kapatır
 * (Base UI AlertDialog: dışarı tıklamak kapatmaz). tone="danger": silme gibi işlemler.
 * Hesap silme gibi ileride gelecek işlemler de bunu kullanır.
 * noteLabel: isteğe bağlı gerekçe alanı; yazılan metin onConfirm'e gelir.
 */
function ConfirmPopup({ title, description, confirmLabel, dismissLabel, noteLabel, onConfirm, tone = 'default' }: Confirm) {
  const { t } = useTranslation()
  const note = useRef<HTMLInputElement>(null)
  return (
    <AlertDialog.Portal>
      <AlertDialog.Backdrop className="fixed inset-0 z-40 bg-black/30 transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0" />
      <AlertDialog.Popup className="fixed top-1/2 left-1/2 z-50 w-[min(440px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 rounded-xl border border-line bg-card p-6 shadow-[0_12px_32px_rgba(0,0,0,0.16)] outline-none transition-[scale,opacity] duration-150 ease-out data-ending-style:scale-[0.98] data-ending-style:opacity-0 data-starting-style:scale-[0.98] data-starting-style:opacity-0">
        <AlertDialog.Title className="text-base font-semibold text-ink">{title}</AlertDialog.Title>
        <AlertDialog.Description className="mt-2 text-[13px] leading-5 text-ink-2">{description}</AlertDialog.Description>
        {noteLabel && <input ref={note} aria-label={noteLabel} placeholder={noteLabel} maxLength={1000} className="control mt-4 w-full" />}
        <div className="mt-6 flex justify-end gap-2">
          <AlertDialog.Close render={<Button />}>{dismissLabel ?? t('common.cancel')}</AlertDialog.Close>
          <AlertDialog.Close render={<Button variant={tone === 'danger' ? 'solid' : 'primary'} />} onClick={() => onConfirm(note.current?.value.trim() ?? '')}>
            {confirmLabel}
          </AlertDialog.Close>
        </div>
      </AlertDialog.Popup>
    </AlertDialog.Portal>
  )
}

/** Onay penceresini açan düğme. */
export function ConfirmButton({ title, description, confirmLabel, dismissLabel, noteLabel, onConfirm, tone, children, ...trigger }:
  Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'title'> & VariantProps<typeof button> & Confirm) {
  return (
    <AlertDialog.Root>
      <AlertDialog.Trigger render={<Button {...trigger} />}>{children}</AlertDialog.Trigger>
      <ConfirmPopup {...{ title, description, confirmLabel, dismissLabel, noteLabel, onConfirm, tone }} />
    </AlertDialog.Root>
  )
}

export const menuPopup = 'min-w-48 origin-[var(--transform-origin)] rounded-xl border border-line bg-card p-1 shadow-[0_8px_24px_rgba(0,0,0,0.1)] outline-none transition-[scale,opacity] duration-150 ease-out data-ending-style:scale-[0.98] data-ending-style:opacity-0 data-starting-style:scale-[0.98] data-starting-style:opacity-0'
export const menuItem = 'flex h-9 cursor-default items-center gap-2.5 rounded-md px-2.5 text-sm text-ink-2 outline-none select-none data-disabled:opacity-50 data-highlighted:bg-raised data-highlighted:text-ink [&_svg]:size-4 [&_svg]:text-ink-3'

export interface MoreItem { label: string; icon: ComponentType<{ strokeWidth?: number }>; onSelect?: () => void; confirm?: Confirm; disabled?: boolean }

/** Satırın seyrek kullanılan işlemleri ("…"). confirm varsa önce onay penceresi açılır; tehlikeli olan çizgiyle ayrılır. */
export function MoreMenu({ label, items, size }: { label: string; items: MoreItem[]; size?: 'sm' | 'md' }) {
  const [ask, setAsk] = useState<Confirm | null>(null)
  const [open, setOpen] = useState(false)
  if (items.length === 0) return null
  return (
    <>
      <Menu.Root>
        <Menu.Trigger render={<Button variant="ghost" size={size} className={size === 'sm' ? 'w-8 px-0' : 'w-9 px-0'} aria-label={label} title={label} />}>
          <MoreHorizontal strokeWidth={1.5} />
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Positioner align="end" sideOffset={4} className="z-30 outline-none">
            <Menu.Popup className={menuPopup}>
              {items.map(({ label: text, icon: Icon, onSelect, confirm, disabled }) => {
                const danger = confirm?.tone === 'danger'
                return [
                  danger && items.length > 1 && <Menu.Separator key={`${text}-`} className="my-1 h-px bg-line" />,
                  <Menu.Item key={text} disabled={disabled} className={cn(menuItem, danger && 'text-bad data-highlighted:bg-bad-soft data-highlighted:text-bad [&_svg]:text-bad')}
                    onClick={() => { if (confirm) { setAsk(confirm); setOpen(true) } else onSelect?.() }}>
                    <Icon strokeWidth={1.5} />{text}
                  </Menu.Item>,
                ]
              })}
            </Menu.Popup>
          </Menu.Positioner>
        </Menu.Portal>
      </Menu.Root>
      <AlertDialog.Root open={open} onOpenChange={setOpen}>{ask && <ConfirmPopup {...ask} />}</AlertDialog.Root>
    </>
  )
}

/** Ekleme ve düzenleme formu: sayfanın üstüne sağdan açılan panel. Liste yerinde kalır. Açıkken bağlanır: her açılışta alanlar baştan. */
export function SidePanel({ title, hint, submitLabel, busy, error, onSubmit, onClose, children }:
  { title: string; hint?: ReactNode; submitLabel: string; busy?: boolean; error?: unknown; onSubmit: (e: FormEvent<HTMLFormElement>) => void; onClose: () => void; children: ReactNode }) {
  const { t } = useTranslation()
  return (
    <Dialog.Root defaultOpen onOpenChange={(open) => { if (!open) onClose() }}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/30 transition-opacity duration-200 data-starting-style:opacity-0" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 w-[min(460px,100vw)] border-l border-line bg-card shadow-[-12px_0_32px_rgba(0,0,0,0.12)] outline-none transition-transform duration-200 ease-out data-starting-style:translate-x-full">
          <form className="flex h-full flex-col" onSubmit={(e) => { e.preventDefault(); onSubmit(e) }}>
            <header className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
              <div>
                <Dialog.Title className="text-base leading-7 font-semibold text-ink">{title}</Dialog.Title>
                {hint && <Dialog.Description className="mt-0.5 text-[13px] leading-5 text-ink-3">{hint}</Dialog.Description>}
              </div>
              <Dialog.Close aria-label={t('common.close')} className="grid size-8 shrink-0 place-items-center rounded-lg text-ink-3 hover:bg-raised hover:text-ink"><X className="size-4" strokeWidth={1.5} /></Dialog.Close>
            </header>
            <div className="flex flex-1 flex-col gap-5 overflow-y-auto px-6 py-5">{children}<ErrorText error={error} /></div>
            <footer className="flex justify-end gap-2 border-t border-line px-6 py-4">
              <Dialog.Close render={<Button />}>{t('common.cancel')}</Dialog.Close>
              <Button type="submit" variant="primary" disabled={busy}>{submitLabel}</Button>
            </footer>
          </form>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/** Bir daha gösterilmeyecek gizli değer (imza sırrı, token): amber çerçeve, seçilebilir metin, Kopyala. */
export function SecretBox({ title, hint, value, className }: { title: string; hint: string; value: string; className?: string }) {
  return (
    <div role="status" className={cn('rounded-xl border border-wait/40 bg-wait-soft px-5 py-4', className)}>
      <p className="text-sm font-medium text-ink">{title}</p>
      <p className="mt-0.5 text-[13px] text-wait">{hint}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <code className="min-w-0 flex-1 rounded-lg border border-line bg-card px-3 py-2 font-mono text-[13px] break-all text-ink select-all">{value}</code>
        <CopyButton value={value} />
      </div>
    </div>
  )
}

export function CopyButton({ value, variant, size }: { value: string } & VariantProps<typeof button>) {
  const { t } = useTranslation()
  const [copied, setCopied] = useState(false)
  useEffect(() => { if (!copied) return; const id = setTimeout(() => setCopied(false), 2000); return () => clearTimeout(id) }, [copied])
  return (
    <Button variant={variant} size={size} onClick={() => { void navigator.clipboard?.writeText(value); setCopied(true) }}>
      {t(copied ? 'common.copied' : 'common.copy')}
    </Button>
  )
}

/** Birkaç seçenekten biri: süzgeç ve ayar. */
export function Segmented<T extends string>({ label, value, options, onChange }:
  { label: string; value: T; options: { value: T; label: string; count?: number }[]; onChange: (v: T) => void }) {
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full gap-0.5 overflow-x-auto rounded-lg bg-raised p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}
          className={cn('inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md px-3 text-[13px] transition-colors duration-150',
            o.value === value ? 'bg-card font-medium text-ink shadow-[0_1px_2px_rgba(0,0,0,0.08)] ring-1 ring-line' : 'text-ink-2 hover:text-ink')}>
          {o.label}{o.count !== undefined && <Mono>{o.count}</Mono>}
        </button>
      ))}
    </div>
  )
}

/** Aç/kapat: tarayıcının kendi onay kutusu, görünüşü CSS'te (.switch). */
export function Switch({ label, hideLabel, className, ...props }: { label: string; hideLabel?: boolean } & ComponentProps<'input'>) {
  return (
    <label className={cn('inline-flex items-center gap-2.5 text-[13px] text-ink', className)}>
      <input type="checkbox" role="switch" className="switch" aria-label={hideLabel ? label : undefined} {...props} />
      {!hideLabel && label}
    </label>
  )
}

/** Sayfanın işleyişi tek bakışta: numaralı adımlar. */
export function Flow({ steps }: { steps: { title: string; text?: string }[] }) {
  return (
    <ol className="mb-6 grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-flow-col sm:auto-cols-fr">
      {steps.map((s, i) => (
        <li key={s.title} className="flex gap-3 bg-card px-4 py-3.5">
          <span aria-hidden className="mt-px grid size-5 shrink-0 place-items-center rounded-full bg-raised font-mono text-[11px] text-ink-2">{i + 1}</span>
          <div className="min-w-0">
            <p className="text-[13px] font-medium text-ink">{s.title}</p>
            {s.text && <p className="mt-0.5 text-xs leading-4 text-ink-3">{s.text}</p>}
          </div>
        </li>
      ))}
    </ol>
  )
}

/** İşlem bitti, devamı başka sayfada: ne olduğunu söyler ve oraya götürür. waiting: orada bir karar bekliyor. */
export function NextStep({ to, state, label, waiting, className, children }:
  { to: string; state?: unknown; label: string; waiting?: boolean; className?: string; children: ReactNode }) {
  return (
    <div role="status" className={cn('flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-card px-5 py-3 text-[13px] shadow-[inset_3px_0_0_var(--color-ok)]', waiting && 'shadow-[inset_3px_0_0_var(--color-wait)]', className)}>
      <p>{children}</p>
      <Link to={to} state={state} className="inline-flex items-center gap-1 font-medium text-accent-ink hover:underline">
        {label}<ArrowRight aria-hidden className="size-4" strokeWidth={1.5} />
      </Link>
    </div>
  )
}

// Durum: nokta + metin, rengi sonucu söyler. chip: aynı renk zeminli etiket (başlıkta, listede öne çıkması gereken durum).
type Tone = 'accent' | 'wait' | 'ok' | 'bad' | 'mute'
const TONE: Record<string, Tone> = {
  OPEN: 'accent', IN_PROGRESS: 'accent', RUNNING: 'accent',
  WAITING_APPROVAL: 'wait', PENDING: 'wait', UNKNOWN: 'wait', DRAFT: 'wait', DRAFTED: 'wait', MEDIUM: 'wait', LIMIT: 'wait', FLAKY: 'wait',
  RESOLVED: 'ok', DONE: 'ok', DELIVERED: 'ok', APPROVED: 'ok', EXECUTED: 'ok', PUBLISHED: 'ok', REPLY: 'ok', OK: 'ok', ON: 'ok', PASS: 'ok',
  FAILED: 'bad', REJECTED: 'bad', HIGH: 'bad', FAIL: 'bad',
}
const DOT: Record<Tone, string> = { accent: 'bg-accent', wait: 'bg-wait', ok: 'bg-ok', bad: 'bg-bad', mute: 'bg-ink-3' }
const CHIP: Record<Tone, string> = { accent: 'bg-accent-soft text-accent-ink', wait: 'bg-wait-soft text-wait', ok: 'bg-ok-soft text-ok', bad: 'bg-bad-soft text-bad', mute: 'bg-raised text-ink-2' }
const WORD: Record<Tone, string> = { accent: 'text-ink', wait: 'text-wait', ok: 'text-ok', bad: 'text-bad', mute: 'text-ink-2' }

export function Badge({ value, group = 'status', chip }: { value: string; group?: string; chip?: boolean }) {
  const { t } = useTranslation()
  const tone = TONE[value] ?? 'mute'
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap', chip ? ['h-6 rounded-md px-2 text-xs font-medium', CHIP[tone]] : WORD[tone])}>
      <span aria-hidden className={cn('size-1.5 shrink-0 rounded-full', DOT[tone], value === 'RUNNING' && 'pulse')} />
      {t(`${group}.${value}`, value)}
    </span>
  )
}

/** Küçük nötr etiket: kaynak, tür, adres. */
export function Tag({ children, mono, className }: { children: ReactNode; mono?: boolean; className?: string }) {
  return <span className={cn('inline-flex min-h-6 items-center gap-1.5 rounded-md border border-line bg-raised/60 px-2 text-xs text-ink-2', mono && 'font-mono break-all', className)}>{children}</span>
}

/** tour: tanıtım turunun adım adı (components/Tour.tsx). */
export function Card({ title, actions, className, tour, children }:
  { title?: ReactNode; actions?: ReactNode; className?: string; tour?: string; children: ReactNode }) {
  return (
    <section data-tour={tour} className={cn('rounded-xl border border-line bg-card shadow-[0_1px_2px_rgba(0,0,0,0.04)]', className)}>
      {title && (
        <header className="flex min-h-12 flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-line px-5 py-2">
          <h2 className="text-sm font-semibold">{title}</h2>
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export function PageHeader({ title, meta, actions, back }:
  { title: ReactNode; meta?: ReactNode; actions?: ReactNode; back?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div data-tour="page" className="min-w-0">
        {back && <div className="mb-2 text-[13px]">{back}</div>}
        <h1 className="text-[26px] leading-9 font-semibold tracking-[-0.015em]">{title}</h1>
        {meta && <div className="mt-1.5 flex max-w-3xl flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink-3">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[13px] font-medium text-ink">{label}</span>
      {children}
      {hint && <span className="text-xs text-ink-3">{hint}</span>}
    </label>
  )
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn('font-mono text-xs text-ink-3 tabular', className)}>{children}</span>
}

const DATE = new Intl.DateTimeFormat('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })

export function when(iso: string | null | undefined): string {
  return iso ? DATE.format(new Date(iso)) : '—'
}

const REL = new Intl.RelativeTimeFormat('tr-TR', { numeric: 'auto', style: 'short' })
/** Ne kadar önce: "3 sa. önce". */
export function age(iso: string) {
  const min = (Date.now() - new Date(iso).getTime()) / 60_000
  if (min < 60) return REL.format(-Math.max(1, Math.round(min)), 'minute')
  if (min < 60 * 48) return REL.format(-Math.round(min / 60), 'hour')
  return REL.format(-Math.round(min / 1440), 'day')
}

export function Empty({ children, title, icon: Icon = Inbox, action }:
  { children?: ReactNode; title?: string; icon?: ComponentType<{ className?: string; strokeWidth?: number }>; action?: ReactNode }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <span className="grid size-10 place-items-center rounded-xl border border-line bg-raised text-ink-3"><Icon className="size-5" strokeWidth={1.5} /></span>
      {title && <p className="mt-4 text-sm font-medium text-ink">{title}</p>}
      <p className={cn('max-w-md text-[13px] leading-5 text-ink-3', title ? 'mt-1' : 'mt-3')}>{children ?? t('common.none')}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function Spinner({ label }: { label: string }) {
  return (
    <span role="status" className="inline-flex items-center gap-2 text-[13px] text-ink-2">
      <LoaderCircle className="spin size-4 text-accent" strokeWidth={1.5} />{label}
    </span>
  )
}

export function Loader<T>({ q, children }: { q: UseQueryResult<T>; children: (data: T) => ReactNode }) {
  const { t } = useTranslation()
  if (q.isPending) return <Skeleton />
  if (q.isError) return (
    <div role="alert" className="flex flex-col items-center px-6 py-12 text-center">
      <AlertCircle className="size-5 text-bad" strokeWidth={1.5} />
      <p className="mt-3 text-sm font-medium text-ink">{t('common.loadFailed')}</p>
      <p className="mt-1 text-[13px] text-ink-3">{q.error.message}</p>
      <Button size="sm" className="mt-4" onClick={() => void q.refetch()}>{t('common.retry')}</Button>
    </div>
  )
  return <>{children(q.data)}</>
}

export function Skeleton() {
  const { t } = useTranslation()
  return (
    <div role="status" aria-label={t('common.loading')} className="flex flex-col gap-4 p-5">
      {['w-1/3', 'w-full', 'w-5/6', 'w-2/3'].map((w) => <div key={w} className={cn('pulse h-3.5 rounded bg-raised', w)} />)}
    </div>
  )
}

export function ErrorText({ error, prefix }: { error: unknown; prefix?: string }) {
  if (!error) return null
  return (
    <p role="alert" className="mt-3 flex items-start gap-2 rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">
      <AlertCircle className="mt-0.5 size-4 shrink-0" strokeWidth={1.5} />
      <span>{prefix && `${prefix}: `}{(error as Error).message}</span>
    </p>
  )
}

/** Kutunun gerçek genişliği: grafik o genişlikte çizilir, viewBox büyütüp küçültmez (yazılar hep 11px). */
export function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return [ref, w] as const
}
