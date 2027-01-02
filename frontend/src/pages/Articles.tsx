import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, FileUp, Plus, Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Article } from '../types'
import { Badge, Card, Empty, ErrorText, Loader, Mono, MoreMenu, PageHeader, Tag, when } from '../ui'

/** Listede ve makale sayfasında aynı silme + onay metni. Taranan makalede yok: sonraki tarama geri getirirdi (sunucu 409). */
export function useDeleteArticle(onDone?: () => void) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const remove = useMutation({
    mutationFn: (id: number) => api.del(`/articles/${id}`),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['articles'] }); onDone?.() },
  })
  return {
    remove,
    allowed: (a: Pick<Article, 'source'>) => can(me, 'APPROVER') && a.source !== 'CRAWL',
    confirm: (a: Pick<Article, 'id' | 'title'>) => ({ title: t('articles.deleteTitle'), description: t('articles.deleteText', { title: a.title }),
      confirmLabel: t('common.delete'), tone: 'danger' as const, onConfirm: () => remove.mutate(a.id) }),
  }
}

export default function Articles() {
  const { t } = useTranslation()
  const me = useMe().data
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['articles'], queryFn: () => api.get<Article[]>('/articles') })
  const del = useDeleteArticle()
  const add = can(me, 'AGENT') && (
    <Link to="/articles/new" className="inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-hover">
      <Plus className="size-4" strokeWidth={1.5} />{t('articles.new')}
    </Link>
  )
  const upload = can(me, 'OWNER') && (
    <Link to="/settings/data?tab=articles" className="inline-flex h-9 items-center gap-2 rounded-lg border border-line bg-card px-4 text-sm font-medium text-ink transition-colors duration-150 hover:bg-raised">
      <FileUp className="size-4" strokeWidth={1.5} />{t('articles.upload')}
    </Link>
  )
  return (
    <>
      <PageHeader title={t('articles.title')} meta={t('articles.hint')} actions={<>{upload}{add}</>} />
      <ErrorText error={del.remove.error} />
      <Card>
        <Loader q={q}>
          {(rows) => rows.length === 0 ? <Empty icon={BookOpen} title={t('articles.empty')} action={add}>{t('articles.emptyText')}</Empty> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>{t('articles.titleField')}</th><th className="w-32">{t('articles.kind')}</th><th className="w-32">{t('articles.status')}</th><th className="w-40">{t('articles.updated')}</th><th className="w-14"><span className="sr-only">{t('common.more')}</span></th></tr></thead>
                <tbody>
                  {rows.map((a) => (
                    <tr key={a.id} className="cursor-pointer" onClick={() => navigate(`/articles/${a.id}/edit`)}>
                      <td className="min-w-64 py-2.5">
                        <span className="flex flex-wrap items-center gap-2">
                          <Link to={`/articles/${a.id}/edit`} className="font-medium text-ink hover:text-accent-ink" onClick={(e) => e.stopPropagation()}>{a.title}</Link>
                          {a.source === 'CRAWL' && <Tag>{t('articles.crawled')}</Tag>}
                        </span>
                        <Mono className="block">{a.slug}</Mono>
                      </td>
                      <td className="text-[13px] text-ink-2">{t(`articleKind.${a.kind}`)}</td>
                      <td><Badge chip value={a.status} group="articleStatus" /></td>
                      <td><Mono className="whitespace-nowrap">{when(a.updated_at)}</Mono></td>
                      <td onClick={(e) => e.stopPropagation()}>{del.allowed(a) && <MoreMenu size="sm" label={t('common.more')} items={[{ label: t('common.delete'), icon: Trash2, confirm: del.confirm(a), disabled: del.remove.isPending }]} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loader>
      </Card>
    </>
  )
}
