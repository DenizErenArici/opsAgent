import { useQuery } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import type { Plan } from '../types'
import { Card, Loader, Mono, PageHeader } from '../ui'

const TL = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 })

export default function Plans() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['plans'], queryFn: () => api.get<Plan[]>('/plans'), staleTime: 300_000 })
  const limit = (n: number | null) => (n === null ? t('plans.unlimited') : TL.format(n))
  return (
    <>
      <PageHeader title={t('plans.title')} meta={t('plans.hint')} />
      <Loader q={q}>
        {(plans) => (
          <div className="grid gap-4 md:grid-cols-3">
            {plans.map((p) => (
              <Card key={p.id}>
                <div className="flex flex-col gap-4 p-5">
                  <div className="flex items-baseline justify-between">
                    <h2 className="text-base">{p.name}</h2>
                    <Mono>{p.code}</Mono>
                  </div>
                  <p className="tabular"><span className="text-3xl font-medium">{TL.format(Number(p.monthly_price))}</span> <span className="text-[13px] text-ink-3">TL / {t('plans.month')}</span></p>
                  <dl className="grid grid-cols-2 gap-3 border-y border-line py-3 text-[13px]">
                    <div><dt className="text-xs text-ink-3">{t('plans.invoices')}</dt><dd className="tabular">{limit(p.invoice_limit)}</dd></div>
                    <div><dt className="text-xs text-ink-3">{t('plans.users')}</dt><dd className="tabular">{limit(p.user_limit)}</dd></div>
                  </dl>
                  <ul className="flex flex-col gap-2 text-[13px] text-ink-2">
                    {p.perks.split(/[,;]\s*/).filter(Boolean).map((perk) => (
                      <li key={perk} className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-ok" strokeWidth={1.5} />{perk}</li>
                    ))}
                  </ul>
                </div>
              </Card>
            ))}
          </div>
        )}
      </Loader>
    </>
  )
}
