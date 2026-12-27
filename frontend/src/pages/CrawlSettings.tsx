import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import type { CrawlSource } from '../types'
import { Badge, Button, Card, ErrorText, Field, Loader, Mono, PageHeader, when } from '../ui'

// Sadece sahip. Adres sunucuda SSRF kontrolünden geçer (app/core/egress.py); tarama worker'da (app/services/crawler.py).
export default function CrawlSettings() {
  return <DemoNote kind="egress"><CrawlSettingsPage /></DemoNote>
}

function CrawlSettingsPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['crawl'], queryFn: () => api.get<CrawlSource | null>('/crawl') })
  return (
    <>
      <PageHeader title={t('crawl.title')} meta={t('crawl.hint')} />
      <Loader q={q}>{(src) => <CrawlForm src={src} onSaved={(c) => qc.setQueryData(['crawl'], c)} />}</Loader>
    </>
  )
}

function CrawlForm({ src, onSaved }: { src: CrawlSource | null; onSaved: (c: CrawlSource) => void }) {
  const { t } = useTranslation()
  const [url, setUrl] = useState(src?.start_url ?? '')
  const [active, setActive] = useState(src?.active ?? true)
  const [maxPages, setMaxPages] = useState(src?.max_pages ?? 200)
  const [maxDepth, setMaxDepth] = useState(src?.max_depth ?? 3)
  const [interval, setDays] = useState(src?.interval_days ?? 7)
  const save = useMutation({
    mutationFn: () => api.put<CrawlSource>('/crawl', { start_url: url.trim(), active, max_pages: maxPages, max_depth: maxDepth, interval_days: interval }),
    onSuccess: onSaved,
  })
  const run = useMutation({ mutationFn: () => api.post<{ queued: boolean }>('/crawl/run', {}) })
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate() }
  const num = (set: (n: number) => void) => (e: { target: { value: string } }) => set(Number(e.target.value))

  return (
    <div className="grid gap-6">
      <Card title={t('crawl.settings')}>
        <form onSubmit={submit} className="flex flex-col gap-4 p-5">
          <Field label={t('crawl.url')} hint={t('crawl.urlHint')}>
            <input type="url" required aria-label={t('crawl.url')} value={url} onChange={(e) => setUrl(e.target.value)}
              placeholder="https://yardim.ornek.com/" className="control font-mono text-[13px]" />
          </Field>
          <div className="flex flex-wrap gap-4">
            <Field label={t('crawl.maxPages')}><input type="number" min={1} max={1000} value={maxPages} onChange={num(setMaxPages)} className="control w-28" /></Field>
            <Field label={t('crawl.maxDepth')}><input type="number" min={0} max={5} value={maxDepth} onChange={num(setMaxDepth)} className="control w-28" /></Field>
            <Field label={t('crawl.interval')}><input type="number" min={1} max={30} value={interval} onChange={num(setDays)} className="control w-28" /></Field>
          </div>
          <label className="inline-flex items-center gap-2 text-[13px] text-ink">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />{t('crawl.active')}
          </label>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={save.isPending}>{t('common.save')}</Button>
            {src && <Button type="button" disabled={run.isPending || !src.active} onClick={() => run.mutate()}>{t('crawl.run')}</Button>}
          </div>
          {run.isSuccess && <p className="text-[13px] text-ink-2">{t('crawl.queued')}</p>}
          <ErrorText error={save.error ?? run.error} />
        </form>
      </Card>

      {src?.last_started_at && (
        <Card title={t('crawl.last')}>
          <dl className="grid gap-x-8 gap-y-3 p-5 text-[13px] sm:grid-cols-[160px_minmax(0,1fr)]">
            <dt className="text-ink-3">{t('crawl.status')}</dt>
            <dd>{src.last_status ? <Badge value={src.last_status} group="crawlStatus" /> : '—'}</dd>
            <dt className="text-ink-3">{t('crawl.when')}</dt>
            <dd><Mono>{when(src.last_finished_at ?? src.last_started_at)}</Mono></dd>
            <dt className="text-ink-3">{t('crawl.pages')}</dt>
            <dd className="tabular text-ink-2">{t('crawl.summary', { seen: src.pages_seen, changed: src.pages_changed, removed: src.pages_removed })}</dd>
            {src.last_error && <><dt className="text-ink-3">{t('crawl.error')}</dt><dd className="font-mono text-xs break-words text-ink-2">{src.last_error}</dd></>}
          </dl>
        </Card>
      )}
    </div>
  )
}
