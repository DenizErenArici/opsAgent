import { useQuery } from '@tanstack/react-query'
import { BookOpen, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Article } from '../types'
import { Badge, Card, Empty, Loader, Mono, PageHeader, Tag, when } from '../ui'

export default function Articles() {
  const { t } = useTranslation()
  const me = useMe().data
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['articles'], queryFn: () => api.get<Article[]>('/articles') })
  const add = can(me, 'AGENT') && (
    <Link to="/articles/new" className="inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-hover">
      <Plus className="size-4" strokeWidth={1.5} />{t('articles.new')}
    </Link>
  )
  return (
    <>
      <PageHeader title={t('articles.title')} meta={t('articles.hint')} actions={add} />
      <Card>
        <Loader q={q}>
          {(rows) => rows.length === 0 ? <Empty icon={BookOpen} title={t('articles.empty')} action={add}>{t('articles.emptyText')}</Empty> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>{t('articles.titleField')}</th><th className="w-32">{t('articles.kind')}</th><th className="w-32">{t('articles.status')}</th><th className="w-40">{t('articles.updated')}</th></tr></thead>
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
