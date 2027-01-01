import { useQueries } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { Fragment, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import type { Run } from '../types'
import { Badge, Card, Loader, Mono, PageHeader, Switch, cn, when } from '../ui'
import { RichText } from '../text'
import { toolTitle } from '../components/ToolName'
import { runTotals } from './RunDetail'

// İki görev yan yana: aynı soru farklı modelle/sürümle nasıl cevaplandı (spec aşama 3).
export default function RunCompare() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const [only, setOnly] = useState(false)
  const ids = [params.get('a'), params.get('b')].filter(Boolean) as string[]
  const results = useQueries({ queries: ids.map((id) => ({ queryKey: ['run', id], queryFn: () => api.get<Run>(`/agent/runs/${id}`) })) })
  const back = <Link to="/agent" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('agent.title')}</Link>
  if (ids.length !== 2) return <PageHeader back={back} title={t('run.compareTitle')} meta={t('agent.pickTwo')} />
  const names = (r: Run) => r.steps.map((s) => (s.tool_name ? toolTitle(t, s.tool_name, r.external_tools?.[s.tool_name]) : t(`stepType.${s.type}`, s.type))).join(' → ')
  const secs = (r: Run) => `${runTotals(r).seconds.replace('.', ',')} sn`
  const tok = (r: Run) => `${r.input_tokens ?? '—'} / ${r.output_tokens ?? '—'}`
  const cost = (r: Run) => (r.cost_usd ? `$${r.cost_usd}` : '—')
  // [ad, karşılaştırılan değer, görünüş (yoksa değerin kendisi)]
  const rows: [string, (r: Run) => string, ((r: Run) => ReactNode)?][] = [
    [t('agent.question'), (r) => r.question],
    [t('tickets.status'), (r) => r.status, (r) => <Badge chip value={r.status} />],
    [t('run.model'), (r) => r.model, (r) => <Mono className="text-ink">{r.model}</Mono>],
    [t('run.steps'), names],
    [t('run.duration'), secs],
    [t('run.tokens'), tok],
    [t('run.cost'), cost],
    [t('run.answer'), (r) => r.answer ?? '', (r) => <RichText text={r.answer} />],
  ]
  const [a, b] = results
  return (
    <>
      <PageHeader back={back} title={t('run.compareTitle')} meta={t('run.compareHint')} />
      <Loader q={a}>{(ra) => <Loader q={b}>{(rb) => {
        const diff = rows.filter(([, value]) => value(ra) !== value(rb)).length
        return (
          <Card title={<span className="inline-flex items-center gap-2">{t('run.compareFields')}<span className="rounded-md bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent-ink">{t('run.diffs', { n: diff })}</span></span>}
            actions={<Switch label={t('run.onlyDiffs')} checked={only} onChange={(e) => setOnly(e.target.checked)} />}>
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th className="w-40" />{[ra, rb].map((r, i) => (
                  <th key={i} className="w-[42%]"><Link to={`/agent/runs/${r.id}`} className="font-medium text-accent-ink hover:underline">{t('run.runN', { n: i + 1 })}</Link> <Mono>{when(r.created_at)}</Mono></th>
                ))}</tr></thead>
                <tbody>
                  {rows.map(([label, value, cell]) => {
                    const differs = value(ra) !== value(rb)
                    if (only && !differs) return <Fragment key={label} />
                    return (
                      <tr key={label} className={cn('align-top', differs && 'bg-accent-soft/40')}>
                        <th scope="row" className="!h-auto !py-3.5 align-top">
                          <span className="inline-flex items-center gap-2"><span aria-hidden className={cn('size-1.5 rounded-full', differs && 'bg-accent')} />{label}</span>
                        </th>
                        {[ra, rb].map((r, i) => <td key={i} className={cn('!align-top text-sm leading-[22px]', differs ? 'text-ink' : 'text-ink-3')}>{(cell ?? value)(r)}</td>)}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        )
      }}</Loader>}</Loader>
    </>
  )
}
