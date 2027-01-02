import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download, FileUp } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { Tour } from '../components/Tour'
import type { ImportResult } from '../types'
import ArticleImport from './ArticleImport'
import { Button, Card, ErrorText, Flow, Mono, PageHeader, Segmented, Spinner, Tag } from '../ui'

const COLS = {
  plans: ['code', 'name', 'monthly_price', 'invoice_limit', 'user_limit', 'perks'],
  customers: ['email', 'company_name', 'contact_name', 'phone', 'plan_code'],
} as const
type Kind = keyof typeof COLS
const TABS = ['plans', 'customers', 'articles'] as const

// Sadece sahip. Dosya seçilince önizleme (dry_run), sonra aynı dosya kaydedilir; dışa aktarma düz bağlantı (çerez oturumu).
export default function DataIO() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()  // sekme adreste: Makaleler sayfasından doğrudan açılır
  const kind = TABS.find((k) => k === params.get('tab')) ?? 'plans'
  const flow = kind === 'articles' ? 'dataio.art.flow' : 'dataio.flow'
  return (
    <>
      <PageHeader title={t('dataio.title')} meta={t('dataio.hint')} actions={<Tour name="dataio" ready={true} />} />
      <Flow steps={(['pick', 'preview', 'save'] as const).map((k) => ({ title: t(`${flow}.${k}`), text: t(`${flow}.${k}Text`) }))} />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Segmented label={t('dataio.title')} value={kind} onChange={(k) => setParams(k === 'plans' ? {} : { tab: k }, { replace: true })} options={TABS.map((k) => ({ value: k, label: t(`dataio.${k}`) }))} />
        {kind !== 'articles' && <a href={`/api/v1/export/${kind}.csv`} className="inline-flex h-9 items-center gap-2 rounded-lg px-3 text-sm font-medium text-accent-ink hover:bg-raised">
          <Download className="size-4" strokeWidth={1.5} aria-hidden />{t(`dataio.${kind}Export`)}
        </a>}
      </div>
      {kind === 'articles' ? <ArticleImport /> : <Section key={kind} kind={kind} />}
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

  return (
    <Card tour="files">
      <div className="p-5">
        {/* Dosya kutusu tüm alanı kaplar (görünmez): tıklama ve sürükleyip bırakma tarayıcının kendi davranışı. */}
        <label className="relative flex flex-col items-center gap-1 rounded-xl border border-dashed border-line-strong bg-raised/40 px-6 py-10 text-center hover:bg-raised has-focus-visible:outline-2 has-focus-visible:outline-accent">
          <FileUp aria-hidden className="mb-2 size-6 text-ink-3" strokeWidth={1.5} />
          <span className="text-sm font-medium text-ink">{file ? file.name : t(`dataio.${kind}File`)}</span>
          <span className="text-[13px] text-ink-3">{t(file ? 'dataio.change' : 'dataio.drop')}</span>
          <input type="file" accept=".csv,text/csv" aria-label={t(`dataio.${kind}File`)} onChange={(e) => pick(e.target.files?.[0])} className="absolute inset-0 cursor-pointer opacity-0" />
        </label>
        <p className="mt-4 flex flex-wrap items-center gap-1.5 text-xs text-ink-3"><span className="mr-1">{t('dataio.columns')}</span>{COLS[kind].map((c) => <Tag key={c} mono>{c}</Tag>)}</p>
        {send.isPending && <p className="mt-4"><Spinner label={t('common.loading')} /></p>}
        <ErrorText error={send.error} />
      </div>
      {result && (
        <>
          <dl className="grid grid-cols-3 divide-x divide-line border-y border-line">
            {(['created', 'updated', 'unchanged'] as const).map((k) => (
              <div key={k} className="px-5 py-3">
                <dt className="text-xs text-ink-3">{t(`dataio.${k}`)}</dt>
                <dd data-testid={`${kind}-${k}`} className="text-xl font-semibold tabular text-ink">{result[k]}</dd>
              </div>
            ))}
          </dl>
          {result.errors.length > 0 && (
            <div className="border-b border-line px-5 py-4">
              <p className="mb-2 text-[13px] font-medium text-bad">{t('dataio.fixFirst')}</p>
              <ul className="max-h-64 overflow-auto text-[13px] text-ink-2">
                {result.errors.map((e) => <li key={e.row} className="flex gap-3 py-1"><Mono className="w-16 shrink-0 text-bad">{t('dataio.row', { n: e.row })}</Mono><span>{e.message}</span></li>)}
              </ul>
            </div>
          )}
        </>
      )}
      <div className="flex flex-wrap items-center justify-end gap-3 px-5 py-4">
        {result?.saved && <span role="status" className="text-[13px] text-ok">{t('dataio.saved')}</span>}
        {result?.saved && kind === 'plans' && <Link to="/plans" className="text-[13px] font-medium text-accent-ink hover:underline">{t('nav.plans')}</Link>}
        <Button variant="primary" disabled={!file || !result || result.errors.length > 0 || result.saved || send.isPending}
          onClick={() => file && send.mutate({ f: file, dry: false })}>{t(`dataio.${kind}Save`)}</Button>
      </div>
    </Card>
  )
}
