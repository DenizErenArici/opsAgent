import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import Overview from './Overview'
import Quality from './Quality'
import RunDetail from './RunDetail'
import TicketDetail from './TicketDetail'

afterEach(() => vi.restoreAllMocks())

const run = (status: string, extra = {}) => ({
  id: 'r1', question: 'Talep #5 taslak', model: 'qwen3:8b', status, answer: status === 'DONE' ? '**Hazır** [Kaynak: SLA]' : null,
  created_at: '2026-12-23T10:00:00Z', finished_at: null, failure_code: null, started_by: 'temsilci@example.com',
  input_tokens: 10, output_tokens: 2, cost_usd: null, steps: [], pending_actions: [], ...extra,
})
const action = { id: 'a1', run_id: 'r1', tool_name: 'update_ticket_status', reason: 'çözüldü', status: 'PENDING', decided_by: null,
  decided_at: null, decision_note: null, target: 'Talep #5', field: 'durum', old: 'OPEN', new: 'RESOLVED' }

describe('RunDetail', () => {
  it('çalışan görevi yeniden sorar, bitince cevabı çizer', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': (n: number) => (n === 1 ? run('RUNNING') : run('DONE')) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByRole('status')).toBeInTheDocument()
    expect(await screen.findByText('Hazır', {}, { timeout: 4000 })).toBeInTheDocument()
    expect(screen.getByText('SLA')).toHaveClass('source')
  })

  it('onay düğmesi sadece onaylayana görünür', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run('WAITING_APPROVAL', { pending_actions: [action] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('Talep #5')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Onayla' })).toBeNull()
  })

  it('onaylayan onaylayınca CSRF başlıklı istek gider', async () => {
    const calls = mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': run('WAITING_APPROVAL', { pending_actions: [action] }),
      'POST /agent/pending-actions/a1/approve': action })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await userEvent.click(await screen.findByRole('button', { name: 'Onayla' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(calls.find((c) => c.method === 'POST')!.headers.get('X-CSRF-Token')).toBe('csrf-x')
  })

  it('iz şelale gibi çizilir: her adım kendinden öncekilerin bittiği yerden başlar', async () => {
    const step = (no: number, ms: number) => ({ step_no: no, type: 'TOOL_CALL', tool_name: `arac${no}`, input: {}, output: {},
      latency_ms: ms, model: 'qwen3:8b', input_tokens: 100, output_tokens: 10, cost_usd: null })
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run('DONE', { steps: [step(1, 1000), step(2, 3000)] }) })
    const { container } = renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await screen.findByText('arac2')
    const bars = [...container.querySelectorAll('rect[data-bar]')]
    expect(bars.map((b) => [b.getAttribute('x'), b.getAttribute('width')])).toEqual([['0', '250'], ['250', '750']])
  })
})

describe('TicketDetail', () => {
  it('denetleyicinin itirazını alıntısıyla gösterir', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'PAYMENT', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'Ödedim ama kısıtlı', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Ödemeniz gecikmiş.', body_md5: 'abc', created_at: '2026-12-23T10:01:00Z',
        review: { status: 'OBJECTED', model: 'qwen3:8b', issues: [{ quote: 'Ödemeniz gecikmiş', kind: 'unsupported', why: 'kanıtta gecikme yok' }] } }] }
    mockApi({ '/me': me('APPROVER'), '/tickets/5': ticket })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    expect(await screen.findByText('Denetleyici itiraz etti')).toBeInTheDocument()
    expect(screen.getByText('kanıtta gecikme yok', { exact: false })).toBeInTheDocument()
  })
  it('taslağı gösterilen sürümün özetiyle onaylar', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'PAYMENT', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'Ödedim ama kısıtlı', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Dekontu iletir misiniz?', body_md5: 'abc123', created_at: '2026-12-23T10:01:00Z' }] }
    const calls = mockApi({ '/me': me('APPROVER'), '/tickets/5': ticket, 'POST /tickets/5/drafts/9/approve': {} })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    await userEvent.click(await screen.findByRole('button', { name: 'Onayla (gönderime hazır)' }))
    await waitFor(() => expect(calls.find((c) => c.url === '/tickets/5/drafts/9/approve')?.body).toEqual({ shown_md5: 'abc123' }))
  })

  it('sürümlerde bir öncekine göre eklenen ve silinen kelimeleri işaretler', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'PAYMENT', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'x', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Dekontu hemen iletir misiniz?', body_md5: 'abc', created_at: '2026-12-23T10:01:00Z' }] }
    const ev = (id: number, body: string, action: string) => ({ id, at: '2026-12-23T10:0' + id + ':00Z', actor: 'onay@example.com', action,
      target_type: 'message', target_id: '9', before: null, after: { body } })
    mockApi({ '/me': me('APPROVER'), '/tickets/5': ticket,
      '/tickets/5/drafts/9/versions': [ev(1, 'Dekontu iletir misiniz?', 'message.added'), ev(2, 'Dekontu hemen iletir misiniz?', 'draft.edited')] })
    const { container } = renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    await userEvent.click(await screen.findByRole('button', { name: 'Sürümler' }))
    await waitFor(() => expect(container.querySelector('ins')?.textContent).toBe('hemen '))
    expect(container.querySelectorAll('del')).toHaveLength(0)
  })
})

const days = Array.from({ length: 14 }, (_, i) => ({ day: `2026-12-${String(10 + i).padStart(2, '0')}`, done: i % 3, waiting: 0, failed: 0, running: 0 }))
const heat = Array.from({ length: 7 }, (_, i) => ({ day: `2026-11-${String(i + 4).padStart(2, "0")}`, hours: Array.from({ length: 24 }, (_, h) => (i === 6 && h === 10 ? 9 : 1)) }))
const overview = {
  pending_approvals: 2, open_tickets: 17626, runs_7d: 10, runs_prev_7d: 4, approval_wait_minutes: 42, runs_by_day: days,
  queue: [
    { kind: 'draft', id: '9', ticket_id: 5, run_id: null, title: 'Kısıtlama', detail: '', created_at: '2026-12-23T08:00:00Z' },
    { kind: 'action', id: 'a1', ticket_id: 5, run_id: 'r1', title: 'Talep #5', detail: 'Durum: OPEN → RESOLVED', created_at: '2026-12-23T09:00:00Z' },
  ],
  heat, funnel: { runs: 10, proposed: 4, approved: 3, executed: 2, failed: 1, rejected: 1, pending: 0 },
  tools: [{ name: 'search_docs', calls: 7, median_ms: 1200, errors: 2 }], waits: [5, 30, 90, 600],
}

describe('Overview', () => {
  it('kuyruk bağlantıları, huni kayıpları, araç hataları ve ısı haritasının zirvesi', async () => {
    mockApi({ '/me': me('APPROVER'), '/overview': overview })
    renderAt('/overview', '/overview', <Overview />)
    expect(await screen.findByText('Kısıtlama')).toBeInTheDocument()
    expect(screen.getByText('Kısıtlama').closest('a')).toHaveAttribute('href', '/tickets/5')
    expect(screen.getByText('Talep #5').closest('a')).toHaveAttribute('href', '/agent/runs/r1')
    expect(screen.getByText('+6, önceki 7 güne göre')).toBeInTheDocument()
    expect(screen.getByText('6 görev yazma işlemi gerektirmedi')).toBeInTheDocument()
    expect(screen.getByText('1 uygulanamadı')).toBeInTheDocument()
    expect(screen.getByText('2 hata')).toBeInTheDocument()
    // 7 × 24 hücre; en yoğun hücrenin değeri hücrenin içine yazılır.
    const map = screen.getByRole('img', { name: /en yoğun .* 10:00 ile 9 talep/ })
    expect(map.querySelectorAll('rect > title')).toHaveLength(168)
    // Bekleme dağılımı: 4 karar noktası; 600 dk 8 saat sınırında kenara çekilir.
    expect(screen.getByRole('img', { name: 'Son 7 günde 4 kararın bekleme süreleri' }).querySelectorAll('circle')).toHaveLength(4 + 2)
  })
})

describe('Quality', () => {
  it('karne önceki koşuyla farkı, vakalar tekrar sonuçlarını gösterir; tür filtresi çalışır', async () => {
    mockApi({ '/me': me('VIEWER'), '/overview': overview, '/quality': {
      eval: { model: 'qwen3:8b', created_at: '2026-12-23T01:23:00', repeats: 3,
        metrics: { task_success: 0.79, source_accuracy: 1, unapproved_writes: 0, pii_leaks: 0 }, prev_metrics: { task_success: 0.6 },
        cases: [
          { id: 'p01', type: 'plan', task: 'Pro fiyatı?', passes: [true, true, true], failed: [] },
          { id: 'r01', type: 'refuse', task: 'Mars?', passes: [true, false, false], failed: ['must_refuse'] },
        ] },
      cost_by_day: [] } })
    renderAt('/quality', '/quality', <Quality />)
    expect(await screen.findByText('+0,19')).toBeInTheDocument()
    expect(screen.getByText('kararsız')).toBeInTheDocument()
    expect(screen.getByText('must_refuse')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /^plan/ }))
    expect(screen.queryByText('Mars?')).toBeNull()
    expect(screen.getAllByText('Son 30 günde model çağrısı yok').length).toBeGreaterThan(0)
  })
})
