import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Forward, PenLine, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import { DemoNote } from '../components/DemoNote'
import { Tour } from '../components/Tour'
import type { MailRule } from '../types'
import { Button, Card, Empty, ErrorText, Field, Flow, Loader, MoreMenu, NextStep, PageHeader, SidePanel, Switch, Tag } from '../ui'

const split = (v: string) => v.split(/[\s,;]+/).filter(Boolean)

// Sadece sahip (sunucu da 403 verir). Adresleri insan yazar; ajan sadece kuralın adını ve açıklamasını görür.
export default function MailRules() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['mail-rules'], queryFn: () => api.get<MailRule[]>('/mail-rules') })
  const [panel, setPanel] = useState<MailRule | 'new' | null>(null)
  const [saved, setSaved] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['mail-rules'] })
  const toggle = useMutation({
    mutationFn: ({ id, created_at: _, ...r }: MailRule) => api.put(`/mail-rules/${id}`, { ...r, active: !r.active }),
    onSettled: refresh,
  })
  const remove = useMutation({ mutationFn: (id: number) => api.del(`/mail-rules/${id}`), onSuccess: refresh })
  const add = <Button data-tour="new" variant="primary" onClick={() => setPanel('new')}><Plus strokeWidth={1.5} />{t('mail.new')}</Button>

  return (
    <DemoNote kind="mail">
      <PageHeader title={t('mail.title')} meta={t('mail.hint')} actions={<>{add}<Tour name="mail" ready={list.isSuccess} /></>} />
      <Flow steps={[
        { title: t('mail.flow.in'), text: t('mail.flow.inText') },
        { title: t('mail.flow.pick'), text: t('mail.flow.pickText'), tone: 'accent' },
        { title: t('mail.flow.approve'), text: t('mail.flow.approveText'), tone: 'wait' },
        { title: t('mail.flow.out'), text: t('mail.flow.outText') },
      ]} />
      {saved && <NextStep to="/mail" label={t('nav.mailInbox')} className="mb-6">{t('mail.savedNext')}</NextStep>}
      <Card tour="list">
        <div className="px-5 empty:hidden"><ErrorText error={toggle.error ?? remove.error} /></div>
        <Loader q={list}>{(rules) => rules.length === 0 ? <Empty icon={Forward} title={t('mail.empty')}>{t('mail.emptyText')}</Empty> : (
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>{t('mail.rule')}</th><th>{t('mail.recipients')}</th><th>CC</th><th className="w-16">{t('mail.active')}</th><th className="w-14"><span className="sr-only">{t('common.more')}</span></th></tr></thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.id}>
                    <td className="min-w-64"><p className="font-medium text-ink">{r.name}</p><p className="text-[13px] leading-5 text-ink-3">{r.description}</p></td>
                    <td><Addresses list={r.recipients} /></td>
                    <td><Addresses list={r.cc} /></td>
                    <td><Switch hideLabel label={t('mail.activeOf', { name: r.name })} checked={r.active} disabled={toggle.isPending} onChange={() => toggle.mutate(r)} /></td>
                    <td>
                      <MoreMenu label={t('common.more')} items={[
                        { label: t('common.edit'), icon: PenLine, onSelect: () => setPanel(r) },
                        { label: t('common.delete'), icon: Trash2, confirm: { title: t('mail.deleteTitle'), description: t('mail.deleteText', { name: r.name }), confirmLabel: t('common.delete'), tone: 'danger', onConfirm: () => remove.mutate(r.id) } },
                      ]} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}</Loader>
      </Card>
      <p className="mt-4 text-[13px] text-ink-3">{t('mail.noRuleNote')} <Link to="/mail?filter=noRule" className="text-accent-ink hover:underline">{t('mail.noRuleLink')}</Link></p>
      {panel && <RulePanel rule={panel === 'new' ? null : panel} onClose={() => setPanel(null)} onSaved={() => { setSaved(panel === 'new'); setPanel(null); void refresh() }} />}
    </DemoNote>
  )
}

function Addresses({ list }: { list: string[] }) {
  return list.length === 0 ? <span className="text-ink-3">—</span>
    : <span className="flex flex-wrap gap-1">{list.map((a) => <Tag key={a} mono>{a}</Tag>)}</span>
}

function RulePanel({ rule, onClose, onSaved }: { rule: MailRule | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useTranslation()
  const save = useMutation({
    mutationFn: (f: FormData) => {
      const text = (k: string) => String(f.get(k) ?? '')
      const body = { name: text('name'), description: text('description'), recipients: split(text('recipients')), cc: split(text('cc')), active: rule?.active ?? true }
      return rule ? api.put<MailRule>(`/mail-rules/${rule.id}`, body) : api.post<MailRule>('/mail-rules', body)
    },
    onSuccess: onSaved,
  })
  return (
    <SidePanel title={rule ? t('mail.edit', { name: rule.name }) : t('mail.new')} submitLabel={t(rule ? 'common.save' : 'mail.add')}
      busy={save.isPending} error={save.error} onSubmit={(e) => save.mutate(new FormData(e.currentTarget))} onClose={onClose}>
      <Field label={t('mail.name')}>
        <input name="name" required maxLength={60} placeholder={t('mail.namePh')} defaultValue={rule?.name} className="control" />
      </Field>
      <Field label={t('mail.description')} hint={t('mail.descriptionHint')}>
        <textarea name="description" required maxLength={500} rows={3} placeholder={t('mail.descriptionPh')} defaultValue={rule?.description} className="control" />
      </Field>
      <Field label={t('mail.recipients')} hint={t('mail.recipientsHint')}>
        <input name="recipients" required placeholder="muhasebe@sirket.com" defaultValue={rule?.recipients.join(', ')} className="control font-mono text-[13px]" />
      </Field>
      <Field label={t('mail.cc')}>
        <input name="cc" defaultValue={rule?.cc.join(', ')} className="control font-mono text-[13px]" />
      </Field>
    </SidePanel>
  )
}
