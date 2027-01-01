import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, PenLine, Plug, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { Tour } from '../components/Tour'
import { humanize } from '../text'
import type { McpServer } from '../types'
import { Button, Card, Empty, ErrorText, Field, Flow, Loader, Mono, MoreMenu, PageHeader, SecretBox, SidePanel, Switch, cn, when } from '../ui'

const MAX_TOOLS = 8 // app/services/mcp_servers.py::MAX_TOOLS
type Op = 'refresh' | 'toggle' | 'rotate' | 'delete'

// Sadece sahip (sunucu da 403 verir). Token sadece bağlarken ve yenilerken döner: sayfa yenilenince kaybolur.
export default function McpSettings() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['mcp-servers'], queryFn: () => api.get<McpServer[]>('/mcp-servers') })
  const [adding, setAdding] = useState(false)
  const [token, setToken] = useState<string | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['mcp-servers'] })
  const act = useMutation({
    mutationFn: async ({ srv, op }: { srv: McpServer; op: Op }) => {
      if (op === 'refresh') return api.post(`/mcp-servers/${srv.id}/refresh`, {})
      if (op === 'toggle') return api.patch(`/mcp-servers/${srv.id}`, { active: !srv.active })
      if (op === 'rotate') return setToken((await api.post<{ token: string }>(`/mcp-servers/${srv.id}/rotate`, {})).token)
      return api.del(`/mcp-servers/${srv.id}`)
    },
    onSettled: () => void refresh(), // araç getirme hata verse de last_error kaydedildi: listeyi yenile
  })
  const tools = useMutation({
    mutationFn: ({ srv, names }: { srv: McpServer; names: string[] }) => api.put(`/mcp-servers/${srv.id}/tools`, { names }),
    onSettled: () => void refresh(),
  })

  return (
    <DemoNote kind="egress">
      <PageHeader title={t('mcp.title')} meta={t('mcp.hint')} actions={<>
        <Button data-tour="new" variant="primary" onClick={() => setAdding(true)}><Plus strokeWidth={1.5} />{t('mcp.new')}</Button>
        <Tour name="mcp" ready={list.isSuccess} />
      </>} />
      <Flow steps={(t('mcp.steps', { returnObjects: true }) as string[]).map((title) => ({ title }))} />
      {token && <SecretBox className="mb-6" title={t('mcp.tokenTitle')} hint={t('mcp.tokenOnce')} value={token} />}
      <ErrorText error={act.error ?? tools.error} />
      <div data-tour="list">
        <Loader q={list}>{(servers) => servers.length === 0 ? <Card><Empty icon={Plug} title={t('mcp.empty')}>{t('mcp.emptyText')}</Empty></Card> : (
          <>
            <p className="mb-3 text-[13px] text-ink-3">{t('mcp.count', { n: servers.reduce((n, s) => n + s.enabled_tools.length, 0), max: MAX_TOOLS })}</p>
            <div className="flex flex-col gap-4">
              {servers.map((srv) => (
                <Server key={srv.id} srv={srv} busy={act.isPending} onAct={(op) => act.mutate({ srv, op })} onRenamed={refresh}>
                  {(['read', 'write'] as const).map((kind) => {
                    const group = srv.tools.filter((x) => (x.read_only === true) === (kind === 'read'))
                    return group.length > 0 && (
                      <section key={kind}>
                        <h3 className={cn('text-[13px] font-medium', kind === 'write' ? 'text-wait' : 'text-ink')}>{t(`mcp.${kind}Tools`)}</h3>
                        <p className="mb-3 text-xs text-ink-3">{t(`mcp.${kind}Hint`)}</p>
                        <ul className="flex flex-col gap-3">
                          {group.map((tool) => {
                            const on = srv.enabled_tools.includes(tool.name)
                            const names = on ? srv.enabled_tools.filter((n) => n !== tool.name) : [...srv.enabled_tools, tool.name]
                            return (
                              <li key={tool.name}>
                                <label className="flex items-start gap-2.5 text-[13px] text-ink">
                                  <input type="checkbox" className="mt-0.5" checked={on} disabled={tool.agent_name === null || tools.isPending}
                                    onChange={() => tools.mutate({ srv, names })} />
                                  <span className="min-w-0"><span className="block">{tool.description || humanize(tool.name)}</span><Mono className="break-all">{tool.name}</Mono></span>
                                </label>
                                {tool.agent_name === null && <p className="ml-6 text-xs text-ink-3">{t('mcp.badName')}</p>}
                              </li>
                            )
                          })}
                        </ul>
                      </section>
                    )
                  })}
                </Server>
              ))}
            </div>
          </>
        )}</Loader>
      </div>
      {adding && <AddPanel onClose={() => setAdding(false)} onAdded={(tok) => { setToken(tok); setAdding(false); void refresh() }} />}
    </DemoNote>
  )
}

function Server({ srv, busy, onAct, onRenamed, children }:
  { srv: McpServer; busy: boolean; onAct: (op: Op) => void; onRenamed: () => unknown; children: ReactNode }) {
  const { t } = useTranslation()
  const [naming, setNaming] = useState(false)
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 border-b border-line px-5 py-4">
        <div className="min-w-0 flex-1 basis-64">
          {naming ? <Rename srv={srv} onDone={() => { setNaming(false); void onRenamed() }} onCancel={() => setNaming(false)} /> : (
            <h2 className="flex items-baseline gap-2 text-sm font-semibold">{srv.label}<span title={t('mcp.technical')}><Mono className="font-normal">{srv.name}</Mono></span></h2>
          )}
          <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-ink-3"><Mono className="break-all">{srv.url}</Mono><span>{t(srv.auth === 'token' ? 'mcp.modeToken' : 'mcp.modeNone')}</span></p>
        </div>
        <Switch label={t(srv.active ? 'mcp.active' : 'mcp.inactive')} checked={srv.active} disabled={busy} onChange={() => onAct('toggle')} />
        <div className="flex items-center gap-1">
          <Button size="sm" disabled={busy} onClick={() => onAct('refresh')}>{t('mcp.refresh')}</Button>
          <MoreMenu size="sm" label={t('common.more')} items={[
            { label: t('mcp.rename'), icon: PenLine, onSelect: () => setNaming(true) },
            ...(srv.auth === 'token' ? [{ label: t('mcp.rotate'), icon: KeyRound, confirm: { title: t('mcp.rotateTitle'), description: t('mcp.rotateConfirm'), confirmLabel: t('common.renew'), onConfirm: () => onAct('rotate') } }] : []),
            { label: t('mcp.delete'), icon: Trash2, confirm: { title: t('mcp.deleteTitle'), description: t('mcp.confirmDelete', { label: srv.label }), confirmLabel: t('common.delete'), tone: 'danger', onConfirm: () => onAct('delete') } },
          ]} />
        </div>
      </div>
      <div className="px-5 py-4">
        {srv.tools.length > 0 && <div className="mb-4 grid gap-6 lg:grid-cols-2">{children}</div>}
        <p className="text-xs text-ink-3">
          {srv.last_checked_at ? t('mcp.checked', { at: when(srv.last_checked_at) }) : t('mcp.never')}
          {srv.last_error && <span className="mt-1 block break-words text-bad">{srv.last_error}</span>}
        </p>
      </div>
    </Card>
  )
}

function AddPanel({ onClose, onAdded }: { onClose: () => void; onAdded: (token: string | null) => void }) {
  const { t } = useTranslation()
  const [auth, setAuth] = useState<McpServer['auth']>('token')
  const create = useMutation({
    mutationFn: (f: FormData) => api.post<McpServer & { token: string | null }>('/mcp-servers', { label: f.get('label'), url: f.get('url'), auth }),
    onSuccess: (srv) => onAdded(srv.token),
  })
  return (
    <SidePanel title={t('mcp.new')} submitLabel={t('mcp.add')} busy={create.isPending} error={create.error}
      onSubmit={(e) => create.mutate(new FormData(e.currentTarget))} onClose={onClose}>
      <Field label={t('mcp.name')} hint={t('mcp.nameHint')}><input name="label" required minLength={2} maxLength={40} className="control" /></Field>
      <Field label={t('mcp.url')}><input name="url" type="url" required maxLength={500} placeholder="https://" className="control font-mono text-[13px]" /></Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-[13px] font-medium text-ink">{t('mcp.auth')}</legend>
        {(['token', 'none'] as const).map((a) => (
          <label key={a} className="inline-flex items-center gap-2 text-[13px] text-ink">
            <input type="radio" name="auth" checked={auth === a} onChange={() => setAuth(a)} />
            {t(a === 'token' ? 'mcp.authToken' : 'mcp.authNone')}
          </label>
        ))}
        {auth === 'none' && <p className="text-xs text-ink-3">{t('mcp.authNoneHint')}</p>}
      </fieldset>
    </SidePanel>
  )
}

/** Yerinde yeniden adlandırma (Enter kaydeder, Esc vazgeçer). Sadece görünen ad; teknik ad değişmez. */
function Rename({ srv, onDone, onCancel }: { srv: McpServer; onDone: () => void; onCancel: () => void }) {
  const { t } = useTranslation()
  const [draft, setDraft] = useState(srv.label)
  const save = useMutation({ mutationFn: (label: string) => api.patch<McpServer>(`/mcp-servers/${srv.id}`, { label }), onSuccess: onDone })
  const submit = (e: FormEvent) => { e.preventDefault(); if (draft.trim() !== srv.label) save.mutate(draft.trim()); else onCancel() }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
      <input autoFocus required minLength={2} maxLength={40} value={draft} aria-label={t('mcp.labelBox')}
        onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') onCancel() }} className="control h-8 w-56" />
      <Button type="submit" size="sm" variant="primary" disabled={save.isPending}>{t('common.save')}</Button>
      <Button size="sm" variant="ghost" onClick={onCancel}>{t('common.cancel')}</Button>
      <ErrorText error={save.error} />
    </form>
  )
}
