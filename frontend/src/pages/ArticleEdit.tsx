import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Article } from '../types'
import { Button, Card, ErrorText, Field, Loader, PageHeader } from '../ui'

const EMPTY: Omit<Article, 'id' | 'updated_at' | 'source' | 'source_url'> = { slug: '', title: '', body: '', kind: 'HELP', status: 'DRAFT' }

export default function ArticleEdit() {
  const id = useParams().id
  const q = useQuery({ queryKey: ['article', id], queryFn: () => api.get<Article>(`/articles/${id}`), enabled: !!id })
  if (!id) return <Form initial={EMPTY} />
  return <Loader q={q}>{(a) => <Form initial={a} id={a.id} />}</Loader>
}

function Form({ initial, id }: { initial: typeof EMPTY & Pick<Article, 'source' | 'source_url'>; id?: number }) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  // Kaydetme makalenin arama parçalarını da yeniler (indeksleme kuyrukta, app/services/docs.py).
  const save = useMutation({
    mutationFn: (body: typeof EMPTY) => (id ? api.put<Article>(`/articles/${id}`, body) : api.post<Article>('/articles', body)),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['articles'] }); navigate('/articles') },
  })
  const readOnly = !can(me, 'AGENT')
  // Taranan makalenin metni yardım merkezinden gelir: sadece durum değişir (sunucu da 409 ile korur).
  const crawled = initial.source === 'CRAWL'
  return (
    <>
      <PageHeader
        back={<Link to="/articles" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('articles.title')}</Link>}
        title={id ? initial.title : t('articles.new')}
        meta={readOnly ? t('articles.readOnly') : crawled ? t('articles.crawledHint', { url: initial.source_url }) : t('articles.reindexHint')}
      />
      <form onSubmit={(e) => {
        e.preventDefault()
        save.mutate(Object.fromEntries(new FormData(e.currentTarget)) as unknown as typeof EMPTY)
      }}>
        <fieldset disabled={readOnly || save.isPending} className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
          <Card>
            <div className="flex flex-col gap-4 p-5">
              <Field label={t('articles.titleField')}><input name="title" defaultValue={initial.title} readOnly={crawled} required maxLength={200} className="control" /></Field>
              <Field label={t('articles.body')} hint={t('articles.bodyHint')}>
                <textarea name="body" rows={20} defaultValue={initial.body} readOnly={crawled} required className="control font-mono text-[13px]" />
              </Field>
            </div>
          </Card>
          <Card>
            <div className="flex flex-col gap-4 p-5">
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
              {!readOnly && <Button type="submit" variant="primary">{t('common.save')}</Button>}
              <ErrorText error={save.error} />
            </div>
          </Card>
        </fieldset>
      </form>
    </>
  )
}
