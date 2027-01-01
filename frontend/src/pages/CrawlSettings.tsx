import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Globe } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { Tour } from '../components/Tour'
import type { CrawlSource } from '../types'
import { Badge, Button, Card, ErrorText, Field, Flow, Loader, Mono, NextStep, PageHeader, Spinner, Switch, when } from '../ui'

// Sadece sahip. Adres sunucuda SSRF kontrolünden geçer (app/core/egress.py); tarama worker'da (app/services/crawler.py).
export default function CrawlSettings() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  // "Şimdi tara" anındaki son bitiş zamanı: değişene kadar sorulur, sonra sonuç ve makale bağlantısı çıkar.
  const [from, setFrom] = useState<string | null>()
  const q = useQuery({
    queryKey: ['crawl'], queryFn: () => api.get<CrawlSource | null>('/crawl'),
    refetchInterval: (query) => (from !== undefined && query.state.data?.last_finished_at === from ? 3000 : false),
  })
  const scan = from === undefined ? 'idle' : q.data?.last_finished_at === from ? 'waiting' : 'done'
  return (
    <DemoNote kind="egress">
      <PageHeader title={t('crawl.title')} meta={t('crawl.hint')} actions={<Tour name="crawl" ready={q.isSuccess} />} />
      <Flow steps={(['save', 'scan', 'cite'] as const).map((k) => ({ title: t(`crawl.flow.${k}`), text: t(`crawl.flow.${k}Text`) }))} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="flex flex-col gap-4">
        {scan === 'done' && <NextStep to="/articles" label={t('crawl.openArticles')}>{t('crawl.done')}</NextStep>}
        <Loader q={q}>{(src) => (
          <>
            {src && <Source src={src} waiting={scan === 'waiting'} onQueued={() => setFrom(src.last_finished_at ?? null)} />}
            <Settings src={src} onSaved={(c) => qc.setQueryData(['crawl'], c)} />
          </>
        )}</Loader>
      </div>
      <Rules />
      </div>
    </DemoNote>
  )
}

/** Yeniden taramada makalelere ne olur (kurallar app/services/crawler.py'de). */
function Rules() {
  const { t } = useTranslation()
  return (
    <Card title={t('crawl.rules.title')}>
      <dl className="divide-y divide-line px-5">
        {(['changed', 'gone', 'down', 'hidden', 'edit'] as const).map((k) => (
          <div key={k} className="py-3.5">
            <dt className="text-[13px] font-medium text-ink">{t(`crawl.rules.${k}`)}</dt>
            <dd className="mt-0.5 text-[13px] leading-5 text-ink-3">{t(`crawl.rules.${k}Text`)}</dd>
          </div>
        ))}
      </dl>
    </Card>
  )
}

/** Bağlı site ve son taramanın sonucu. */
function Source({ src, waiting, onQueued }: { src: CrawlSource; waiting: boolean; onQueued: () => void }) {
  const { t } = useTranslation()
  const run = useMutation({ mutationFn: () => api.post<{ queued: boolean }>('/crawl/run', {}), onSuccess: onQueued })
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-4 p-5">
        <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-xl border border-line bg-raised text-ink-3"><Globe className="size-5" strokeWidth={1.5} /></span>
        <div className="min-w-0 flex-1 basis-60">
          <Mono className="block text-[13px] break-all text-ink">{src.start_url}</Mono>
          <p className="mt-1 text-xs text-ink-3">{src.active ? t('crawl.every', { n: src.interval_days }) : t('crawl.paused')}</p>
        </div>
        <Button variant="primary" disabled={run.isPending || waiting || !src.active} onClick={() => run.mutate()}>{t('crawl.run')}</Button>
      </div>
      <div className="border-t border-line px-5 py-4 text-[13px]">
        {waiting ? <Spinner label={t('crawl.queued')} /> : src.last_started_at ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            {src.last_status && <Badge chip value={src.last_status} group="crawlStatus" />}
            <span className="tabular text-ink-2">{t('crawl.summary', { seen: src.pages_seen, changed: src.pages_changed, removed: src.pages_removed })}</span>
            <Mono>{when(src.last_finished_at ?? src.last_started_at)}</Mono>
            {src.last_error && <p className="w-full font-mono text-xs break-words text-bad">{src.last_error}</p>}
          </div>
        ) : <p className="text-ink-3">{t('crawl.neverRun')}</p>}
        <ErrorText error={run.error} />
      </div>
    </Card>
  )
}

function Settings({ src, onSaved }: { src: CrawlSource | null; onSaved: (c: CrawlSource) => void }) {
  const { t } = useTranslation()
  const [active, setActive] = useState(src?.active ?? true)
  const save = useMutation({
    mutationFn: (f: FormData) => api.put<CrawlSource>('/crawl', {
      start_url: String(f.get('url')).trim(), active, max_pages: Number(f.get('max_pages')), max_depth: Number(f.get('max_depth')), interval_days: Number(f.get('interval')),
    }),
    onSuccess: onSaved,
  })
  return (
    <Card tour="settings" title={t(src ? 'crawl.settings' : 'crawl.connect')}>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate(new FormData(e.currentTarget)) }} className="flex flex-col gap-5 p-5">
        <Field label={t('crawl.url')} hint={t('crawl.urlHint')}>
          <input name="url" type="url" required aria-label={t('crawl.url')} defaultValue={src?.start_url} placeholder="https://yardim.ornek.com/" className="control font-mono text-[13px]" />
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label={t('crawl.maxPages')}><input name="max_pages" type="number" required min={1} max={1000} defaultValue={src?.max_pages ?? 200} className="control w-full" /></Field>
          <Field label={t('crawl.maxDepth')}><input name="max_depth" type="number" required min={0} max={5} defaultValue={src?.max_depth ?? 3} className="control w-full" /></Field>
          <Field label={t('crawl.interval')}><input name="interval" type="number" required min={1} max={30} defaultValue={src?.interval_days ?? 7} className="control w-full" /></Field>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Switch label={t('crawl.active')} checked={active} onChange={(e) => setActive(e.target.checked)} />
          <Button type="submit" variant={src ? 'secondary' : 'primary'} disabled={save.isPending}>{t('common.save')}</Button>
        </div>
        <ErrorText error={save.error} />
      </form>
    </Card>
  )
}
