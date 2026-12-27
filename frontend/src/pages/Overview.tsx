import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import type { ReactNode } from 'react'
import type { DayRuns, Funnel, Overview as Data, QueueItem, ToolUse } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, cn, useWidth } from '../ui'

const LONG = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' })
const RANGES = ['7', '30', '90', 'all'] as const
type Range = (typeof RANGES)[number]

export default function Overview() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const asked = params.get('range')
  const range: Range = RANGES.find((r) => r === asked) ?? '30'
  // Ana ekran yarım dakikada bir tazelenir: kuyruk başkalarının onayıyla da değişir.
  // Aralık değişirken eski veri yerinde kalır (sayfa boşalıp dolmaz).
  const q = useQuery({
    queryKey: ['overview', range], queryFn: () => api.get<Data>(`/overview?range=${range}`),
    refetchInterval: 30_000, placeholderData: keepPreviousData,
  })
  const span = t(`overview.span.${range}`)
  return (
    <>
      <PageHeader title={t('overview.title')} meta={LONG.format(new Date())}
        actions={<RangePicker value={range} onChange={(r) => setParams(r === '30' ? {} : { range: r }, { replace: true })} />} />
      <Loader q={q}>
        {(d) => (
          <div className="flex flex-col gap-6">
            <Stats d={d} span={span} />
            {/* Isı haritası satırın yüksekliğini belirler; kuyruk aynı yükseklikte kalır, uzarsa içinde kayar. */}
            <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
              <Heat grid={d.heat} span={span} />
              <div className="xl:relative">
                <Card title={t('overview.queueTitle')} actions={<Mono>{d.queue.length}</Mono>} className="flex flex-col xl:absolute xl:inset-0">
                  {d.queue.length === 0 ? <Empty>{t('overview.queueEmpty')}</Empty> : (
                    <ol className="min-h-0 flex-1 overflow-y-auto">{d.queue.map((i) => <QueueRow key={`${i.kind}-${i.id}`} i={i} />)}</ol>
                  )}
                </Card>
              </div>
            </div>
            <div className="grid gap-6 lg:grid-cols-2 xl:grid-cols-3">
              <FunnelCard f={d.funnel} span={span} />
              <Tools tools={d.tools} span={span} />
              <Waits waits={d.waits} pending={d.queue.map((i) => i.created_at)} span={span} className="lg:col-span-2 xl:col-span-1" />
            </div>
          </div>
        )}
      </Loader>
    </>
  )
}

function RangePicker({ value, onChange }: { value: Range; onChange: (r: Range) => void }) {
  const { t } = useTranslation()
  return (
    <div role="group" aria-label={t('overview.range.label')} className="inline-flex rounded-lg border border-line bg-raised p-0.5">
      {RANGES.map((r) => (
        <button key={r} type="button" aria-pressed={value === r} onClick={() => onChange(r)}
          className={cn('rounded-md px-3 py-1.5 text-[13px] transition-colors', value === r ? 'bg-card text-ink shadow-sm' : 'text-ink-3 hover:text-ink')}>
          {t(`overview.range.${r}`)}
        </button>
      ))}
    </div>
  )
}

const hh = (h: number) => `${String(h).padStart(2, '0')}:00`
// 1 Ocak 2024 pazartesi: haftanın günlerinin adları buradan (Pzt=0).
const WEEKDAY = (i: number, weekday: 'short' | 'long') => new Intl.DateTimeFormat('tr-TR', { weekday }).format(new Date(2024, 0, 1 + i))

// Mürekkep rengi, opaklık değere göre: tek tonlu rampa, iki temada da çalışır. Hafif eğri: düşük değerler de ayırt edilsin.
const ramp = (x: number) => 0.07 + 0.93 * Math.pow(x, 0.85)

// Isı haritası (haftanın günü × saat), ekranın ana grafiği: yük hangi gün ve saatte birikiyor.
// Gerçek genişlikte çizilir (yazılar hep 11px). Renk SVG özniteliğinde, satır içi stil değil (CSP).
function Heat({ grid, span }: { grid: number[][]; span: string }) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const all = grid.flat()
  const total = all.reduce((a, v) => a + v, 0)
  if (total === 0) return <Card title={t('overview.heatTitle')}><Empty>{t('overview.heatEmpty')}</Empty></Card>
  const W = measured || 680, PL = 40, PR = 56, PT = 22, CH = 26, GAP = 3, H = PT + 7 * (CH + GAP)
  const cw = (W - PL - PR) / 24
  const every = cw < 22 ? 6 : 3
  const max = Math.max(1, ...all)
  let peak = { v: -1, d: 0, h: 0 }
  grid.forEach((row, d) => row.forEach((v, h) => { if (v > peak.v) peak = { v, d, h } }))
  return (
    <Card title={t('overview.heatTitle')} actions={<Mono>{t('overview.heatSub', { span, n: total.toLocaleString('tr-TR') })}</Mono>}>
      <figure ref={box} className="px-5 pt-3 pb-4">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block max-w-full" role="img"
          aria-label={t('overview.heatLabel', { day: WEEKDAY(peak.d, 'long'), hour: hh(peak.h), n: peak.v })}>
          {Array.from({ length: 24 / every }, (_, k) => k * every).map((h) => (
            <text key={h} x={PL + h * cw} y={PT - 8} className="fill-ink-3 font-mono text-[11px]">{hh(h)}</text>
          ))}
          {grid.map((row, d) => {
            const y = PT + d * (CH + GAP)
            return (
              <g key={d}>
                <text x={0} y={y + CH / 2 + 4} className="fill-ink-3 text-[11px]">{WEEKDAY(d, 'short')}</text>
                {row.map((v, h) => (
                  <rect key={h} x={PL + h * cw + 1} y={y} width={Math.max(cw - 2, 1)} height={CH} rx={2} className="fill-ink" fillOpacity={ramp(v / max)}>
                    <title>{t('overview.heatCell', { day: WEEKDAY(d, 'long'), hour: hh(h), n: v })}</title>
                  </rect>
                ))}
                <text x={W} y={y + CH / 2 + 4} textAnchor="end" className="fill-ink-2 font-mono text-[11px]">
                  {row.reduce((a, v) => a + v, 0).toLocaleString('tr-TR')}
                </text>
              </g>
            )
          })}
          {peak.v > 0 && cw >= 18 && (
            <text x={PL + peak.h * cw + cw / 2} y={PT + peak.d * (CH + GAP) + CH / 2 + 4} textAnchor="middle"
              className="pointer-events-none fill-card font-mono text-[11px] font-medium">{peak.v}</text>
          )}
        </svg>
      </figure>
    </Card>
  )
}

const FUNNEL = ['runs', 'proposed', 'approved', 'executed'] as const

// Huni: sayıların yanında kaybın sebebi (reddedildi, bekliyor, uygulanamadı) yazar; çıplak çubuk değil.
function FunnelCard({ f, span }: { f: Funnel; span: string }) {
  const { t } = useTranslation()
  const base = Math.max(f.runs, f.proposed, 1)
  const drops: ReactNode[] = [
    <span key="a">{t('overview.noWrite', { n: Math.max(f.runs - f.proposed, 0) })}</span>,
    <>
      <span>{t('overview.rejected', { n: f.rejected })}</span>
      {f.pending > 0 && <Dot tone="wait">{t('overview.waitingN', { n: f.pending })}</Dot>}
    </>,
    f.failed > 0 ? <Dot tone="bad">{t('overview.failedN', { n: f.failed })}</Dot> : <span>{t('overview.allExecuted')}</span>,
  ]
  return (
    <Card title={t('overview.funnelTitle')} actions={<Mono>{t('overview.funnelSub', { span })}</Mono>}>
      <ol className="px-5 py-3">
        {FUNNEL.map((k, i) => {
          const v = f[k], prev = i ? f[FUNNEL[i - 1]] : 0
          return (
            <li key={k}>
              <div className="grid h-7 grid-cols-[84px_minmax(0,1fr)_48px_52px] items-center gap-3">
                <span className="text-[13px]">{t(`overview.funnelStep.${k}`)}</span>
                <svg aria-hidden viewBox="0 0 100 10" preserveAspectRatio="none" className="h-4 w-full">
                  <rect width={100} height={10} className="fill-raised" />
                  <rect width={Math.max((v / base) * 100, v ? 1 : 0)} height={10} className="fill-ink-2" />
                </svg>
                <Mono className="text-right text-ink">{v.toLocaleString('tr-TR')}</Mono>
                <Mono className="text-right">{i && prev ? `%${Math.round((v / prev) * 100)}` : ''}</Mono>
              </div>
              {i < 3 && <p className="flex flex-wrap gap-x-3 pb-1.5 pl-[96px] text-xs text-ink-3">{drops[i]}</p>}
            </li>
          )
        })}
      </ol>
    </Card>
  )
}

function Dot({ tone, children }: { tone: 'wait' | 'bad'; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={cn('size-1.5 rounded-full', tone === 'wait' ? 'bg-wait' : 'bg-bad')} />{children}
    </span>
  )
}

function Tools({ tools, span }: { tools: ToolUse[]; span: string }) {
  const { t } = useTranslation()
  const top = Math.max(1, ...tools.map((x) => x.calls))
  return (
    <Card title={t('overview.toolsTitle')} actions={<Mono>{span}</Mono>}>
      {tools.length === 0 ? <Empty>{t('overview.toolsEmpty')}</Empty> : (
        <ul className="px-5 pb-3">
          <li className="grid grid-cols-[minmax(0,1fr)_48px_72px] gap-3 py-2 text-xs text-ink-3">
            <span>{t('overview.toolCol')}</span><span className="text-right">{t('overview.callsCol')}</span>
            <span className="text-right">{t('overview.medianCol')}</span>
          </li>
          {tools.map((x) => (
            <li key={x.name} className="grid grid-cols-[minmax(0,1fr)_48px_72px] items-baseline gap-3 border-t border-line py-2.5">
              <span className="min-w-0">
                <span className="flex items-center gap-2.5">
                  <Mono className="truncate text-ink">{x.name}</Mono>
                  {x.errors > 0 && <span className="text-xs text-ink-3"><Dot tone="bad">{t('overview.errorsN', { n: x.errors })}</Dot></span>}
                </span>
                <svg aria-hidden viewBox="0 0 100 3" preserveAspectRatio="none" className="mt-2 block h-[3px] w-full">
                  <rect width={100} height={3} className="fill-raised" />
                  <rect width={(x.calls / top) * 100} height={3} className="fill-ink-2" />
                </svg>
              </span>
              <Mono className="text-right text-ink">{x.calls}</Mono>
              <Mono className="text-right">{x.median_ms === null ? '—' : `${x.median_ms.toLocaleString('tr-TR')} ms`}</Mono>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

export const fmtMin = (m: number) => {
  const r = Math.round(m)
  return r < 60 ? `${r} dk` : `${Math.floor(r / 60)} sa${r % 60 ? ` ${r % 60} dk` : ''}`
}
// Sabit "rastgele" sapma: noktalar her çizimde aynı yerde dursun (Math.random titretirdi).
const jitter = (n: number) => { const x = Math.sin(n * 12.9898 + 4.1) * 43758.5453; return x - Math.floor(x) }

// Onay bekleme dağılımı: her karar bir nokta. Ortanca tek başına uzun kuyruğu gizler; p90 ve şu an
// bekleyenler (amber) aynı eksende görünür.
function Waits({ waits, pending, span, className }: { waits: number[]; pending: string[]; span: string; className?: string }) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const now = Date.now()
  const pend = pending.map((at) => Math.max(0, (now - new Date(at).getTime()) / 60_000))
  if (waits.length === 0 && pend.length === 0) {
    return <Card title={t('overview.waitsTitle')} className={className}><Empty>{t('overview.waitsEmpty')}</Empty></Card>
  }
  const sorted = [...waits].sort((a, b) => a - b)
  const q = (p: number) => sorted[Math.round(p * (sorted.length - 1))]
  const W = Math.max(measured || 760, 280), LW = 96, PR = 16, TOP = 30, BAND = 56, PB = pend.length ? 34 : 0, AX = TOP + BAND + PB, H = AX + 22
  const MAX = 480 // 8 saat; daha uzun bekleyenler kenarda toplanır
  const X = (v: number) => LW + (Math.min(v, MAX) / MAX) * (W - LW - PR)
  const tick = (W - LW - PR) / 8 < 36 ? 2 : 1 // dar kartta saat etiketleri çakışmasın
  return (
    <Card title={t('overview.waitsTitle')} actions={<Mono>{t('overview.waitsSub', { span })}</Mono>} className={className}>
      <figure ref={box} className="px-5 pt-2 pb-2">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block max-w-full" role="img" aria-label={t('overview.waitsLabel', { span, n: waits.length })}>
          {Array.from({ length: 9 }, (_, h) => (
            <g key={h}>
              <line x1={X(h * 60)} x2={X(h * 60)} y1={TOP} y2={AX} className="stroke-line" />
              {h % tick === 0 && <text x={X(h * 60)} y={H - 4} textAnchor="middle" className="fill-ink-3 font-mono text-[11px]">{h ? `${h} sa` : '0'}</text>}
            </g>
          ))}
          <line x1={LW} x2={W - PR} y1={AX} y2={AX} className="stroke-line-strong" />
          <text x={0} y={TOP + BAND / 2 - 2} className="fill-ink-2 text-[11px]">{t('overview.decided')}</text>
          <text x={0} y={TOP + BAND / 2 + 13} className="fill-ink-3 text-[11px]">{t('overview.decidedN', { n: waits.length })}</text>
          {waits.map((v, j) => (
            <circle key={j} cx={X(v)} cy={TOP + 9 + jitter(j * 3.7 + 1) * (BAND - 18)} r={3.4} className="fill-ink-2/50">
              <title>{fmtMin(v)}</title>
            </circle>
          ))}
          {pend.length > 0 && (
            <g>
              <line x1={LW} x2={W - PR} y1={TOP + BAND} y2={TOP + BAND} className="stroke-line" />
              <text x={0} y={TOP + BAND + PB / 2 + 4} className="fill-ink-2 text-[11px]">{t('overview.pendingNow')}</text>
              {pend.map((v, j) => (
                <circle key={j} cx={X(v)} cy={TOP + BAND + PB / 2} r={3.8} className="fill-wait"><title>{fmtMin(v)}</title></circle>
              ))}
            </g>
          )}
          {sorted.length > 0 && ([[q(0.5), `${t('overview.median')} ${fmtMin(q(0.5))}`, 'end', -5], [q(0.9), `p90 ${fmtMin(q(0.9))}`, 'start', 5]] as const)
            .map(([v, label, anchor, dx]) => (
              <g key={label}>
                <line x1={X(v)} x2={X(v)} y1={TOP - 12} y2={TOP + BAND} className="stroke-ink" />
                <text x={X(v) + dx} y={TOP - 4} textAnchor={anchor} className="fill-ink text-[11px] font-medium">{label}</text>
              </g>
            ))}
        </svg>
      </figure>
    </Card>
  )
}

function Stats({ d, span }: { d: Data; span: string }) {
  const { t } = useTranslation()
  const wait = d.approval_wait_minutes
  const cards: { label: string; value: string; note: string; key?: boolean }[] = [
    { label: t('overview.pending'), value: String(d.pending_approvals), note: t('overview.pendingNote'), key: true },
    { label: t('overview.open'), value: d.open_tickets.toLocaleString('tr-TR'), note: t('overview.openNote') },
    {
      label: t('overview.runs'), value: d.runs.toLocaleString('tr-TR'),
      note: d.runs_prev === null || d.range_days === null ? span
        : t('overview.vsPrev', { n: `${d.runs > d.runs_prev ? '+' : ''}${d.runs - d.runs_prev}`, days: d.range_days }),
    },
    {
      label: t('overview.wait'),
      value: wait === null ? '—' : wait < 60 ? `${Math.round(wait)} dk` : `${(wait / 60).toFixed(1).replace('.', ',')} sa`,
      note: t('overview.waitNote', { span }),
    },
  ]
  return (
    // Tek şerit, aralarında ince çizgi: dört ayrı kart yerine bir defter satırı gibi okunur.
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-[0_1px_2px_rgba(0,0,0,0.04)] lg:grid-cols-4">
      {cards.map((c) => (
        <div key={c.label} className="bg-card px-5 py-4">
          <dt className="text-[13px] text-ink-2">{c.label}</dt>
          <dd className={cn('mt-2 text-[32px] leading-none font-medium tabular', c.key && Number(c.value) > 0 && 'text-accent')}>{c.value}</dd>
          <dd className="mt-2 text-xs text-ink-3">{c.note}</dd>
        </div>
      ))}
    </dl>
  )
}

const SERIES = [
  { key: 'done', cls: 'fill-ink-3/45' },
  { key: 'waiting', cls: 'fill-wait' },
  { key: 'failed', cls: 'fill-bad' },
  { key: 'running', cls: 'fill-accent' },
] as const

export function Legend() {
  const { t } = useTranslation()
  return (
    <span className="hidden items-center gap-3 sm:flex">
      {SERIES.slice(0, 3).map((s) => (
        <span key={s.key} className="inline-flex items-center gap-1.5 text-xs text-ink-3">
          <svg aria-hidden width="8" height="8"><rect width="8" height="8" rx="2" className={s.cls} /></svg>{t(`overview.series.${s.key}`)}
        </span>
      ))}
    </span>
  )
}

// Yığılmış sütun grafik, elle SVG (ek paket yok). Bugün tam koyulukta, geçmiş günler biraz soluk.
export function RunsChart({ days }: { days: DayRuns[] }) {
  const { t } = useTranslation()
  const W = 640, H = 240, PAD_L = 28, PAD_B = 24, PAD_T = 8
  const total = (d: DayRuns) => d.done + d.waiting + d.failed + d.running
  const max = Math.max(4, ...days.map(total))
  const step = Math.ceil(max / 4)
  const top = step * 4
  const plotH = H - PAD_B - PAD_T
  const slot = (W - PAD_L) / days.length
  const bar = Math.min(24, slot * 0.56)
  const y = (v: number) => PAD_T + plotH - (v / top) * plotH
  const fmt = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short' })
  const sum = days.reduce((a, d) => a + total(d), 0)
  return (
    <figure className="px-5 pt-4 pb-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={t('overview.chartLabel', { n: sum })}>
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line x1={PAD_L} x2={W} y1={y(i * step)} y2={y(i * step)} className="stroke-line" strokeWidth={1} />
            <text x={PAD_L - 8} y={y(i * step) + 4} textAnchor="end" className="fill-ink-3 font-mono text-[11px]">{i * step}</text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = PAD_L + i * slot + (slot - bar) / 2
          const today = i === days.length - 1
          let acc = 0
          return (
            <g key={d.day} className={today ? '' : 'opacity-75'}>
              <title>{`${fmt.format(new Date(d.day))}: ${SERIES.map((s) => `${t(`overview.series.${s.key}`)} ${d[s.key]}`).join(', ')}`}</title>
              {SERIES.map((s) => {
                const v = d[s.key]
                if (!v) return null
                const y0 = y(acc + v), h = y(acc) - y(acc + v)
                acc += v
                return <rect key={s.key} x={x} y={y0} width={bar} height={Math.max(h - 1, 1)} rx={3} className={s.cls} />
              })}
              {(i % 2 === days.length % 2 || today) && (
                <text x={x + bar / 2} y={H - 6} textAnchor="middle" className={cn('font-mono text-[11px]', today ? 'fill-ink' : 'fill-ink-3')}>
                  {today ? t('overview.today') : fmt.format(new Date(d.day))}
                </text>
              )}
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

const REL = new Intl.RelativeTimeFormat('tr-TR', { numeric: 'auto', style: 'short' })

function age(iso: string) {
  const min = (Date.now() - new Date(iso).getTime()) / 60_000
  if (min < 60) return REL.format(-Math.max(1, Math.round(min)), 'minute')
  if (min < 60 * 48) return REL.format(-Math.round(min / 60), 'hour')
  return REL.format(-Math.round(min / 1440), 'day')
}

function QueueRow({ i }: { i: QueueItem }) {
  const { t } = useTranslation()
  const to = i.kind === 'draft' ? `/tickets/${i.ticket_id}` : `/agent/runs/${i.run_id}`
  return (
    <li className="border-b border-line last:border-b-0">
      <Link to={to} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-0.5 px-5 py-3 transition-colors duration-150 hover:bg-raised/60">
        <span className="truncate text-[13px] text-ink">{i.title}</span>
        <Mono className="text-right">{age(i.created_at)}</Mono>
        <span className="truncate text-xs text-ink-3">{i.kind === 'draft' ? t('overview.draftDetail', { id: i.ticket_id }) : i.detail}</span>
        <span className="text-right text-xs text-ink-3">{t(`overview.kind.${i.kind}`)}</span>
      </Link>
    </li>
  )
}
