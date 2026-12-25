import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import type { ImportResult } from '../types'
import { Button, Card, ErrorText, Mono, PageHeader } from '../ui'

const COLS = {
  plans: 'code, name, monthly_price, invoice_limit, user_limit, perks',
  customers: 'email, company_name, contact_name, phone, plan_code',
} as const
type Kind = keyof typeof COLS

// Sadece sahip. Dosya seçilince önizleme (dry_run), sonra aynı dosya kaydedilir; dışa aktarma düz bağlantı (çerez oturumu).
export default function DataIO() {
  const { t } = useTranslation()
  return (
    <>
      <PageHeader title={t('dataio.title')} meta={t('dataio.hint')} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Section kind="plans" />
        <Section kind="customers" />
      </div>
    </>
  )
}

function Section({ kind }: { kind: Kind }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const send = useMutation({
    mutationFn: ({ f, dry }: { f: File; dry: boolean }) => {
      const form = new FormData()
      form.append('file', f)
      return api.upload<ImportResult>(`/import/${kind}?dry_run=${dry}`, form)
    },
    onSuccess: (r) => { setResult(r); if (r.saved) void qc.invalidateQueries({ queryKey: [kind] }) },
  })
  const pick = (f: File | undefined) => {
    setFile(f ?? null)
    setResult(null)
    if (f) send.mutate({ f, dry: true })
  }
  const counts = result && (['created', 'updated', 'unchanged'] as const)

  return (
    <Card title={t(`dataio.${kind}`)} actions={
      <a href={`/api/v1/export/${kind}.csv`} className="inline-flex h-8 items-center gap-2 rounded-lg px-3 text-[13px] text-ink-2 transition-colors duration-150 hover:bg-raised hover:text-ink">
        <Download className="size-4" strokeWidth={1.5} aria-hidden />{t(`dataio.${kind}Export`)}
      </a>
    }>
      <div className="flex flex-col gap-4 p-5">
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] text-ink-2">{t(`dataio.${kind}File`)}</span>
          <input type="file" accept=".csv,text/csv" aria-label={t(`dataio.${kind}File`)} onChange={(e) => pick(e.target.files?.[0])} className="control text-[13px]" />
          <span className="text-xs text-ink-3">{t('dataio.columns', { cols: COLS[kind] })}</span>
        </label>
        <ErrorText error={send.error} />
        {counts && (
          <dl className="grid grid-cols-3 gap-3">
            {counts.map((k) => (
              <div key={k} className="rounded-lg border border-line px-3 py-2">
                <dt className="text-xs text-ink-3">{t(`dataio.${k}`)}</dt>
                <dd data-testid={`${kind}-${k}`} className="text-lg tabular text-ink">{result[k]}</dd>
              </div>
            ))}
          </dl>
        )}
        {result && result.errors.length > 0 && (
          <ul className="max-h-64 overflow-auto rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">
            {result.errors.map((e) => (
              <li key={e.row} className="flex gap-3 py-0.5"><Mono className="shrink-0 text-bad">{t('dataio.row', { n: e.row })}</Mono><span>{e.message}</span></li>
            ))}
          </ul>
        )}
        <div className="flex items-center gap-3">
          <Button variant="primary" disabled={!file || !result || result.errors.length > 0 || result.saved || send.isPending}
            onClick={() => file && send.mutate({ f: file, dry: false })}>{t(`dataio.${kind}Save`)}</Button>
          {result?.saved && <span className="text-[13px] text-ok">{t('dataio.saved')}</span>}
        </div>
      </div>
    </Card>
  )
}
