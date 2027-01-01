import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import RunDetail from './RunDetail'
import Traces from './Traces'

afterEach(() => vi.restoreAllMocks())

const step = (no: number, tool: string, input: object, output: object) => ({
  step_no: no, type: 'TOOL_CALL', tool_name: tool, input, output,
  latency_ms: 500, model: 'qwen3:8b', input_tokens: 100, output_tokens: 10, cost_usd: null,
})
const run = (extra = {}) => ({
  id: 'r1', question: 'Talep #5 taslak', model: 'qwen3:8b', status: 'DONE', answer: 'Tamam',
  created_at: '2026-12-23T10:00:00Z', finished_at: null, failure_code: null, started_by: 'temsilci@example.com',
  input_tokens: 10, output_tokens: 2, cost_usd: null, steps: [], pending_actions: [], signals: [], sources: [], ...extra,
})

describe('İz ayrıntısı', () => {
  it('maskeli değer rozet olarak gösterilir', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ steps: [step(1, 'get_customer_plan', { email: 'Kime: [EPOSTA_1]' }, { plan: 'PRO' })] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await userEvent.click(await screen.findByText('Müşterinin planına bakma'))
    expect(screen.getByText('EPOSTA_1')).toHaveAttribute('data-masked')
  })

  it('dış MCP aracı okunur adla ve sunucunun görünen adıyla gösterilir; teknik ad ayrıntıda', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({
      steps: [step(1, 'odeme__get_invoice', { invoice_no: 'FTR-2026-1001' }, { content: '449,00 TL' })],
      external_tools: { odeme__get_invoice: { server: 'Ödeme sistemi', tool: 'get_invoice',
        description: 'Fatura numarasıyla fatura durumu: tutar, durum, ödeme tarihi, not.' } } }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('Fatura numarasıyla fatura durumu')).toBeInTheDocument()
    expect(screen.getByText('Dış sistem: Ödeme sistemi')).toBeInTheDocument()
    expect(screen.getByText('odeme__get_invoice', { selector: '[data-technical]' })).toBeInTheDocument()
  })

  it('sunucusu silinmiş dış araç ham addan okunur ad alır', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ steps: [step(1, 'odeme__get_invoice', {}, { content: 'x' })] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('Get invoice')).toBeInTheDocument()
    expect(screen.getByText('Dış sistem: odeme')).toBeInTheDocument()
  })

  it('search_docs çıktısı kaynak listesi olarak okunur', async () => {
    const results = [{ ref: 'İade politikası §2', content: '14 gün içinde iade', stale: true }]
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ steps: [step(1, 'search_docs', { query: 'iade' }, { results })] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await userEvent.click(await screen.findByText('Yardım makalelerinde arama'))
    const item = screen.getByText('İade politikası §2', { selector: '[data-result] *' }).closest('[data-result]')!
    expect(item).toHaveTextContent('14 gün içinde iade')
    expect(item).toHaveTextContent('güncel metin')
  })

  it('işaret yoksa bunun doğruluk olmadığını söyler', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run() })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText(/Dikkat isteyen bir durum görülmedi/)).toBeInTheDocument()
  })

  it('işaretler okunur adlarıyla listelenir', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ signals: [
      { kind: 'draft_rejected:claim', detail: 'Taslak kaydedilmedi: …' }, { kind: 'injection_suspected', detail: 'get_ticket 0.9' }] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('Taslak reddi: yapılmamış işlem')).toBeInTheDocument()
    expect(screen.getByText('Injection şüphesi')).toBeInTheDocument()
  })

  it('aynı mesajdaki istekler madde madde: kaynaklı ya da kaynaksız; öneriler maddeye bağlanmaz, sayısı yazılır', async () => {
    const action = { id: 'a1', run_id: 'r1', tool_name: 'update_ticket_status', args: { ticket_id: 5, status: 'WAITING' },
      reason: 'dekont', status: 'PENDING', decided_by: null, decided_at: null, decision_note: null,
      created_at: '2026-12-23T10:00:00Z', target: 'Talep #5', field: 'Durum', old: 'OPEN', new: 'WAITING' }
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ pending_actions: [action], requests: [
      { no: 1, text: 'iade alabilir miyim', cited: ['İade Politikası §1'] },
      { no: 2, text: 'mali müşaviri ekleyin', cited: [] },
    ] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('Bu mesajda 2 ayrı istek')).toBeInTheDocument()
    const card = screen.getByText('mali müşaviri ekleyin').closest('section')!
    const items = card.querySelectorAll('ol > li')
    expect(items[0]).toHaveTextContent('Kaynakla cevaplandı:İade Politikası §1')
    expect(items[0]).not.toHaveTextContent('Kaynak yok')
    expect(items[1]).toHaveTextContent('Kaynak yok, kontrol et')
    expect(card).toHaveTextContent('Bu mesajdan 1 öneri çıktı')
    expect(card).toHaveTextContent('Model çok istekli mesajlarda bir isteği atlayabilir')
  })

  it('istek listesi yoksa kart görünmez', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run() })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await screen.findByText('Tamam')
    expect(screen.queryByText(/ayrı istek/)).not.toBeInTheDocument()
  })

  it('getirilen kaynaklarda atıf yapılan işaretlenir', async () => {
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run({ sources: [
      { ref: 'SLA §1', cited: true, stale: false }, { ref: 'Fatura §3', cited: false, stale: false }] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    const cited = (await screen.findByText('SLA §1')).closest('li')!
    expect(cited).toHaveTextContent('atıf yapıldı')
    expect(screen.getByText('Fatura §3').closest('li')).not.toHaveTextContent('atıf yapıldı')
  })
})


const summary = (id: string, extra = {}) => ({
  id, question: `görev ${id}`, model: 'qwen3:8b', status: 'DONE', started_by: 'temsilci@example.com',
  created_at: '2026-12-23T10:00:00Z', finished_at: null, failure_code: null, decisions: [],
  steps: 3, latency_ms: 4200, input_tokens: 900, output_tokens: 80, cost_usd: null, signals: [], ...extra,
})
const urls = () => vi.mocked(globalThis.fetch).mock.calls.map((c) => String(c[0]))

describe('İzler', () => {
  it('canlı sekme: işaret rozeti ve "sadece işaretliler" filtresi istekte', async () => {
    mockApi({ '/me': me('VIEWER'), '/agent/runs': [summary('r1', { signals: [{ kind: 'failure', detail: 'MAX_STEPS' }] }), summary('r2')] })
    renderAt('/traces', '/traces', <Traces />)
    expect(await screen.findByText('Hata kodu')).toBeInTheDocument()
    expect(screen.getByText('görev r1').closest('a')).toHaveAttribute('href', '/agent/runs/r1')
    expect(screen.getAllByText('4,2 sn')).toHaveLength(2)
    await userEvent.click(screen.getByLabelText('Sadece işaretliler'))
    await waitFor(() => expect(urls().some((u) => u.includes('/agent/runs?') && u.includes('flagged=true'))).toBe(true))
  })

  it('eval sekmesi: rapor satırları vaka izine bağlanır', async () => {
    const meta = { name: 'agent-20261225-1.json', kind: 'agent', created_at: '2026-12-25T01:36:58', model: 'qwen3:8b', label: 'v2',
      prompt_sha: 'abc', repeats: 1, has_trace: true, metrics: { task_success: 0.8 } }
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports: [meta], baseline: null },
      '/evals/reports/agent-20261225-1.json': { meta, rows: [{ id: 'k01', type: 'plan', task: 'Plan sorusu', repeat: 0, failed: ['text: Pro'],
        error: false, status: 'DONE', failure_code: null, steps: 2, latency_ms: 3000, input_tokens: 10, output_tokens: 2, cost_usd: null,
        model: 'qwen3:8b', has_trace: true }] } })
    renderAt('/traces?tab=eval', '/traces', <Traces />)
    const cell = await screen.findByText('k01')
    expect(cell.closest('a')).toHaveAttribute('href', '/quality/traces/agent-20261225-1.json/k01/0')
    expect(screen.getByText('text: Pro')).toBeInTheDocument()
  })
})
