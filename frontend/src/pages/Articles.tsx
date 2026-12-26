import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Article } from '../types'
import { Badge, Card, Empty, Loader, Mono, PageHeader, when } from '../ui'

export default function Articles() {
  const { t } = useTranslation()
  const me = useMe().data
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['articles'], queryFn: () => api.get<Article[]>('/articles') })
  return (
    <>
      <PageHeader
        title={t('articles.title')}
        meta={t('articles.hint')}
        actions={can(me, 'AGENT') && (
          <Link to="/articles/new" className="inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-hover">
            <Plus className="size-4" strokeWidth={1.5} />{t('articles.new')}
          </Link>
        )}
      />
      <Card>
        <Loader q={q}>
          {(rows) => rows.length === 0 ? <Empty /> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>{t('articles.titleField')}</th><th className="w-32">{t('articles.kind')}</th><th className="w-32">{t('articles.status')}</th><th className="w-40">{t('articles.updated')}</th></tr></thead>
                <tbody>
                  {rows.map((a) => (
                    <tr key={a.id} className="cursor-pointer" onClick={() => navigate(`/articles/${a.id}/edit`)}>
                      <td>
                        <Link to={`/articles/${a.id}/edit`} className="hover:text-accent" onClick={(e) => e.stopPropagation()}>{a.title}</Link>
                        <Mono className="ml-2">{a.slug}</Mono>
                        {a.source === 'CRAWL' && <span className="ml-2 text-xs text-ink-3">{t('articles.crawled')}</span>}
                      </td>
                      <td className="text-[13px] text-ink-2">{t(`articleKind.${a.kind}`)}</td>
                      <td><Badge value={a.status} group="articleStatus" /></td>
                      <td><Mono>{when(a.updated_at)}</Mono></td>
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
