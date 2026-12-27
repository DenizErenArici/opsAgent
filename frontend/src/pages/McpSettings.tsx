import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { humanize } from '../text'
import type { McpServer } from '../types'
import { Button, Card, ConfirmButton, Empty, ErrorText, Field, Loader, Mono, PageHeader, when } from '../ui'

const MAX_TOOLS = 8 // app/services/mcp_servers.py::MAX_TOOLS

// Sadece sahip (sunucu da 403 verir). Token sadece bağlarken ve yenilerken döner: sayfa yenilenince kaybolur.
export default function McpSettings() {
  return <DemoNote kind="egress"><McpSettingsPage /></DemoNote>
}

function McpSettingsPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['mcp-servers'], queryFn: () => api.get<McpServer[]>('/mcp-servers') })
  const [label, setLabel] = useState('')
  const [url, setUrl] = useState('')
  const [auth, setAuth] = useState<McpServer['auth']>('token')
  const [token, setToken] = useState<string | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['mcp-servers'] })

  const create = useMutation({
    mutationFn: () => api.post<McpServer & { token: string | null }>('/mcp-servers', { label, url, auth }),
    onSuccess: (srv) => { setToken(srv.token); setLabel(''); setUrl(''); void refresh() },
  })
  const act = useMutation({
    mutationFn: async ({ srv, op }: { srv: McpServer; op: 'refresh' | 'toggle' | 'rotate' | 'delete' }) => {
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
  const submit = (e: FormEvent) => { e.preventDefault(); create.mutate() }

  return (
    <>
      <PageHeader title={t('mcp.title')} meta={t('mcp.hint')} />
      <ol className="mb-6 flex flex-wrap gap-x-6 gap-y-2 text-[13px] text-ink-2">
        {(t('mcp.steps', { returnObjects: true }) as string[]).map((step, i) => (
          <li key={step} className="inline-flex items-center gap-2">
            <span aria-hidden className="inline-flex size-5 items-center justify-center rounded-full bg-raised font-mono text-[11px] text-ink-2">{i + 1}</span>
            <span>{step}</span>
          </li>
        ))}
      </ol>
      <div className="grid gap-6">
        <Card title={t('mcp.new')}>
          <form onSubmit={submit} className="flex flex-col gap-4 p-5">
            <div className="grid gap-4 sm:grid-cols-[200px_minmax(0,1fr)]">
              <Field label={t('mcp.name')} hint={t('mcp.nameHint')}>
                <input required minLength={2} maxLength={40} value={label} onChange={(e) => setLabel(e.target.value)} className="control" />
              </Field>
              <Field label={t('mcp.url')}>
                <input type="url" required maxLength={500} placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} className="control font-mono text-[13px]" />
              </Field>
            </div>
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1.5 text-[13px] text-ink-2">{t('mcp.auth')}</legend>
              {(['token', 'none'] as const).map((a) => (
                <label key={a} className="inline-flex items-center gap-2 text-[13px] text-ink">
                  <input type="radio" name="auth" checked={auth === a} onChange={() => setAuth(a)} />
                  {t(a === 'token' ? 'mcp.authToken' : 'mcp.authNone')}
                </label>
              ))}
              {auth === 'none' && <p className="text-xs text-ink-3">{t('mcp.authNoneHint')}</p>}
            </fieldset>
            <div><Button type="submit" variant="primary" disabled={create.isPending}>{t('mcp.add')}</Button></div>
            <ErrorText error={create.error} />
          </form>
          {token && (
            <div className="border-t border-line bg-raised px-5 py-4">
              <p className="text-[13px] text-ink">{t('mcp.tokenTitle')}</p>
              <p className="mt-1 text-xs text-ink-3">{t('mcp.tokenOnce')}</p>
              <code className="mt-2 block rounded-lg border border-line bg-card px-3 py-2 font-mono text-[13px] break-all text-ink select-all">{token}</code>
            </div>
          )}
        </Card>

        <Card title={t('mcp.servers')}>
          <ErrorText error={act.error ?? tools.error} />
          <Loader q={list}>{(servers) => {
            if (servers.length === 0) return <Empty />
            const enabled = servers.reduce((n, s) => n + s.enabled_tools.length, 0)
            return (
              <>
                <p className="px-5 pt-3 text-xs text-ink-3">{t('mcp.count', { n: enabled, max: MAX_TOOLS })}</p>
                <ul>
                  {servers.map((srv) => (
                    <li key={srv.id} className="border-b border-line last:border-b-0">
                      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
                        <ServerName srv={srv} onSaved={refresh} />
                        <Mono className="min-w-0 flex-1 truncate text-ink-2">{srv.url}</Mono>
                        <span className="text-[13px] text-ink-3">{t(srv.auth === 'token' ? 'mcp.modeToken' : 'mcp.modeNone')}</span>
                        <span className="inline-flex items-center gap-1.5 text-[13px] text-ink-2">
                          <span aria-hidden className={`size-1.5 rounded-full ${srv.active ? 'bg-ok' : 'bg-ink-3'}`} />
                          {t(srv.active ? 'mcp.active' : 'mcp.inactive')}
                        </span>
                        <div className="flex flex-wrap gap-1">
                          <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ srv, op: 'refresh' })}>{t('mcp.refresh')}</Button>
                          <Button size="sm" variant="ghost" onClick={() => act.mutate({ srv, op: 'toggle' })}>{t(srv.active ? 'mcp.disable' : 'mcp.enable')}</Button>
                          {srv.auth === 'token' && (
                            <ConfirmButton size="sm" variant="ghost" title={t('mcp.rotateTitle')} description={t('mcp.rotateConfirm')}
                              confirmLabel={t('common.renew')} onConfirm={() => act.mutate({ srv, op: 'rotate' })}>{t('mcp.rotate')}</ConfirmButton>
                          )}
                          <ConfirmButton size="sm" variant="danger" tone="danger" title={t('mcp.deleteTitle')}
                            description={t('mcp.confirmDelete', { label: srv.label })} confirmLabel={t('common.delete')}
                            onConfirm={() => act.mutate({ srv, op: 'delete' })}>{t('mcp.delete')}</ConfirmButton>
                        </div>
                      </div>
                      <div className="border-t border-line bg-raised/50 px-5 py-3">
                        <p className="mb-2 text-xs text-ink-3">
                          {srv.last_checked_at ? t('mcp.checked', { at: when(srv.last_checked_at) }) : t('mcp.never')}
                          {srv.last_error && <span className="ml-2 text-bad">{srv.last_error}</span>}
                        </p>
                        {srv.tools.length > 0 && <p className="mb-2 text-[13px] text-ink-2">{t('mcp.toolsHint')}</p>}
                        {srv.tools.length > 0 && (
                          <ul className="flex flex-col gap-2">
                            {srv.tools.map((tool) => {
                              const on = srv.enabled_tools.includes(tool.name)
                              const names = on ? srv.enabled_tools.filter((n) => n !== tool.name) : [...srv.enabled_tools, tool.name]
                              return (
                                <li key={tool.name}>
                                  <label className="inline-flex items-start gap-2 text-[13px] text-ink">
                                    <input type="checkbox" className="mt-0.5" checked={on} disabled={tool.agent_name === null || tools.isPending}
                                      onChange={() => tools.mutate({ srv, names })} />
                                    <span className="flex flex-col">
                                      <span>{tool.description || humanize(tool.name)}</span>
                                      <Mono className="text-[11px]">{tool.name}</Mono>
                                    </span>
                                  </label>
                                  {tool.agent_name === null && <p className="ml-6 text-xs text-ink-3">{t('mcp.badName')}</p>}
                                  {tool.agent_name !== null && tool.read_only !== true && <p className="ml-6 text-xs text-wait">{t('mcp.notReadOnly')}</p>}
                                </li>
                              )
                            })}
                          </ul>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )
          }}</Loader>
        </Card>
      </div>
    </>
  )
}

/** Görünen ad + teknik ad; yerinde yeniden adlandırma (Enter kaydeder, Esc vazgeçer). Teknik ad değişmez. */
function ServerName({ srv, onSaved }: { srv: McpServer; onSaved: () => unknown }) {
  const { t } = useTranslation()
  const [draft, setDraft] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: (label: string) => api.patch<McpServer>(`/mcp-servers/${srv.id}`, { label }),
    onSuccess: () => { setDraft(null); void onSaved() },
  })
  if (draft === null) {
    return (
      <span className="flex items-baseline gap-2">
        <span className="text-[14px] font-medium text-ink">{srv.label}</span>
        <span title={t('mcp.technical')}><Mono>{srv.name}</Mono></span>
        <Button size="sm" variant="ghost" className="h-7 px-2" onClick={() => setDraft(srv.label)}>{t('mcp.rename')}</Button>
      </span>
    )
  }
  const submit = (e: FormEvent) => { e.preventDefault(); if (draft.trim() !== srv.label) save.mutate(draft.trim()); else setDraft(null) }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
      <input autoFocus required minLength={2} maxLength={40} value={draft} aria-label={t('mcp.labelBox')}
        onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') setDraft(null) }}
        className="control h-8 w-56" />
      <Button type="submit" size="sm" variant="primary" disabled={save.isPending}>{t('common.save')}</Button>
      <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>{t('common.cancel')}</Button>
      <ErrorText error={save.error} />
    </form>
  )
}
