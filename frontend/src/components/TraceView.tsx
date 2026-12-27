import { Collapsible } from '@base-ui/react/collapsible'
import { ChevronRight } from 'lucide-react'
import { Fragment, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { RichText, humanize, shortDesc, stripMarkers } from '../text'
import type { ExternalTool, Review, Step } from '../types'
import { Mono, cn } from '../ui'

// Ajan görevinin izi (canlı run ve eval vakası aynı bileşenle): şelale süre çubuğu + açılır adım ayrıntısı.
// Adım verisi güvenilmeyen metin içerir: hepsi metin olarak çizilir (HTML yok), veri işaretleri temizlenir.

const DOT: Record<Step['type'], string> = {
  TOOL_CALL: 'bg-ink-3', APPROVAL_REQUEST: 'bg-wait', FINAL: 'bg-ok', ERROR: 'bg-bad',
}
const BAR: Record<Step['type'], string> = {
  TOOL_CALL: 'fill-accent/70', APPROVAL_REQUEST: 'fill-wait', FINAL: 'fill-ok', ERROR: 'fill-bad',
}
const W = 1000
const MASK = /(\[[A-ZÇĞİÖŞÜ]+_\d+\])/
const num = (n: number | null) => (n === null ? '—' : n.toLocaleString('tr-TR'))

/** Maskeli etiketler ([TEL_1]) rozet olur: modelin gerçek değeri görmediği okunur. */
export function Masked({ text }: { text: string }) {
  const { t } = useTranslation()
  return (
    <>
      {stripMarkers(text).split(MASK).map((part, i) =>
        MASK.test(part)
          ? <span key={i} data-masked title={t('trace.masked')} className="mx-0.5 rounded bg-raised px-1 font-mono text-[11px] text-ink-2">{part.slice(1, -1)}</span>
          : <Fragment key={i}>{part}</Fragment>)}
    </>
  )
}

const show = (v: unknown) => (typeof v === 'string' ? v : JSON.stringify(v))

function args(input: Record<string, unknown> | null) {
  return Object.entries(input ?? {}).map(([k, v]) => `${k}=${typeof v === 'string' ? v.slice(0, 48) : JSON.stringify(v)}`).join(' ')
}

function KeyValues({ data }: { data: Record<string, unknown> }) {
  const entries = Object.entries(data)
  if (entries.length === 0) return <Mono>—</Mono>
  return (
    <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1 text-[13px]">
      {entries.map(([k, v]) => (
        <Fragment key={k}>
          <dt className="font-mono text-xs text-ink-3">{k}</dt>
          <dd className="break-words text-ink-2"><Masked text={show(v).slice(0, 600)} /></dd>
        </Fragment>
      ))}
    </dl>
  )
}

type Result = { ref: string; content?: string; stale?: boolean; suspicion?: { score?: number } }

/** Aracın türüne göre okunur çıktı; bilinmeyen araç anahtar-değer. */
function Output({ s }: { s: Step }) {
  const { t } = useTranslation()
  const out = s.output ?? {}
  if (s.type === 'FINAL') return <div className="text-sm leading-[22px]"><RichText text={String(out.text ?? '')} /></div>
  if (typeof out.error === 'string') return <p className="text-[13px] text-bad"><Masked text={out.error} /></p>
  if (s.tool_name === 'search_docs' && Array.isArray(out.results)) {
    const results = out.results as Result[]
    if (results.length === 0) return <p className="text-[13px] text-ink-3">{t('trace.noResults')}</p>
    return (
      <ol className="flex flex-col gap-2">
        {results.map((r) => (
          <li key={r.ref} data-result className="rounded-lg border border-line px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[13px] text-ink">{r.ref}</span>
              {r.stale && <Mono>{t('trace.stale')}</Mono>}
              {r.suspicion && <Mono className="text-bad">{t('signals.kinds.injection_suspected')} {r.suspicion.score}</Mono>}
            </div>
            {r.content && <p className="mt-1 line-clamp-3 text-[13px] text-ink-2"><Masked text={r.content} /></p>}
          </li>
        ))}
      </ol>
    )
  }
  return <KeyValues data={out} />
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h4 className="mb-1 text-xs text-ink-3">{title}</h4>
      {children}
    </div>
  )
}

function StepItem({ s, last, start, total, ext }: { s: Step; last: boolean; start: number; total: number; ext?: ExternalTool }) {
  const { t } = useTranslation()
  const out = s.output ?? {}
  const rejected = 'rejected' in out
  const review = (out as { review?: Review }).review  // draft_reply adımı: denetleyicinin kararı
  const bad = rejected || s.type === 'ERROR' || typeof out.error === 'string'
  // Dış MCP aracı (<sunucu>__<araç>, DECISIONS #55): okunur ad (açıklamanın başı ya da addan) + sistemin görünen adı.
  // Teknik ad ayrıntıda kalır. Sunucu silinmişse harita yok: ham addan türetilir.
  const [server, external] = s.tool_name?.includes('__') ? s.tool_name.split('__', 2) : [null, null]
  const extTitle = external === null ? null : (ext?.description && shortDesc(ext.description)) || humanize(ext?.tool ?? external)
  const title = s.type === 'FINAL' ? t('run.answer') : extTitle ?? s.tool_name ?? t(`stepType.${s.type}`, s.type)
  const detail = s.type === 'FINAL' ? null
    : rejected ? `${t('run.rejected')}: ${String(out.reason ?? '')}`
      : s.type === 'ERROR' ? String(out.error ?? out.reason ?? t('common.error'))
        : args(s.input)
  return (
    <li className="relative flex gap-3 pb-5 last:pb-0">
      {!last && <span aria-hidden className="absolute top-4 bottom-0 left-[4.5px] w-px bg-line-strong" />}
      <span aria-hidden className={cn('mt-1.5 size-2.5 shrink-0 rounded-full ring-4 ring-card', bad ? DOT.ERROR : DOT[s.type])} />
      <Collapsible.Root className="min-w-0 flex-1">
        <Collapsible.Trigger className="group flex w-full items-start gap-3 rounded-md text-left">
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2">
              <span className={cn('text-[13px]', extTitle === null && 'font-mono', bad ? 'text-bad' : 'text-ink')}>{title}</span>
              {server && <Mono>{t('trace.external')}: {ext?.server ?? server}</Mono>}
              <ChevronRight className="no-print size-3.5 text-ink-3 transition-transform duration-150 group-data-panel-open:rotate-90" strokeWidth={1.5} />
              {review && <Mono className={review.status === 'OBJECTED' ? 'text-bad' : undefined}>{t(`review.${review.status}`)}</Mono>}
            </span>
            {detail && <span className={cn('mt-0.5 block truncate text-[13px]', bad ? 'text-bad' : 'text-ink-3')}>{stripMarkers(detail)}</span>}
          </span>
          {s.input_tokens !== null && <Mono className="hidden shrink-0 pt-0.5 sm:inline">{num(s.input_tokens)} → {num(s.output_tokens)} tok</Mono>}
          <Mono className="w-14 shrink-0 pt-0.5 text-right">{s.latency_ms === null ? '—' : `${(s.latency_ms / 1000).toFixed(1).replace('.', ',')} sn`}</Mono>
        </Collapsible.Trigger>
        {total > 0 && s.latency_ms !== null && (
          // Süre çubuğu: görevin toplam süresi içinde bu adımın yeri. SVG özniteliği, satır içi stil değil (CSP).
          <svg aria-hidden className="mt-2 block h-1.5 w-full" viewBox={`0 0 ${W} 6`} preserveAspectRatio="none">
            <rect width={W} height={6} className="fill-raised" />
            <rect data-bar x={Math.round((start / total) * W)} width={Math.max(Math.round((s.latency_ms / total) * W), 3)} height={6}
              className={bad ? BAR.ERROR : BAR[s.type]} />
          </svg>
        )}
        <Collapsible.Panel keepMounted className="trace-panel mt-3 flex flex-col gap-3 rounded-lg bg-raised/50 p-3">
          {s.type !== 'FINAL' && s.input && Object.keys(s.input).length > 0 && (
            <Section title={t('trace.input')}><KeyValues data={s.input} /></Section>
          )}
          <Section title={t('trace.output')}><Output s={s} /></Section>
          {server && <Mono>{t('trace.technical')}: <span data-technical>{s.tool_name}</span></Mono>}
          <Mono>
            {[s.model, s.input_tokens !== null && `${s.input_tokens}/${s.output_tokens} token`,
              s.cost_usd && Number(s.cost_usd) > 0 && `$${s.cost_usd}`].filter(Boolean).join(' · ')}
          </Mono>
          <details className="no-print">
            <summary className="cursor-pointer text-xs text-ink-3">{t('trace.raw')}</summary>
            <pre className="mt-2 max-h-80 overflow-auto rounded-lg bg-raised p-3 font-mono text-xs leading-5 whitespace-pre-wrap break-words text-ink-2">
              {stripMarkers(JSON.stringify({ input: s.input, output: s.output }, null, 2))}
            </pre>
          </details>
        </Collapsible.Panel>
      </Collapsible.Root>
    </li>
  )
}

export function TraceView({ steps, live = false, liveLabel, externalTools }:
  { steps: Step[]; live?: boolean; liveLabel?: string; externalTools?: Record<string, ExternalTool> }) {
  // Şelale: adımlar sırayla çalışır, her biri öncekilerin bittiği yerden başlar.
  const starts = steps.map((_, i) => steps.slice(0, i).reduce((a, s) => a + (s.latency_ms ?? 0), 0))
  const total = steps.reduce((a, s) => a + (s.latency_ms ?? 0), 0)
  return (
    <ol className="px-5 py-4">
      {steps.map((s, i) => (
        <StepItem key={s.step_no} s={s} last={i === steps.length - 1 && !live} start={starts[i]} total={total}
          ext={s.tool_name ? externalTools?.[s.tool_name] : undefined} />
      ))}
      {live && (
        <li className="relative flex gap-3 pb-1">
          <span className="mt-1.5 size-2.5 shrink-0 rounded-full border-2 border-accent bg-card" />
          <span className="text-[13px] text-ink-3">{liveLabel}</span>
        </li>
      )}
    </ol>
  )
}
