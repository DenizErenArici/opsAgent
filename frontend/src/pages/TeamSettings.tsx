import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { useMe } from '../session'
import type { Role, Team } from '../types'
import { Button, Card, ConfirmButton, Empty, ErrorText, Field, Loader, Mono, PageHeader, when } from '../ui'

const ROLES: Role[] = ['OWNER', 'APPROVER', 'AGENT', 'VIEWER']

// Sadece sahip (sunucu da 403 verir). Son sahibin korunması sunucuda; reddedilirse mesajı gösterilir.
export default function TeamSettings() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const me = useMe()
  const q = useQuery({ queryKey: ['team'], queryFn: () => api.get<Team>('/team') })
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<Role>('AGENT')
  // Demoda sadece ad yazılır, sunucu da @demo.invalid dışını reddeder: demo gerçek bir kişinin adresiyle hesap açamasın.
  const demo = me.data?.tenant_kind === 'DEMO'
  const DEMO_DOMAIN = '@demo.invalid'
  const refresh = () => qc.invalidateQueries({ queryKey: ['team'] })

  const invite = useMutation({
    mutationFn: () => api.post('/team/invites', { email: demo ? email + DEMO_DOMAIN : email, role }),
    onSuccess: () => { setEmail(''); void refresh() },
  })
  const change = useMutation({
    mutationFn: ({ op, id, role }: { op: 'role' | 'remove' | 'revoke'; id: number; role?: Role }) =>
      op === 'role' ? api.patch(`/team/members/${id}`, { role })
        : op === 'remove' ? api.del(`/team/members/${id}`) : api.del(`/team/invites/${id}`),
    onSettled: () => void refresh(), // reddedilse de seçim kutusu sunucudaki role dönsün
  })
  const submit = (e: FormEvent) => { e.preventDefault(); invite.mutate() }

  return (
    <>
      <PageHeader title={t('team.title')} meta={t('team.hint')} />
      <div className="grid gap-6">
        <Card title={t('team.invite')}>
          <form onSubmit={submit} className="flex flex-col gap-4 p-5">
            <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_200px]">
              {demo ? (
                <div className="flex items-end gap-2">
                  <div className="min-w-0 flex-1">
                    <Field label={t('team.name')}>
                      <input required pattern="[a-z0-9._\-]{1,40}" maxLength={40} value={email}
                        onChange={(e) => setEmail(e.target.value.toLowerCase())} className="control" />
                    </Field>
                  </div>
                  <Mono className="pb-2 text-ink-2">{DEMO_DOMAIN}</Mono>
                </div>
              ) : (
                <Field label={t('team.email')}>
                  <input type="email" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} className="control" />
                </Field>
              )}
              <Field label={t('team.role')}>
                <select value={role} onChange={(e) => setRole(e.target.value as Role)} className="control">
                  {ROLES.map((r) => <option key={r} value={r}>{t(`role.${r}`)}</option>)}
                </select>
              </Field>
            </div>
            <p className="text-xs text-ink-3">{demo ? t('demo.inviteNote') : t('team.inviteHint')}</p>
            <div><Button type="submit" variant="primary" disabled={invite.isPending}>{t('team.send')}</Button></div>
            <ErrorText error={invite.error} />
          </form>
        </Card>

        <Loader q={q}>{(d) => (
          <>
            <Card title={t('team.members')} actions={<Mono>{d.members.length}</Mono>}>
              <ErrorText error={change.error} />
              <ul>
                {d.members.map((m) => (
                  <li key={m.user_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-5 py-3 last:border-b-0">
                    <span className="min-w-0 flex-1 truncate text-sm text-ink">
                      {m.email}{m.user_id === me.data?.user_id && <span className="ml-2 text-xs text-ink-3">{t('team.you')}</span>}
                    </span>
                    <span className="text-xs text-ink-3">{t('team.joined', { at: when(m.joined_at) })}</span>
                    <select aria-label={t('team.roleOf', { email: m.email })} value={m.role} disabled={change.isPending}
                      onChange={(e) => change.mutate({ op: 'role', id: m.user_id, role: e.target.value as Role })} className="control h-8 w-36">
                      {ROLES.map((r) => <option key={r} value={r}>{t(`role.${r}`)}</option>)}
                    </select>
                    {m.user_id !== me.data?.user_id && (
                      <ConfirmButton size="sm" variant="danger" tone="danger" title={t('team.removeTitle')}
                        description={t('team.removeConfirm', { email: m.email })} confirmLabel={t('team.remove')}
                        onConfirm={() => change.mutate({ op: 'remove', id: m.user_id })}>{t('team.remove')}</ConfirmButton>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
            <Card title={t('team.pending')} actions={<Mono>{d.invites.length}</Mono>}>
              {d.invites.length === 0 ? <Empty>{t('team.noPending')}</Empty> : (
                <ul>
                  {d.invites.map((i) => (
                    <li key={i.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-5 py-3 last:border-b-0">
                      <span className="min-w-0 flex-1 truncate text-sm text-ink">{i.email}</span>
                      <span className="text-[13px] text-ink-2">{t(`role.${i.role}`)}</span>
                      <span className="text-xs text-ink-3">{t('team.expires', { at: when(i.expires_at) })}</span>
                      <ConfirmButton size="sm" variant="ghost" title={t('team.revokeTitle')}
                        description={t('team.revokeConfirm', { email: i.email })} confirmLabel={t('team.revoke')}
                        onConfirm={() => change.mutate({ op: 'revoke', id: i.id })}>{t('team.revoke')}</ConfirmButton>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}</Loader>
      </div>
    </>
  )
}
