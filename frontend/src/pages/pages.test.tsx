import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import ArticleEdit from './ArticleEdit'
import Articles from './Articles'
import CrawlSettings from './CrawlSettings'
import DataIO from './DataIO'
import Overview from './Overview'
import Quality from './Quality'
import RunDetail from './RunDetail'
import TicketDetail from './TicketDetail'
import Tickets from './Tickets'
import Webhooks from './Webhooks'
import WidgetSettings from './WidgetSettings'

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
    expect(await screen.findByRole('progressbar', { name: 'Ajan çalışıyor…' })).toBeInTheDocument()
    expect(screen.getByText(/sn geçti/)).toBeInTheDocument()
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
    mockApi({ '/me': me('VIEWER'), '/overview': overview, '/evals/agent': { reports: [], baseline: null }, '/evals/search': { reports: [], baseline: null }, '/evals/injection': { reports: [], baseline: null }, '/quality': {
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

const endpoint = { id: 1, url: 'https://hooks.example.com/opsagent', events: ['reply.approved'], active: true, secret_version: 1,
  created_at: '2026-12-25T10:00:00Z' }
const delivery = { id: 'd1', endpoint_id: 1, event: 'reply.approved', status: 'FAILED', attempts: 6, last_status_code: 500,
  last_error: 'HTTP 500', next_attempt_at: null, delivered_at: null, created_at: '2026-12-25T10:01:00Z', payload: {} }

describe('Webhooks', () => {
  it('webhook ekleyince sır bir kez gösterilir', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/webhooks': [], 'POST /webhooks': { ...endpoint, secret: 'whsec_abc123' } })
    renderAt('/settings/webhooks', '/settings/webhooks', <Webhooks />)
    await userEvent.type(await screen.findByLabelText('Adres'), endpoint.url)
    await userEvent.click(screen.getByRole('button', { name: 'Ekle' }))
    expect(await screen.findByText('whsec_abc123')).toBeInTheDocument()
    expect(screen.getByText(/bir daha gösterilmez/)).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')!
    expect(post.body).toEqual({ url: endpoint.url, events: ['action.executed', 'reply.approved'] })
  })

  it('teslimat listesi durum ve yeniden gönder', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/webhooks': [endpoint], '/webhooks/1/deliveries': [delivery],
      'POST /webhooks/deliveries/d1/resend': { ...delivery, status: 'PENDING', attempts: 0 } })
    renderAt('/settings/webhooks', '/settings/webhooks', <Webhooks />)
    expect(await screen.findByText('HTTP 500')).toBeInTheDocument()
    expect(screen.getByText('Başarısız')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Yeniden gönder' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/webhooks/deliveries/d1/resend')).toBe(true))
  })
})

describe('DataIO', () => {
  it('csv önizleme sayıları ve hatalar gösterir, kaydet düğmesi hata varken kapalı', async () => {
    const calls = mockApi({ '/me': me('OWNER'), 'POST /import/customers': { created: 2, updated: 1, unchanged: 7, saved: false,
      errors: [{ row: 3, message: 'plan_code GOLD bu şirkette yok' }] } })
    renderAt('/settings/data', '/settings/data', <DataIO />)
    const file = new File(['email,company_name\n'], 'musteriler.csv', { type: 'text/csv' })
    await userEvent.upload(await screen.findByLabelText('Müşteri dosyası'), file)
    expect(await screen.findByText(/plan_code GOLD bu şirkette yok/)).toBeInTheDocument()
    expect(screen.getByText('Satır 3')).toBeInTheDocument()
    expect(screen.getByTestId('customers-created')).toHaveTextContent('2')
    expect(screen.getByRole('button', { name: 'Müşterileri kaydet' })).toBeDisabled()
    const up = calls.find((c) => c.method === 'POST')!
    expect(up.body).toBeInstanceOf(FormData)
    expect(up.headers.get('X-CSRF-Token')).toBe('csrf-x')
    expect(screen.getByRole('link', { name: 'Müşterileri dışa aktar' })).toHaveAttribute('href', '/api/v1/export/customers.csv')
  })
})

const widgetCfg = { public_key: 'wk_abc', enabled: false, allowed_origins: [], placement: 'launcher', color: '#2f5d50', language: 'tr',
  snippet: '<script src="http://127.0.0.1:8010/static/widget.js" data-key="wk_abc"></script>' }

describe('WidgetSettings', () => {
  it('script satırını gösterir, izinli adresleri satır satır kaydeder', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/widget': widgetCfg, 'PUT /widget': { ...widgetCfg, enabled: true } })
    renderAt('/settings/widget', '/settings/widget', <WidgetSettings />)
    expect(await screen.findByDisplayValue(/data-key="wk_abc"/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('İzinli siteler'), 'https://ornek.com{enter}https://www.ornek.com')
    await userEvent.click(screen.getByLabelText('Widget açık'))
    await userEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    const put = calls.find((c) => c.method === 'PUT')!
    expect(put.body).toMatchObject({ enabled: true, allowed_origins: ['https://ornek.com', 'https://www.ornek.com'] })
  })
})

describe('Tickets', () => {
  it('formdan gelen talepte kanal rozeti', async () => {
    const row = (id: number, channel: string) => ({ id, customer_id: 1, company_name: 'Eval Ltd', subject: `Konu ${id}`, category: 'BILLING',
      priority: 'MEDIUM', status: 'OPEN', created_at: '2026-12-23T10:00:00Z', channel })
    mockApi({ '/me': me('AGENT'), '/tickets': [row(1, 'WIDGET'), row(2, 'SEED')] })
    renderAt('/tickets', '/tickets', <Tickets />)
    expect(await screen.findByText('Konu 1')).toBeInTheDocument()
    expect(screen.getAllByText('Form')).toHaveLength(1)
  })
})

const crawlSrc = { start_url: 'https://help.example.com/', active: true, max_pages: 200, max_depth: 3, interval_days: 7,
  last_started_at: '2026-12-26T10:00:00Z', last_finished_at: '2026-12-26T10:03:00Z', last_status: 'OK', last_error: null,
  pages_seen: 42, pages_changed: 5, pages_removed: 1 }

describe('CrawlSettings', () => {
  it('adresi kaydeder, şimdi tarar, son tarama özetini gösterir', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/crawl': null, 'PUT /crawl': crawlSrc, 'POST /crawl/run': { queued: true } })
    renderAt('/settings/crawl', '/settings/crawl', <CrawlSettings />)
    await userEvent.type(await screen.findByLabelText('Yardım merkezi adresi'), 'https://help.example.com/')
    await userEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')!.body).toMatchObject({ start_url: 'https://help.example.com/', max_pages: 200 })
    expect(await screen.findByText(/42 sayfa/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Şimdi tara' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(await screen.findByText(/Tarama kuyruğa alındı/)).toBeInTheDocument()
  })
})

describe('Taranan makale', () => {
  const art = { id: 7, slug: 'fatura', title: 'Fatura', body: 'metin', kind: 'HELP', status: 'PUBLISHED', updated_at: '2026-12-26T10:00:00Z',
    source: 'CRAWL', source_url: 'https://help.example.com/fatura.html' }
  it('listede rozet, düzenleme ekranında metin kilitli', async () => {
    mockApi({ '/me': me('AGENT'), '/articles': [art], '/articles/7': art })
    renderAt('/articles', '/articles', <Articles />)
    expect(await screen.findByText('Taranan')).toBeInTheDocument()
  })
  it('düzenleme ekranında sadece durum değişir', async () => {
    mockApi({ '/me': me('AGENT'), '/articles/7': art })
    renderAt('/articles/7/edit', '/articles/:id/edit', <ArticleEdit />)
    expect(await screen.findByText(/help.example.com\/fatura.html/)).toBeInTheDocument()
    expect(screen.getByDisplayValue('metin')).toHaveAttribute('readonly')
    expect(screen.getByDisplayValue('Fatura')).toHaveAttribute('readonly')
  })
})
