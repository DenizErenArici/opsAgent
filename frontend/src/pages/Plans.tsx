import { useQuery } from '@tanstack/react-query'
import { Upload, Wallet } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Plan } from '../types'
import { Card, Empty, Loader, Mono, PageHeader } from '../ui'

const TL = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 })

// Karşılaştırma tablosu: planlar sütun. Plan eklemek ve değiştirmek CSV ile (Veri içe/dışa aktar, sahip).
export default function Plans() {
  const { t } = useTranslation()
  const owner = can(useMe().data, 'OWNER')
  const q = useQuery({ queryKey: ['plans'], queryFn: () => api.get<Plan[]>('/plans'), staleTime: 300_000 })
  const limit = (n: number | null) => (n === null ? t('plans.unlimited') : TL.format(n))
  const upload = owner && (
    <Link to="/settings/data" className="inline-flex h-9 items-center gap-2 rounded-lg border border-line-strong bg-card px-4 text-sm font-medium text-ink hover:bg-raised">
      <Upload className="size-4" strokeWidth={1.5} />{t('nav.data')}
    </Link>
  )
  const cell = 'border-b border-l border-line px-5 py-4 align-top text-sm text-ink'
  const head = 'border-b border-line px-5 py-4 text-left align-top text-[13px] font-medium text-ink-2'
  return (
    <>
      <PageHeader title={t('plans.title')} meta={t('plans.hint')} actions={upload} />
      <Card>
        <Loader q={q}>{(plans) => plans.length === 0 ? <Empty icon={Wallet} title={t('plans.empty')} action={upload}>{t('plans.emptyText')}</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full border-separate border-spacing-0 [&_tr:last-child>*]:border-b-0">
              <thead>
                <tr>
                  <td className="w-44 border-b border-line" />
                  {plans.map((p) => (
                    <th key={p.id} scope="col" className="min-w-52 border-b border-l border-line px-5 py-5 text-left align-top">
                      <span className="flex items-baseline justify-between gap-3 text-base font-semibold">{p.name}<Mono className="font-normal">{p.code}</Mono></span>
                      <span className="mt-2 block text-3xl font-semibold tracking-[-0.02em] whitespace-nowrap tabular">{TL.format(Number(p.monthly_price))} TL<span className="ml-1 text-[13px] font-normal tracking-normal text-ink-3">/ {t('plans.month')}</span></span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr><th scope="row" className={head}>{t('plans.invoices')}</th>{plans.map((p) => <td key={p.id} className={`${cell} tabular`}>{limit(p.invoice_limit)}</td>)}</tr>
                <tr><th scope="row" className={head}>{t('plans.users')}</th>{plans.map((p) => <td key={p.id} className={`${cell} tabular`}>{limit(p.user_limit)}</td>)}</tr>
                <tr>
                  <th scope="row" className={head}>{t('plans.perks')}</th>
                  {plans.map((p) => (
                    <td key={p.id} className={cell}><ul className="flex flex-col gap-1.5">{p.perks.split(/[,;]\s*/).filter(Boolean).map((perk) => <li key={perk}>{perk}</li>)}</ul></td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        )}</Loader>
      </Card>
    </>
  )
}
