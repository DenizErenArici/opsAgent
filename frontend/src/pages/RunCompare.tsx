import { useQueries } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import type { Run } from '../types'
import { Badge, Card, Mono, PageHeader } from '../ui'
import { RichText } from '../text'
import { toolTitle } from '../components/ToolName'
import { runTotals } from './RunDetail'

// İki görev yan yana: aynı soru farklı modelle/sürümle nasıl cevaplandı (spec aşama 3).
export default function RunCompare() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const ids = [params.get('a'), params.get('b')].filter(Boolean) as string[]
  const results = useQueries({ queries: ids.map((id) => ({ queryKey: ['run', id], queryFn: () => api.get<Run>(`/agent/runs/${id}`) })) })
  const back = <Link to="/agent" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('agent.title')}</Link>
  if (ids.length !== 2) return <PageHeader back={back} title={t('run.compareTitle')} meta={t('agent.pickTwo')} />
  const rows: [string, (r: Run) => ReactNode][] = [
    [t('agent.question'), (r) => r.question],
    [t('tickets.status'), (r) => <Badge value={r.status} />],
    [t('run.model'), (r) => <Mono className="text-ink-2">{r.model}</Mono>],
    [t('run.steps'), (r) => <span className="text-[13px] text-ink-2">{r.steps.map((s) => (s.tool_name ? toolTitle(t, s.tool_name, r.external_tools?.[s.tool_name]) : t(`stepType.${s.type}`, s.type))).join(' → ')}</span>],
    [t('run.duration'), (r) => <span className="tabular">{runTotals(r).seconds.replace('.', ',')} sn</span>],
    [t('run.tokens'), (r) => <span className="tabular">{r.input_tokens ?? '—'} / {r.output_tokens ?? '—'}</span>],
    [t('run.cost'), (r) => <span className="tabular">{r.cost_usd ? `$${r.cost_usd}` : '—'}</span>],
    [t('run.answer'), (r) => <div className="text-sm leading-[22px]"><RichText text={r.answer} /></div>],
  ]
  return (
    <>
      <PageHeader back={back} title={t('run.compareTitle')} />
      <Card>
        <div className="overflow-x-auto">
          <table className="table">
            <tbody>
              {rows.map(([label, cell]) => (
                <tr key={label}>
                  <th scope="row" className="w-32 align-top !pt-3">{label}</th>
                  {ids.map((id, i) => {
                    const q = results[i]
                    return <td key={id} className="w-[45%] align-top">{q.data ? cell(q.data) : q.isError ? q.error.message : t('common.loading')}</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}
