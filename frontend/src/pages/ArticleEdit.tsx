import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Globe, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Article } from '../types'
import { useDeleteArticle } from './Articles'
import { Button, Card, ConfirmButton, ErrorText, Field, Loader, PageHeader, cn } from '../ui'

const EMPTY: Omit<Article, 'id' | 'updated_at' | 'source' | 'source_url'> = { slug: '', title: '', body: '', kind: 'HELP', status: 'DRAFT' }

export default function ArticleEdit() {
  const id = useParams().id
  const q = useQuery({ queryKey: ['article', id], queryFn: () => api.get<Article>(`/articles/${id}`), enabled: !!id })
  if (!id) return <Form initial={EMPTY} />
  return <Loader q={q}>{(a) => <Form initial={a} id={a.id} />}</Loader>
}

function Form({ initial, id }: { initial: typeof EMPTY & Partial<Pick<Article, 'source' | 'source_url' | 'updated_at'>>; id?: number }) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  // Kaydetme makalenin arama parçalarını da yeniler (indeksleme kuyrukta, app/services/docs.py).
  const save = useMutation({
    mutationFn: (body: typeof EMPTY) => (id ? api.put<Article>(`/articles/${id}`, { ...body, seen_updated_at: initial.updated_at }) : api.post<Article>('/articles', body)),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['articles'] }); navigate('/articles') },
  })
  const del = useDeleteArticle(() => navigate('/articles'))
  const readOnly = !can(me, 'AGENT')
  // Taranan makalenin metni yardım merkezinden gelir: sadece durum değişir (sunucu da 409 ile korur).
  const crawled = initial.source === 'CRAWL'
  return (
    <form className="max-w-4xl" onSubmit={(e) => {
      e.preventDefault()
      save.mutate(Object.fromEntries(new FormData(e.currentTarget)) as unknown as typeof EMPTY)
    }}>
      <PageHeader
        back={<Link to="/articles" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('articles.title')}</Link>}
        title={id ? initial.title : t('articles.new')}
        meta={t(readOnly ? 'articles.readOnly' : 'articles.reindexHint')}
        actions={!readOnly && <>
          {id && del.allowed(initial) && <ConfirmButton {...del.confirm({ id, title: initial.title })} disabled={del.remove.isPending}><Trash2 strokeWidth={1.5} />{t('common.delete')}</ConfirmButton>}
          <Button type="submit" variant="primary" disabled={save.isPending}>{t('common.save')}</Button>
        </>}
      />
      {crawled && (
        <p className="mb-4 flex items-start gap-2 rounded-lg border border-line bg-raised px-4 py-3 text-[13px] break-words text-ink-2">
          <Globe aria-hidden className="mt-0.5 size-4 shrink-0 text-ink-3" strokeWidth={1.5} /><span className="min-w-0">{t('articles.crawledHint', { url: initial.source_url })}</span>
        </p>
      )}
      <ErrorText error={save.error ?? del.remove.error} />
      <Card>
        <fieldset disabled={readOnly || save.isPending} className="flex flex-col gap-5 p-5 sm:p-6">
          <Field label={t('articles.titleField')}><input name="title" defaultValue={initial.title} readOnly={crawled} required maxLength={200} className="control" /></Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label={t('articles.slug')} hint="a-z, 0-9, -"><input name="slug" defaultValue={initial.slug} readOnly={crawled} required maxLength={100} pattern="[a-z0-9-]+" className="control font-mono text-[13px]" /></Field>
            <Field label={t('articles.kind')}>
              {crawled && <input type="hidden" name="kind" value={initial.kind} />}
              <select name={crawled ? undefined : 'kind'} disabled={crawled} defaultValue={initial.kind} className="control">
                <option value="HELP">{t('articleKind.HELP')}</option><option value="POLICY">{t('articleKind.POLICY')}</option>
              </select>
            </Field>
            <Field label={t('articles.status')}>
              <select name="status" defaultValue={initial.status} className="control">
                <option value="DRAFT">{t('articleStatus.DRAFT')}</option><option value="PUBLISHED">{t('articleStatus.PUBLISHED')}</option>
              </select>
            </Field>
          </div>
          <Body initial={initial.body} readOnly={crawled} />
        </fieldset>
      </Card>
    </form>
  )
}

/** Metin + kenarda ajanın kaynak numaraları (§n). Alttaki görünmez kopya kutuyu metin kadar uzatır ve § yerlerini belirler. */
function Body({ initial, readOnly }: { initial: string; readOnly: boolean }) {
  const { t } = useTranslation()
  const [body, setBody] = useState(initial)
  const font = 'py-3 pr-4 pl-14 text-sm leading-6 break-words whitespace-pre-wrap'
  return (
    <div>
      <label htmlFor="article-body" className="mb-1.5 flex flex-wrap items-baseline justify-between gap-x-4 text-[13px] font-medium text-ink">
        {t('articles.body')}<span className="text-xs font-normal text-ink-3">{t('articles.bodyHint')}</span>
      </label>
      <div className="relative min-h-80 overflow-hidden rounded-lg border border-line-strong bg-card focus-within:border-accent">
        <div aria-hidden className="absolute inset-y-0 left-0 w-11 border-r border-line bg-raised/60" />
        <div aria-hidden className={cn(font, 'relative')}>
          {sections(body).map(({ text, no }, i) => (
            <span key={i}>{no && <span data-section className="absolute left-0 w-11 text-center font-mono text-xs leading-6 text-accent-ink">§{no}</span>}<span className="invisible">{text}</span></span>
          ))}
          <span className="invisible">{'\n'}</span>
        </div>
        <textarea id="article-body" name="body" required readOnly={readOnly} value={body} onChange={(e) => setBody(e.target.value)}
          className={cn(font, 'absolute inset-0 size-full resize-none overflow-hidden bg-transparent text-ink outline-none')} />
      </div>
    </div>
  )
}

/** app/services/docs.py::split ile aynı kural: kısa paragraf sonrakiyle birleşir, uzun parça bölünür, sondaki kısa parça öncekine eklenir.
 *  Metni sırayla parçalar; no = bu yerde başlayan kaynağın numarası. */
export function sections(body: string): { text: string; no?: number }[] {
  const MIN = 200, MAX = 1200
  const out: { text: string; no?: number }[] = []
  let no = 1, buffer = '', start = -1, last = 0
  for (const text of body.split(/(\n\n)/)) {
    const para = text === '\n\n' ? '' : text.trim()
    // Baştaki boş satırlar ayrı: § metnin başladığı satırda dursun.
    const lead = para ? text.slice(0, text.indexOf(para)) : ''
    if (lead) out.push({ text: lead })
    out.push({ text: text.slice(lead.length) })
    if (!para) continue
    if (!buffer) { start = out.length - 1; buffer = para } else buffer += `\n\n${para}`
    if (buffer.length >= MIN) {
      out[start].no = no
      no += Math.ceil(buffer.length / MAX)
      last = buffer.length % MAX || MAX
      buffer = ''
    }
  }
  if (buffer && !(last && last + buffer.length < MAX)) out[start].no = no
  return out
}
