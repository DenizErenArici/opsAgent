// Ortak parçalar (shadcn deseni: kod bizde, varyantlar cva ile). Renk sadece anlam taşır.
import { AlertDialog } from '@base-ui/react/alert-dialog'
import type { UseQueryResult } from '@tanstack/react-query'
import { cva, type VariantProps } from 'class-variance-authority'
import { clsx, type ClassValue } from 'clsx'
import { AlertCircle, Inbox, LoaderCircle } from 'lucide-react'
import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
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
      },
      size: { md: '', sm: 'h-8 px-3 text-[13px]' },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
)

export function Button({ variant, size, className, type = 'button', ...props }:
  ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof button>) {
  return <button type={type} className={cn(button({ variant, size }), className)} {...props} />
}

/**
 * Geri alınamayan ya da dışarıyı etkileyen işlem için panel içi onay penceresi (tarayıcının confirm'ü yerine).
 * Tetikleyici normal Button; pencerede başlık, sonucu anlatan açıklama, Vazgeç + onay. Odak pencerede kalır,
 * Esc ve Vazgeç kapatır (Base UI AlertDialog: dışarı tıklamak kapatmaz). tone="danger": silme gibi işlemler.
 * Hesap silme gibi ileride gelecek işlemler de bunu kullanır.
 * noteLabel: isteğe bağlı gerekçe alanı; yazılan metin onConfirm'e gelir.
 */
export function ConfirmButton({ title, description, confirmLabel, dismissLabel, noteLabel, onConfirm, tone = 'default', children, ...trigger }:
  Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'title'> & VariantProps<typeof button> & {
    title: string; description: ReactNode; confirmLabel: string; dismissLabel?: string; noteLabel?: string
    onConfirm: (note: string) => void; tone?: 'default' | 'danger'
  }) {
  const { t } = useTranslation()
  const note = useRef<HTMLInputElement>(null)
  return (
    <AlertDialog.Root>
      <AlertDialog.Trigger render={<Button {...trigger} />}>{children}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Backdrop className="fixed inset-0 z-40 bg-ink/25 transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0" />
        <AlertDialog.Popup className="fixed top-1/2 left-1/2 z-50 w-[min(440px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 rounded-xl border border-line bg-card p-5 shadow-[0_12px_32px_rgba(0,0,0,0.12)] outline-none transition-[scale,opacity] duration-150 ease-out data-ending-style:scale-[0.98] data-ending-style:opacity-0 data-starting-style:scale-[0.98] data-starting-style:opacity-0">
          <AlertDialog.Title className="text-[15px] font-medium text-ink">{title}</AlertDialog.Title>
          <AlertDialog.Description className="mt-2 text-[13px] leading-5 text-ink-2">{description}</AlertDialog.Description>
          {noteLabel && <input ref={note} aria-label={noteLabel} placeholder={noteLabel} maxLength={1000} className="control mt-4 w-full" />}
          <div className="mt-5 flex justify-end gap-2">
            <AlertDialog.Close render={<Button size="sm" variant="ghost" />}>{dismissLabel ?? t('common.cancel')}</AlertDialog.Close>
            <AlertDialog.Close render={<Button size="sm" variant={tone === 'danger' ? 'danger' : 'primary'} />} onClick={() => onConfirm(note.current?.value.trim() ?? '')}>
              {confirmLabel}
            </AlertDialog.Close>
          </div>
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}

// Durum: renkli hap değil, nokta + metin. Nokta rengi sonucu söyler.
const TONE: Record<string, string> = {
  OPEN: 'bg-accent', IN_PROGRESS: 'bg-accent', RUNNING: 'bg-accent',
  WAITING: 'bg-ink-3', WAITING_APPROVAL: 'bg-wait', PENDING: 'bg-wait', UNKNOWN: 'bg-wait', DRAFT: 'bg-wait',
  RESOLVED: 'bg-ok', DONE: 'bg-ok', DELIVERED: 'bg-ok', APPROVED: 'bg-ok', EXECUTED: 'bg-ok', PUBLISHED: 'bg-ok', REPLY: 'bg-ok',
  FAILED: 'bg-bad', REJECTED: 'bg-bad', HIGH: 'bg-bad', MEDIUM: 'bg-wait', LOW: 'bg-ink-3',
  CANCELLED: 'bg-ink-3', WITHDRAWN: 'bg-ink-3', UNDONE: 'bg-ink-3',
}

export function Badge({ value, group = 'status' }: { value: string; group?: string }) {
  const { t } = useTranslation()
  return (
    <span className="inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap text-ink-2">
      <span aria-hidden className={cn('size-1.5 rounded-full', TONE[value] ?? 'bg-ink-3', value === 'RUNNING' && 'pulse')} />
      {t(`${group}.${value}`, value)}
    </span>
  )
}

export function Card({ title, actions, className, children }:
  { title?: ReactNode; actions?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <section className={cn('rounded-xl border border-line bg-card shadow-[0_1px_2px_rgba(0,0,0,0.04)]', className)}>
      {title && (
        <header className="flex h-12 items-center justify-between gap-4 border-b border-line px-5">
          <h2 className="text-sm">{title}</h2>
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
      <div className="min-w-0">
        {back && <div className="mb-2 text-[13px]">{back}</div>}
        <h1 className="text-2xl leading-8 tracking-[-0.01em]">{title}</h1>
        {meta && <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink-3">{meta}</div>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[13px] text-ink-2">{label}</span>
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

export function Empty({ children }: { children?: ReactNode }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-12 text-center text-ink-3">
      <Inbox className="size-5" strokeWidth={1.5} />
      <p className="text-[13px]">{children ?? t('common.none')}</p>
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
  if (q.isPending) return <div className="py-12 text-center"><Spinner label={t('common.loading')} /></div>
  if (q.isError) return <ErrorText error={q.error} prefix={t('common.error')} />
  return <>{children(q.data)}</>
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
