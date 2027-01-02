import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FileUp } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { ArticleImport as Result, ImportedFile } from '../types'
import { Button, Card, ErrorText, Spinner, Tag, cn } from '../ui'

const ACCEPT = '.docx,.pdf,.md,.markdown,.txt,.html,.htm'
const TYPES = ['Word (.docx)', 'PDF', 'Markdown', 'TXT', 'HTML']
const TONE = { created: 'text-ok', updated: 'text-wait', unchanged: 'text-ink-3', error: 'text-bad' } as const

// Her dosya bir makale (app/services/article_import.py). Seçince önizleme (dry_run), sonra aynı dosyalar kaydedilir.
// Okunamayan dosya ötekileri engellemez; yeni makale taslak olur, ajan yayınlanınca okur.
export default function ArticleImport() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [files, setFiles] = useState<File[]>([])
  const [result, setResult] = useState<Result | null>(null)
  const send = useMutation({
    mutationFn: ({ fs, dry }: { fs: File[]; dry: boolean }) => {
      const form = new FormData()
      fs.forEach((f) => form.append('files', f))
      return api.upload<Result>(`/import/articles?dry_run=${dry}`, form)
    },
    onSuccess: (r) => { setResult(r); if (r.saved) void qc.invalidateQueries({ queryKey: ['articles'] }) },
  })
  const pick = (list: FileList | null) => {
    const fs = [...(list ?? [])]
    setFiles(fs)
    setResult(null)
    if (fs.length) send.mutate({ fs, dry: true })
  }
  const todo = result?.files.filter((f) => f.outcome === 'created' || f.outcome === 'updated').length ?? 0
  return (
    <Card tour="files">
      <div className="p-5">
        <label className="relative flex flex-col items-center gap-1 rounded-xl border border-dashed border-line-strong bg-raised/40 px-6 py-10 text-center hover:bg-raised has-focus-visible:outline-2 has-focus-visible:outline-accent">
          <FileUp aria-hidden className="mb-2 size-6 text-ink-3" strokeWidth={1.5} />
          <span className="text-sm font-medium text-ink">{files.length ? t('dataio.art.picked', { n: files.length }) : t('dataio.art.pick')}</span>
          <span className="text-[13px] text-ink-3">{t(files.length ? 'dataio.change' : 'dataio.art.drop')}</span>
          <input type="file" multiple accept={ACCEPT} aria-label={t('dataio.art.pick')} onChange={(e) => pick(e.target.files)} className="absolute inset-0 cursor-pointer opacity-0" />
        </label>
        <p className="mt-4 flex flex-wrap items-center gap-1.5 text-xs text-ink-3"><span className="mr-1">{t('dataio.art.types')}</span>{TYPES.map((x) => <Tag key={x}>{x}</Tag>)}</p>
        <p className="mt-2 text-xs text-ink-3">{t('dataio.art.limits')}</p>
        {send.isPending && <p className="mt-4"><Spinner label={t('dataio.art.reading')} /></p>}
        <ErrorText error={send.error} />
      </div>
      {result && <ul className="divide-y divide-line border-y border-line">{result.files.map((f, i) => <Row key={i} f={f} saved={result.saved} />)}</ul>}
      <div className="flex flex-wrap items-center justify-end gap-3 px-5 py-4">
        {result?.saved && <span role="status" className="text-[13px] text-ok">{t('dataio.art.saved')}</span>}
        {result?.saved && <Link to="/articles" className="text-[13px] font-medium text-accent-ink hover:underline">{t('nav.articles')}</Link>}
        <Button variant="primary" disabled={todo === 0 || result?.saved || send.isPending} onClick={() => send.mutate({ fs: files, dry: false })}>
          {todo ? t('dataio.art.save', { n: todo }) : t('dataio.art.saveNone')}
        </Button>
      </div>
    </Card>
  )
}

function Row({ f, saved }: { f: ImportedFile; saved: boolean }) {
  const { t } = useTranslation()
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="min-w-0 text-sm font-medium break-words text-ink">
          {saved && f.article_id ? <Link to={`/articles/${f.article_id}/edit`} className="hover:underline">{f.title}</Link> : f.title || f.name}
        </span>
        <span className={cn('text-[13px] font-medium', TONE[f.outcome])}>{t(`dataio.art.outcome.${f.outcome}`)}</span>
      </div>
      {f.title && <p className="mt-0.5 text-xs break-all text-ink-3">{f.name} · {t('dataio.art.paragraphs', { n: f.paragraphs })}</p>}
      {f.message && <p className="mt-1 text-[13px] text-bad">{f.message}</p>}
      {f.outcome === 'updated' && f.published && <p className="mt-1 text-[13px] text-wait">{t('dataio.art.live')}</p>}
      {f.excerpt && f.outcome !== 'error' && <p className="mt-2 line-clamp-3 text-[13px] whitespace-pre-line text-ink-2">{f.excerpt}</p>}
    </li>
  )
}
