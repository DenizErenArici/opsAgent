import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import MailInbox from './MailInbox'
import MailRules from './MailRules'
import RunDetail from './RunDetail'

afterEach(() => vi.restoreAllMocks())

const rule = { id: 3, name: 'Muhasebe', description: 'Fatura mailleri', recipients: ['a@example.com'], cc: ['b@example.com'], active: true, created_at: '2026-12-23T10:00:00Z' }
const show = () => renderAt('/mail/rules', '/mail/rules', <MailRules />)

const inbox = () => renderAt('/mail', '/mail', <MailInbox />)
const mail = (ticket_id: number, state: string, run_id: string | null = null) => ({ ticket_id, state, run_id, sender: 'ayse@example.com', sender_name: 'Ayşe',
  subject: `Konu ${ticket_id}`, body: 'Faturam nerede?', created_at: '2026-12-23T10:00:00Z' })

describe('mail yönlendirme', () => {
  it('kuralı virgülle ayrılmış adreslerle kaydeder', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mail-rules': [], 'POST /mail-rules': rule })
    show()
    await userEvent.click(screen.getByRole('button', { name: 'Kural ekle' }))
    await userEvent.type(await screen.findByLabelText('Kural adı'), 'Muhasebe')
    await userEvent.type(screen.getByLabelText(/Hangi mailler/), 'Fatura')
    await userEvent.type(screen.getByLabelText(/Alıcılar/), 'a@example.com, c@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Kuralı ekle' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual(
      { name: 'Muhasebe', description: 'Fatura', recipients: ['a@example.com', 'c@example.com'], cc: [], active: true }))
    expect(await screen.findByRole('link', { name: 'Gelen mailler' })).toHaveAttribute('href', '/mail')
  })

  it('kapatma diğer alanları korur, silme onay ister', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mail-rules': [rule], 'PUT /mail-rules/3': rule, 'DELETE /mail-rules/3': null })
    show()
    await userEvent.click(await screen.findByRole('switch', { name: 'Muhasebe açık' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual(
      { name: 'Muhasebe', description: 'Fatura mailleri', recipients: ['a@example.com'], cc: ['b@example.com'], active: false }))
    await userEvent.click(screen.getByRole('button', { name: 'Diğer işlemler' }))
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Sil' }))
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true))
  })

  it('deneme maili yan panelden gider ve listede seçilir', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mails': (n: number) => (n === 1 ? [] : [mail(9, 'NO_RUN')]), 'POST /mail-rules/try': { ticket_id: 9, run_id: 'r9' } })
    inbox()
    expect(await screen.findByText('Henüz mail gelmedi')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Deneme maili' }))
    await userEvent.type(await screen.findByLabelText('Gönderen adresi'), 'x@example.com')
    await userEvent.type(screen.getByLabelText('Mail metni'), 'Merhaba')
    await userEvent.click(screen.getByRole('button', { name: 'Maili gelmiş say' }))
    expect(await screen.findByRole('link', { name: 'Talebi aç' })).toHaveAttribute('href', '/tickets/9')
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ sender: 'x@example.com', body: 'Merhaba' })
  })

  it('süzgeç sayıları ve listesi; onay bekleyenin fişi, kuralsızın açıklaması', async () => {
    const action = { id: 'a1', run_id: 'r1', tool_name: 'forward_mail', args: { ticket_id: 9, rule: 'Muhasebe' }, reason: 'fatura', status: 'PENDING',
      external: true, decided_by: null, decided_at: null, decision_note: null, target: 'a@example.com', field: 'Mail iletme', old: '', new: 'Kural: Muhasebe' }
    mockApi({ '/me': me('APPROVER'), '/mails': [mail(9, 'PENDING', 'r1'), mail(8, 'NO_RULE', 'r2'), mail(7, 'EXECUTED', 'r3')],
      '/agent/runs/r1': { id: 'r1', answer: null, pending_actions: [action] }, '/agent/runs/r2': { id: 'r2', answer: 'Uyan kural yok.', pending_actions: [] } })
    inbox()
    expect(await screen.findByRole('button', { name: 'Onayla' })).toBeInTheDocument()  // ilk mail seçili, fişi açık
    expect(screen.queryByRole('button', { name: 'Deneme maili' })).toBeNull()           // sadece sahip
    await userEvent.click(screen.getByRole('button', { name: /^Kuralsız/ }))
    expect(screen.getByRole('button', { name: /^Kuralsız/ })).toHaveTextContent('1')
    expect(screen.queryByText('Konu 9')).toBeNull()
    expect(screen.getByText(/hiçbir kurala uymadı/)).toBeInTheDocument()
    expect(await screen.findByText(/Uyan kural yok\./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Onayla' })).toBeNull()
  })

  it('fiş alıcıları gösterir ve mailin geri alınamayacağını söyler', async () => {
    const action = { id: 'a1', run_id: 'r1', tool_name: 'forward_mail', args: { ticket_id: 9, rule: 'Muhasebe' }, reason: 'fatura', status: 'PENDING',
      external: true, decided_by: null, decided_at: null, decision_note: null, target: 'a@example.com', field: 'Mail iletme', old: '', new: 'Kural: Muhasebe' }
    mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': { id: 'r1', question: 'ilet', model: 'm', status: 'WAITING_APPROVAL', answer: null, started_by: 'mail',
      created_at: '2026-12-23T10:00:00Z', finished_at: null, failure_code: null, input_tokens: null, output_tokens: null, cost_usd: null, steps: [], pending_actions: [action] } })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('a@example.com')).toBeInTheDocument()
    expect(screen.getByText(/gönderilen mail geri alınamaz/)).toBeInTheDocument()
  })
})
