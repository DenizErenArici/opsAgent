import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import Agent from './Agent'
import RunDetail from './RunDetail'
import TicketDetail from './TicketDetail'

afterEach(() => vi.restoreAllMocks())

const who = me('AGENT').display
const action = { id: 'a1', run_id: 'r1', tool_name: 'update_ticket_status', reason: 'çözüldü', status: 'PENDING', decided_by: null,
  decided_at: null, decision_note: null, target: 'Talep #5', field: 'durum', old: 'OPEN', new: 'RESOLVED' }
const run = (extra = {}) => ({
  id: 'r1', question: 'Talep #5 taslak', model: 'qwen3:8b', status: 'WAITING_APPROVAL', answer: null, started_by: who,
  created_at: '2026-12-23T10:00:00Z', finished_at: null, failure_code: null, input_tokens: 10, output_tokens: 2, cost_usd: null,
  steps: [], pending_actions: [action], ...extra,
})
const show = () => renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
const confirm = async (button: string, note?: string) => {
  await userEvent.click(await screen.findByRole('button', { name: button }))
  const dialog = await screen.findByRole('alertdialog')
  if (note) await userEvent.type(within(dialog).getByRole('textbox'), note)
  await userEvent.click(within(dialog).getByRole('button', { name: button }))
}

describe('görevden vazgeçme', () => {
  it('onay penceresinden sonra gerekçeyle gider', async () => {
    const calls = mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run(), 'POST /agent/runs/r1/cancel': { question: 'x', ticket_id: null } })
    show()
    await confirm('Görevden vazgeç', 'yanlış talep')
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ note: 'yanlış talep' }))
  })

  it.each([
    ['başkasının görevi', run({ started_by: 'baska@example.com' })],
    ['onaylanmış işlem var', run({ pending_actions: [{ ...action, status: 'EXECUTED', decided_by: 'x' }] })],
    ['bitmiş görev', run({ status: 'DONE', pending_actions: [] })],
  ])('düğme çıkmaz: %s', async (_, r) => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': r })
    show()
    expect(await screen.findByRole('heading', { name: 'Talep #5 taslak' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Görevden vazgeç' })).toBeNull()
  })

  it('"Vazgeç ve düzenle" metni kutuya getirir, yeni görev aynı talebe bağlanır', async () => {
    const calls = mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run(), '/agent/runs': [], '/agent/suggestions': [],
      'POST /agent/runs/r1/cancel': { question: 'Talep #5 taslak', ticket_id: 5 }, 'POST /agent/runs': run({ id: 'r2' }) })
    renderAt('/agent/runs/r1', '*', (
      <Routes><Route path="/agent" element={<Agent />} /><Route path="/agent/runs/:id" element={<RunDetail />} /></Routes>))
    await confirm('Vazgeç ve düzenle')
    const box = await screen.findByRole('textbox', { name: 'Yeni görev' })
    expect(box).toHaveValue('Talep #5 taslak')
    await userEvent.type(box, ', kibar yaz')
    await userEvent.click(screen.getByRole('button', { name: 'Görevi başlat' }))
    await waitFor(() => expect(calls.filter((c) => c.method === 'POST')[1]?.body).toEqual({ question: 'Talep #5 taslak, kibar yaz', ticket_id: 5 }))
  })

  it('vazgeçilen görev kimin, ne zaman, neden vazgeçtiğini yazar', async () => {
    mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': run({ status: 'CANCELLED', pending_actions: [{ ...action, status: 'CANCELLED' }],
      cancelled: { by: who, at: '2026-12-23T10:05:00Z', note: 'yanlış talep' } }) })
    show()
    expect(await screen.findByText('yanlış talep')).toBeInTheDocument()
    expect(screen.getByText('Görevden vazgeçildi, karar verilmedi')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Onayla' })).toBeNull()
  })
})

describe('uygulanan işlemi geri alma', () => {
  const executed = { ...action, status: 'EXECUTED', decided_by: 'onay@example.com', decided_at: '2026-12-23T10:02:00Z', undoable: true }

  it('onaylayan geri alır', async () => {
    const calls = mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': run({ status: 'DONE', pending_actions: [executed] }),
      'POST /agent/pending-actions/a1/undo': executed })
    show()
    await confirm('Geri al')
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ note: '' }))
  })

  it('temsilcide ve dış işlemde düğme yok; geri alınanda iki imza görünür', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ status: 'DONE', pending_actions: [executed] }) })
    const { unmount } = show()
    expect(await screen.findByText('Talep #5')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Geri al' })).toBeNull()
    unmount()
    mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': run({ status: 'DONE', pending_actions: [{ ...executed, status: 'UNDONE', undoable: false,
      undone: { by: 'sahip@example.com', at: '2026-12-23T11:00:00Z', note: 'ajan yanlış anladı' } }] }) })
    show()
    expect(await screen.findByText('ajan yanlış anladı')).toBeInTheDocument()
    expect(screen.getByText(/onay@example.com/)).toBeInTheDocument()
    expect(screen.getByText(/sahip@example.com/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Geri al' })).toBeNull()
  })
})

describe('talep sayfası', () => {
  const ticket = (extra = {}) => ({ id: 5, subject: 'Fatura', status: 'OPEN', priority: 'LOW', category: 'BILLING', created_at: '2026-12-23T10:00:00Z',
    customer: { company_name: 'A', contact_name: 'B', plan_code: 'PRO' },
    messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'yanlış taslak', body_sha: 'abc', created_at: '2026-12-23T10:01:00Z' }], ...extra })

  it('taslağı atar', async () => {
    const calls = mockApi({ '/me': me('AGENT'), '/tickets/5': ticket(), 'POST /tickets/5/drafts/9/discard': null })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    await confirm('Taslağı at', 'eski bilgi')
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ note: 'eski bilgi' }))
  })

  it('geri çekilen talepte durum seçilemez, ajana görev verilmez', async () => {
    mockApi({ '/me': me('AGENT'), '/tickets/5': ticket({ status: 'WITHDRAWN', messages: [] }) })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    const status = await screen.findByRole('combobox', { name: 'Durum' })
    expect(within(status).getAllByRole('option').map((o) => o.textContent)).toEqual(['Geri çekildi'])
    expect(screen.queryByRole('button', { name: 'Ajana taslak yazdır' })).toBeNull()
  })
})
