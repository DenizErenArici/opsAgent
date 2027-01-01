import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Undo2, UserMinus, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Tour } from '../components/Tour'
import { useMe } from '../session'
import type { Role, Team } from '../types'
import { Button, Card, ErrorText, Field, Loader, Mono, MoreMenu, PageHeader, SidePanel, cn, when } from '../ui'

// Azdan çoğa: her rol bir öncekinin yaptığını da yapar (app/api/deps.py::require).
const ROLES: Role[] = ['VIEWER', 'AGENT', 'APPROVER', 'OWNER']
const DEMO_DOMAIN = '@demo.invalid'

// Sadece sahip (sunucu da 403 verir). Son sahibin korunması sunucuda; reddedilirse mesajı gösterilir.
export default function TeamSettings() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const me = useMe().data
  const q = useQuery({ queryKey: ['team'], queryFn: () => api.get<Team>('/team') })
  const [inviting, setInviting] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['team'] })
  const change = useMutation({
    mutationFn: ({ op, id, role }: { op: 'role' | 'remove' | 'revoke'; id: number; role?: Role }) =>
      op === 'role' ? api.patch(`/team/members/${id}`, { role })
        : op === 'remove' ? api.del(`/team/members/${id}`) : api.del(`/team/invites/${id}`),
    onSettled: () => void refresh(), // reddedilse de seçim kutusu sunucudaki role dönsün
  })

  return (
    <>
      <PageHeader title={t('team.title')} meta={t('team.hint')} actions={<>
        <Button data-tour="invite" variant="primary" onClick={() => setInviting(true)}><UserPlus strokeWidth={1.5} />{t('team.invite')}</Button>
        <Tour name="team" ready={q.isSuccess} />
      </>} />
      <dl className="mb-6 grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
        {ROLES.map((r) => (
          <div key={r} className="bg-card px-4 py-3.5">
            <dt className="text-[13px] font-medium text-ink">{t(`role.${r}`)}</dt>
            <dd className="mt-0.5 text-xs leading-4 text-ink-3">{t(`team.can.${r}`)}</dd>
          </div>
        ))}
      </dl>
      <Card tour="list" title={t('team.members')} actions={q.data && <Mono>{q.data.members.length}</Mono>}>
        <div className="px-5 empty:hidden"><ErrorText error={change.error} /></div>
        <Loader q={q}>{(d) => (
          <ul>
            {d.members.map((m) => (
              <li key={m.user_id} className={ROW}>
                <Avatar email={m.email} />
                <span className="min-w-0 flex-1 basis-48">
                  <span className="block truncate text-sm text-ink">{m.email}{m.user_id === me?.user_id && <span className="ml-2 text-xs text-ink-3">{t('team.you')}</span>}</span>
                  <span className="text-xs text-ink-3">{t('team.joined', { at: when(m.joined_at) })}</span>
                </span>
                <select aria-label={t('team.roleOf', { email: m.email })} value={m.role} disabled={change.isPending}
                  onChange={(e) => change.mutate({ op: 'role', id: m.user_id, role: e.target.value as Role })} className="control w-36">
                  {ROLES.map((r) => <option key={r} value={r}>{t(`role.${r}`)}</option>)}
                </select>
                <span className="w-9">
                  {m.user_id !== me?.user_id && (
                    <MoreMenu label={t('team.moreOf', { email: m.email })} items={[{ label: t('team.remove'), icon: UserMinus, confirm: {
                      title: t('team.removeTitle'), description: t('team.removeConfirm', { email: m.email }), confirmLabel: t('team.remove'), tone: 'danger',
                      onConfirm: () => change.mutate({ op: 'remove', id: m.user_id }),
                    } }]} />
                  )}
                </span>
              </li>
            ))}
            {d.invites.map((i) => (
              <li key={`i${i.id}`} className={ROW}>
                <Avatar email={i.email} waiting />
                <span className="min-w-0 flex-1 basis-48">
                  <span className="block truncate text-sm text-ink-2">{i.email}</span>
                  <span className="text-xs text-wait">{t('team.waiting')}</span>
                  <span className="text-xs text-ink-3"> · {t('team.expires', { at: when(i.expires_at) })}</span>
                </span>
                <span className="w-36 px-3 text-[13px] text-ink-2">{t(`role.${i.role}`)}</span>
                <span className="w-9">
                  <MoreMenu label={t('team.moreOf', { email: i.email })} items={[{ label: t('team.revoke'), icon: Undo2, confirm: {
                    title: t('team.revokeTitle'), description: t('team.revokeConfirm', { email: i.email }), confirmLabel: t('team.revoke'), tone: 'danger',
                    onConfirm: () => change.mutate({ op: 'revoke', id: i.id }),
                  } }]} />
                </span>
              </li>
            ))}
          </ul>
        )}</Loader>
      </Card>
      {inviting && <InvitePanel demo={me?.tenant_kind === 'DEMO'} onClose={() => setInviting(false)} onSent={() => { setInviting(false); void refresh() }} />}
    </>
  )
}

const ROW = 'flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-5 py-3 last:border-b-0'

function Avatar({ email, waiting }: { email: string; waiting?: boolean }) {
  return <span aria-hidden className={cn('grid size-9 shrink-0 place-items-center rounded-full text-[13px] font-medium uppercase', waiting ? 'border border-dashed border-line-strong text-ink-3' : 'bg-accent-soft text-accent-ink')}>{email[0]}</span>
}

// Demoda sadece ad yazılır, sunucu da @demo.invalid dışını reddeder: demo gerçek bir kişinin adresiyle hesap açamasın.
function InvitePanel({ demo, onClose, onSent }: { demo: boolean; onClose: () => void; onSent: () => void }) {
  const { t } = useTranslation()
  const [role, setRole] = useState<Role>('AGENT')
  const invite = useMutation({
    mutationFn: (who: string) => api.post('/team/invites', { email: demo ? who.toLowerCase() + DEMO_DOMAIN : who, role }),
    onSuccess: onSent,
  })
  return (
    <SidePanel title={t('team.invite')} hint={demo ? t('demo.inviteNote') : t('team.inviteHint')} submitLabel={t('team.send')} busy={invite.isPending} error={invite.error}
      onSubmit={(e) => invite.mutate(new FormData(e.currentTarget).get('who') as string)} onClose={onClose}>
      {demo ? (
        <div className="flex items-end gap-2">
          <div className="min-w-0 flex-1"><Field label={t('team.name')}><input name="who" required pattern="[A-Za-z0-9._\-]{1,40}" maxLength={40} className="control" /></Field></div>
          <Mono className="pb-2.5 text-ink-2">{DEMO_DOMAIN}</Mono>
        </div>
      ) : (
        <Field label={t('team.email')}><input name="who" type="email" required maxLength={254} className="control" /></Field>
      )}
      <fieldset>
        <legend className="mb-2 text-[13px] font-medium text-ink">{t('team.role')}</legend>
        <div className="flex flex-col gap-2">
          {ROLES.map((r) => (
            <label key={r} className={cn('flex items-start gap-3 rounded-lg border px-3 py-2.5 text-[13px]', role === r ? 'border-accent bg-accent-soft' : 'border-line hover:bg-raised/60')}>
              <input type="radio" name="role" className="mt-0.5" aria-label={t(`role.${r}`)} checked={role === r} onChange={() => setRole(r)} />
              <span><span className="block font-medium text-ink">{t(`role.${r}`)}</span><span className="text-xs text-ink-2">{t(`team.can.${r}`)}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
    </SidePanel>
  )
}
