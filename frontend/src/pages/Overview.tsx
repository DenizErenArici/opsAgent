import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { ReactNode } from 'react'
import type { DayRuns, Funnel, HeatDay, Overview as Data, QueueItem, ToolUse } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, cn } from '../ui'

const LONG = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' })

export default function Overview() {
  const { t } = useTranslation()
  // Ana ekran yarım dakikada bir tazelenir: kuyruk başkalarının onayıyla da değişir.
  const q = useQuery({ queryKey: ['overview'], queryFn: () => api.get<Data>('/overview'), refetchInterval: 30_000 })
  return (
    <>
      <PageHeader title={t('overview.title')} meta={LONG.format(new Date())} />
      <Loader q={q}>
        {(d) => (
          <div className="flex flex-col gap-6">
            <Stats d={d} />
            <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
              <div className="flex min-w-0 flex-col gap-6">
                <div className="grid items-start gap-6 min-[1380px]:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
                  <Heat days={d.heat} />
                  <div className="flex min-w-0 flex-col gap-6">
                    <FunnelCard f={d.funnel} />
                    <Tools tools={d.tools} />
                  </div>
                </div>
                <Waits waits={d.waits} pending={d.queue.map((i) => i.created_at)} />
              </div>
              <Card title={t('overview.queueTitle')} actions={<Mono>{d.queue.length}</Mono>}>
                {d.queue.length === 0 ? <Empty>{t('overview.queueEmpty')}</Empty> : (
                  <ol>{d.queue.map((i) => <QueueRow key={`${i.kind}-${i.id}`} i={i} />)}</ol>
                )}
              </Card>
            </div>
          </div>
        )}
      </Loader>
    </>
  )
}

const DAY = new Intl.DateTimeFormat('tr-TR', { weekday: 'short', day: 'numeric' })
const DAY_LONG = new Intl.DateTimeFormat('tr-TR', { weekday: 'long', day: 'numeric', month: 'short' })
const hh = (h: number) => `${String(h).padStart(2, '0')}:00`
const local = (day: string) => new Date(`${day}T00:00`)

// Açık griden mürekkebe tek tonlu rampa; düşük değerler de ayırt edilsin diye hafif eğri.
function ramp(x: number) {
  const a = [239, 239, 234], b = [28, 28, 26], u = Math.pow(x, 0.85)
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * u)).join(',')})`
}

// Isı haritası (7 gün × 24 saat), ekranın ana grafiği. Renk SVG özniteliğinde, satır içi stil değil (CSP).
function Heat({ days }: { days: HeatDay[] }) {
  const { t } = useTranslation()
  if (days.length === 0) return <Card title={t('overview.heatTitle')}><Empty>{t('common.none')}</Empty></Card>
  const W = 560, PL = 44, PT = 28, CH = 14, GAP = 2, gridH = 24 * (CH + GAP), H = PT + gridH + 24
  const cw = (W - PL - 4) / days.length
  const all = days.flatMap((d) => d.hours)
  const max = Math.max(1, ...all), total = all.reduce((a, v) => a + v, 0)
  let peak = { v: -1, d: 0, h: 0 }
  days.forEach((d, di) => d.hours.forEach((v, h) => { if (v > peak.v) peak = { v, d: di, h } }))
  const last = days.length - 1
  return (
    <Card title={t('overview.heatTitle')} actions={<Mono>{t('overview.heatSub', { n: total.toLocaleString('tr-TR') })}</Mono>}>
      <figure className="px-4 pt-3 pb-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img"
          aria-label={t('overview.heatLabel', { day: DAY_LONG.format(local(days[peak.d].day)), hour: hh(peak.h), n: peak.v })}>
          {[0, 3, 6, 9, 12, 15, 18, 21].map((h) => (
            <text key={h} x={PL - 8} y={PT + h * (CH + GAP) + CH - 3} textAnchor="end" className="fill-ink-3 font-mono text-[10px]">{hh(h)}</text>
          ))}
          {days.map((d, di) => {
            const x = PL + di * cw
            return (
              <g key={d.day}>
                <text x={x + cw / 2} y={PT - 10} textAnchor="middle" className={cn('text-[11px]', di === last ? 'fill-ink' : 'fill-ink-3')}>
                  {DAY.format(local(d.day))}
                </text>
                {d.hours.map((v, h) => (
                  <rect key={h} x={x + 1} y={PT + h * (CH + GAP)} width={cw - 2} height={CH} rx={2} fill={ramp(v / max)}>
                    <title>{t('overview.heatCell', { day: DAY_LONG.format(local(d.day)), hour: hh(h), n: v })}</title>
                  </rect>
                ))}
                <text x={x + cw / 2} y={PT + gridH + 14} textAnchor="middle" className="fill-ink-2 font-mono text-[10px]">
                  {d.hours.reduce((a, v) => a + v, 0)}
                </text>
              </g>
            )
          })}
          <text x={PL - 8} y={PT + gridH + 14} textAnchor="end" className="fill-ink-3 text-[10px]">{t('overview.heatTotal')}</text>
          {peak.v > 0 && (
            <text x={PL + peak.d * cw + cw / 2} y={PT + peak.h * (CH + GAP) + CH - 3.5} textAnchor="middle"
              className="pointer-events-none fill-card font-mono text-[10px] font-medium">{peak.v}</text>
          )}
          <rect x={PL + last * cw - 1} y={PT - 24} width={cw + 2} height={gridH + 46} rx={5} fill="none" className="stroke-ink" strokeWidth={1.25} />
        </svg>
      </figure>
    </Card>
  )
}

const FUNNEL = ['runs', 'proposed', 'approved', 'executed'] as const

// Huni: sayıların yanında kaybın sebebi (reddedildi, bekliyor, uygulanamadı) yazar; çıplak çubuk değil.
function FunnelCard({ f }: { f: Funnel }) {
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
    <Card title={t('overview.funnelTitle')} actions={<Mono>{t('overview.funnelSub')}</Mono>}>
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

function Tools({ tools }: { tools: ToolUse[] }) {
  const { t } = useTranslation()
  const top = Math.max(1, ...tools.map((x) => x.calls))
  return (
    <Card title={t('overview.toolsTitle')} actions={<Mono>{t('overview.toolsSub')}</Mono>}>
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
function Waits({ waits, pending }: { waits: number[]; pending: string[] }) {
  const { t } = useTranslation()
  const now = Date.now()
  const pend = pending.map((at) => Math.max(0, (now - new Date(at).getTime()) / 60_000))
  if (waits.length === 0 && pend.length === 0) {
    return <Card title={t('overview.waitsTitle')}><Empty>{t('overview.waitsEmpty')}</Empty></Card>
  }
  const sorted = [...waits].sort((a, b) => a - b)
  const q = (p: number) => sorted[Math.round(p * (sorted.length - 1))]
  const W = 800, LW = 116, PR = 16, TOP = 30, BAND = 56, PB = pend.length ? 34 : 0, AX = TOP + BAND + PB, H = AX + 22
  const MAX = 480 // 8 saat; daha uzun bekleyenler kenarda toplanır
  const X = (v: number) => LW + (Math.min(v, MAX) / MAX) * (W - LW - PR)
  return (
    <Card title={t('overview.waitsTitle')} actions={<Mono>{t('overview.waitsSub')}</Mono>}>
      <figure className="px-5 pt-2 pb-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={t('overview.waitsLabel', { n: waits.length })}>
          {Array.from({ length: 9 }, (_, h) => (
            <g key={h}>
              <line x1={X(h * 60)} x2={X(h * 60)} y1={TOP} y2={AX} className="stroke-line" />
              <text x={X(h * 60)} y={H - 4} textAnchor="middle" className="fill-ink-3 font-mono text-[10px]">{h ? `${h} sa` : '0'}</text>
            </g>
          ))}
          <line x1={LW} x2={W - PR} y1={AX} y2={AX} className="stroke-line-strong" />
          <text x={0} y={TOP + BAND / 2 - 2} className="fill-ink-2 text-[11px]">{t('overview.decided')}</text>
          <text x={0} y={TOP + BAND / 2 + 13} className="fill-ink-3 text-[10px]">{t('overview.decidedN', { n: waits.length })}</text>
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

function Stats({ d }: { d: Data }) {
  const { t } = useTranslation()
  const diff = d.runs_7d - d.runs_prev_7d
  const wait = d.approval_wait_minutes
  const cards: { label: string; value: string; note: string; key?: boolean }[] = [
    { label: t('overview.pending'), value: String(d.pending_approvals), note: t('overview.pendingNote'), key: true },
    { label: t('overview.open'), value: d.open_tickets.toLocaleString('tr-TR'), note: t('overview.openNote') },
    { label: t('overview.runs'), value: String(d.runs_7d), note: t('overview.vsPrev', { n: `${diff > 0 ? '+' : ''}${diff}` }) },
    {
      label: t('overview.wait'),
      value: wait === null ? '—' : wait < 60 ? `${Math.round(wait)} dk` : `${(wait / 60).toFixed(1).replace('.', ',')} sa`,
      note: t('overview.waitNote'),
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
            <text x={PAD_L - 8} y={y(i * step) + 4} textAnchor="end" className="fill-ink-3 font-mono text-[10px]">{i * step}</text>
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
                <text x={x + bar / 2} y={H - 6} textAnchor="middle" className={cn('font-mono text-[10px]', today ? 'fill-ink' : 'fill-ink-3')}>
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
