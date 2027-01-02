import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiFail, me, mockApi, renderAt } from '../test/render'
import Agent from './Agent'
import ArticleEdit, { sections } from './ArticleEdit'
import Articles from './Articles'
import CrawlSettings from './CrawlSettings'
import McpSettings from './McpSettings'
import Outbox from './Outbox'
import DataIO from './DataIO'
import Overview from './Overview'
import Quality from './Quality'
import RunDetail from './RunDetail'
import TeamSettings from './TeamSettings'
import Traces from './Traces'
import TicketDetail from './TicketDetail'
import Tickets from './Tickets'
import WebhookDeliveries from './WebhookDeliveries'
import Webhooks from './Webhooks'
import WidgetInstall from './WidgetInstall'
import WidgetSettings from './WidgetSettings'

afterEach(() => vi.restoreAllMocks())

/** Grafiğin değer kutusu (grafikle aynı kapta; sayfada birden çok grafik olabilir). */
/** Satırın "…" menüsündeki işlem. */
const menu = async (item: string) => {
  await userEvent.click(await screen.findByRole('button', { name: 'Diğer işlemler' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: item }))
}
const tipOf = (svg: Element) => within(svg.parentElement as HTMLElement).queryByRole('status')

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

  it('dış işlem gönderilirken sayfa yenilenir, sonuç fişte görünür', async () => {
    const ext = { ...action, tool_name: 'odeme__create_refund', target: 'odeme (odeme.example.com)', field: 'create_refund', old: '', external: true,
      new: 'receipt_no: DKN-42-01', decided_by: 'onay@example.com', decided_at: '2026-12-23T10:01:00Z' }
    mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': (n: number) => run('WAITING_APPROVAL', {
      external_tools: { odeme__create_refund: { server: 'Ödeme', tool: 'create_refund', description: 'Ödemeyi (ör. DKN-42-01) iade eder.' } },
      pending_actions: [n === 1 ? { ...ext, status: 'APPROVED' } : { ...ext, status: 'EXECUTED', result: 'IADE-0001' }] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByText('Dış sisteme gönderiliyor…')).toBeInTheDocument()
    expect(screen.getByText('Yapılacak işlem').nextElementSibling).toHaveTextContent('Ödemeyi iade eder (create_refund)')
    expect(await screen.findByText('IADE-0001', {}, { timeout: 4000 })).toBeInTheDocument()
  })

  it('aynı dış işlem daha önce uygulanmışsa onaylayan uyarılır', async () => {
    mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': run('WAITING_APPROVAL', { pending_actions: [{ ...action, external: true, done_before: '2026-12-23T10:01:00Z' }] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByRole('alert')).toHaveTextContent('daha önce uygulanmış')
    expect(await screen.findByRole('button', { name: 'Onayla' })).toBeEnabled()
  })

  it('belirsiz sonuç: tekrar göndermek onay ister, izleyici karar veremez', async () => {
    const unknown = { ...action, status: 'UNKNOWN', external: true, old: '', decided_by: 'onay@example.com', decided_at: '2026-12-23T10:01:00Z' }
    const calls = mockApi({ '/me': me('APPROVER'), '/agent/runs/r1': run('WAITING_APPROVAL', { pending_actions: [unknown] }),
      'POST /agent/pending-actions/a1/resolve': unknown })
    const { unmount } = renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await userEvent.click(await screen.findByRole('button', { name: 'Tekrar gönder' }))
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Tekrar gönder' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    unmount()
    mockApi({ '/me': me('VIEWER'), '/agent/runs/r1': run('WAITING_APPROVAL', { pending_actions: [unknown] }) })
    renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    expect(await screen.findByRole('alert')).toHaveTextContent('cevap alınamadı')
    expect(screen.queryByRole('button', { name: 'Yapılmış' })).toBeNull()
  })

  it('iz şelale gibi çizilir: her adım kendinden öncekilerin bittiği yerden başlar', async () => {
    const step = (no: number, ms: number) => ({ step_no: no, type: 'TOOL_CALL', tool_name: `arac${no}`, input: {}, output: {},
      latency_ms: ms, model: 'qwen3:8b', input_tokens: 100, output_tokens: 10, cost_usd: null })
    mockApi({ '/me': me('AGENT'), '/agent/runs/r1': run('DONE', { steps: [step(1, 1000), step(2, 3000)] }) })
    const { container } = renderAt('/agent/runs/r1', '/agent/runs/:id', <RunDetail />)
    await screen.findByText('(arac2)')
    const bars = [...container.querySelectorAll('rect[data-bar]')]
    expect(bars.map((b) => [b.getAttribute('x'), b.getAttribute('width')])).toEqual([['0', '250'], ['250', '750']])
  })
})

describe('Agent görev kutusu', () => {
  const list = [{ kind: 'draft', ticket_id: 5, priority: 'HIGH' }, { kind: 'category', ticket_id: 8, priority: 'LOW' }]
  const ghost = 'Talep #5 için müşteriye cevap taslağı hazırla.'
  const open = (extra = {}) => {
    const calls = mockApi({ '/me': me('AGENT'), '/agent/runs': [], '/agent/suggestions': list, 'POST /agent/runs': run('RUNNING'), ...extra })
    renderAt('/agent', '/agent', <Agent />)
    return calls
  }
  const sent = (calls: ReturnType<typeof mockApi>) => calls.find((c) => c.method === 'POST')!.body

  it('silik öneriyi Tab yazıya çevirir; görev o talebe bağlanır', async () => {
    const calls = open()
    const box = await screen.findByPlaceholderText(ghost)
    expect(box).toHaveValue('')
    await userEvent.click(box)
    await userEvent.tab()
    expect(box).toHaveValue(ghost)
    expect(box).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'Görevi başlat' }))
    await waitFor(() => expect(sent(calls)).toEqual({ question: ghost, ticket_id: 5 }))
  })

  it('kendi görevini yazan öneriden etkilenmez, Tab odağı taşır', async () => {
    const calls = open()
    const box = await screen.findByPlaceholderText(ghost)
    await userEvent.type(box, 'Açık talepleri listele')
    expect(screen.queryByRole('button', { name: /Öneriyi kullan/ })).toBeNull()
    await userEvent.tab()
    expect(box).toHaveValue('Açık talepleri listele')
    expect(box).not.toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'Görevi başlat' }))
    await waitFor(() => expect(sent(calls)).toEqual({ question: 'Açık talepleri listele' }))
  })

  it('başka öneri sıradakini gösterir; boş kutu görev başlatmaz', async () => {
    const calls = open()
    await userEvent.click(await screen.findByRole('button', { name: 'Başka öneri' }))
    expect(screen.getByPlaceholderText(/Talep #8 hangi kategoride/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Görevi başlat' }))
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
  })

  it('açık iş yoksa eski örnek metin kalır', async () => {
    open({ '/agent/suggestions': [] })
    expect(await screen.findByPlaceholderText(/^Örn\./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Öneriyi kullan/ })).toBeNull()
  })
})

describe('TicketDetail', () => {
  it('denetleyicinin itirazını alıntısıyla gösterir', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'PAYMENT', priority: 'HIGH',
      channel: 'MAIL', status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'Ödedim ama kısıtlı', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Ödemeniz gecikmiş.', body_sha: 'abc', created_at: '2026-12-23T10:01:00Z',
        review: { status: 'OBJECTED', model: 'qwen3:8b', issues: [{ quote: 'Ödemeniz gecikmiş', kind: 'unsupported', why: 'kanıtta gecikme yok' }] } }] }
    mockApi({ '/me': me('APPROVER'), '/tickets/5': ticket })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    expect(await screen.findByText('Denetleyici itiraz etti')).toBeInTheDocument()
    expect(screen.getByText('E-posta').querySelector('svg')).toBeInTheDocument()  // talebin kanalı başlıkta
    expect(screen.getByText('kanıtta gecikme yok', { exact: false })).toBeInTheDocument()
  })
  it('taslağı gösterilen sürümün özetiyle onaylar', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'PAYMENT', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'Ödedim ama kısıtlı', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Dekontu iletir misiniz?', body_sha: 'abc123', created_at: '2026-12-23T10:01:00Z' }] }
    const calls = mockApi({ '/me': me('APPROVER'), '/tickets/5': ticket, 'POST /tickets/5/drafts/9/approve': {} })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    await userEvent.click(await screen.findByRole('button', { name: 'Onayla (gönderime hazır)' }))
    await waitFor(() => expect(calls.find((c) => c.url === '/tickets/5/drafts/9/approve')?.body).toEqual({ shown_sha: 'abc123' }))
    expect(await screen.findByRole('link', { name: 'Onay bekleyenler' })).toHaveAttribute('href', '/overview')
  })

  it('bağlı görevi gösterir, görev bitince talebi yeniler', async () => {
    const ticket = (messages: unknown[]) => ({ id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'OTHER', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'x', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' }, messages })
    const row = { id: 'r1', question: 'Taslak yaz', model: 'm', started_by: 'x', created_at: '2026-12-23T10:00:00Z', finished_at: null, failure_code: null, decisions: [] }
    mockApi({ '/me': me('AGENT'),
      '/tickets/5': (n: number) => ticket(n === 1 ? [] : [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Hazır taslak', body_sha: 'a', created_at: '2026-12-23T10:01:00Z' }]),
      '/agent/runs': (n: number) => [{ ...row, status: n === 1 ? 'RUNNING' : 'DONE' }] })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    expect(await screen.findByRole('link', { name: /Taslak yaz/ })).toHaveAttribute('href', '/agent/runs/r1')
    expect(await screen.findByText('Hazır taslak', {}, { timeout: 4500 })).toBeInTheDocument()
  })

  it('kategori elle değiştirilir', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'OTHER', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'x', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' }, messages: [] }
    const calls = mockApi({ '/me': me('AGENT'), '/tickets/5': ticket, 'PATCH /tickets/5': ticket })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    await userEvent.selectOptions(await screen.findByLabelText('Kategori'), 'PAYMENT')
    await userEvent.click(screen.getByRole('button', { name: 'Güncelle' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ category: 'PAYMENT', seen: { status: 'OPEN', priority: 'HIGH', category: 'OTHER' } }))
  })

  it('talebe bu arada başka cevap onaylandıysa uyarır, ikinci tıklama bilerek onaylar', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'OTHER', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'x', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Dekont?', body_sha: 'abc', created_at: '2026-12-23T10:01:00Z' }] }
    const calls = mockApi({ '/me': me('APPROVER'), '/tickets/5': ticket,
      'POST /tickets/5/drafts/9/approve': (n: number) => (n === 1 ? new ApiFail(409, 'Talebe başka bir cevap onaylandı.', 'ALREADY_REPLIED') : {}) })
    renderAt('/tickets/5', '/tickets/:id', <TicketDetail />)
    await userEvent.click(await screen.findByRole('button', { name: 'Onayla (gönderime hazır)' }))
    expect(await screen.findByText(/başka bir cevap onaylandı/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'İkinci cevap olarak onayla' }))
    await waitFor(() => expect(calls.filter((c) => c.method === 'POST').map((c) => c.body)).toEqual([{ shown_sha: 'abc' }, { shown_sha: 'abc', second: true }]))
  })

  it('sürümlerde bir öncekine göre eklenen ve silinen kelimeleri işaretler', async () => {
    const ticket = { id: 5, customer_id: 1, company_name: 'Eval Ltd', subject: 'Kısıtlama', category: 'PAYMENT', priority: 'HIGH',
      status: 'OPEN', created_at: '2026-12-23T10:00:00Z', body: 'x', customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', plan_code: 'PRO' },
      messages: [{ id: 9, kind: 'DRAFT', author: 'OpsAgent', body: 'Dekontu hemen iletir misiniz?', body_sha: 'abc', created_at: '2026-12-23T10:01:00Z' }] }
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
const heat = Array.from({ length: 7 }, (_, i) => Array.from({ length: 24 }, (_, h) => (i === 2 && h === 10 ? 9 : 1)))
const overview = {
  range_days: 30, getting_started: false, pending_approvals: 2, open_tickets: 17626, runs: 10, runs_prev: 4, approval_wait_minutes: 42, runs_by_day: days,
  queue: [
    { kind: 'draft', id: '9', ticket_id: 5, run_id: null, title: 'Kısıtlama', detail: '', created_at: '2026-12-23T08:00:00Z', channel: 'WIDGET' },
    { kind: 'action', id: 'a1', ticket_id: 5, run_id: 'r1', title: 'Talep #5', detail: 'Durum: OPEN → RESOLVED', created_at: '2026-12-23T09:00:00Z', channel: 'SEED' },
  ],
  topics: [{ category: 'PAYMENT', count: 120, open: 30, prev: 90 }, { category: 'ACCOUNT', count: 40, open: 5, prev: 55 }],
  heat, funnel: { runs: 10, proposed: 4, approved: 3, executed: 2, failed: 1, rejected: 1, pending: 0 },
  tools: [{ name: 'search_docs', calls: 7, median_ms: 1200, errors: 2 }], waits: [5, 30, 90, 600],
  articles: [{ id: 18, title: 'Otomatik ödeme', retrieved: 5, cited: 0 }, { id: 1, title: 'İade politikası', retrieved: 2, cited: 2 }],
}

describe('Overview', () => {
  it('kanal ve kategori filtresi adrese ve isteğe girer, aralık korunur', async () => {
    mockApi({ '/me': me('VIEWER'), '/overview': overview })
    renderAt('/overview?range=90', '/overview', <Overview />)
    await userEvent.selectOptions(await screen.findByLabelText('Kanal'), 'MAIL')
    await userEvent.selectOptions(screen.getByLabelText('Kategori'), 'PAYMENT')
    expect(await screen.findByRole('note')).toHaveTextContent('talebe bağlı')
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain('/overview?range=90&channel=MAIL&category=PAYMENT')
  })
  it('en çok gelen talepler: sayı, önceki döneme göre değişim, hâlâ açık', async () => {
    mockApi({ '/me': me('VIEWER'), '/overview': overview })
    renderAt('/overview', '/overview', <Overview />)
    const row = async (name: string) => (await screen.findByText(name, { selector: 'li span' })).closest('li')!
    expect(await row('Ödeme')).toHaveTextContent('120↑ +3030')
    expect(await row('Hesap')).toHaveTextContent('40↓ −155')
  })
  it('kuyruk bağlantıları, huni kayıpları, araç hataları ve ısı haritasının zirvesi', async () => {
    mockApi({ '/me': me('APPROVER'), '/overview': overview })
    renderAt('/overview', '/overview', <Overview />)
    expect(await screen.findByText('Kısıtlama')).toBeInTheDocument()
    expect(screen.getByText('Kısıtlama').closest('a')).toHaveAttribute('href', '/tickets/5')
    expect(screen.getByText('Talep #5').closest('a')).toHaveAttribute('href', '/agent/runs/r1')
    // Kanal ikonu: formdan gelen talep işaretli (erişilebilir adıyla); örnek veride ikon yok.
    expect(within(screen.getByText('Kısıtlama').closest('a')!).getByRole('img', { name: 'Kanal: Form' })).toBeInTheDocument()
    expect(within(screen.getByText('Talep #5').closest('a')!).queryByRole('img')).toBeNull()
    expect(screen.getByText('+6, önceki 30 güne göre')).toBeInTheDocument()
    expect(screen.getByText('6 görev yazma işlemi gerektirmedi')).toBeInTheDocument()
    expect(screen.getByText('1 uygulanamadı')).toBeInTheDocument()
    expect(screen.getByText('2 hata')).toBeInTheDocument()
    // 7 gün × 24 saat; en yoğun hücrenin değeri hücrenin içine yazılır.
    const map = screen.getByRole('img', { name: /en yoğun Çarşamba 10:00 ile 9 talep/ })
    expect(map.querySelectorAll('[data-cell]')).toHaveLength(168)
    // Bekleme dağılımı: 4 karar noktası; 600 dk 8 saat sınırında kenara çekilir.
    expect(screen.getByRole('img', { name: 'son 30 gün: 4 kararın bekleme süreleri' }).querySelectorAll('circle')).toHaveLength(4 + 2)
  })

  it('ilk adımlar kutusu sadece boş şirkette, ayar sayfalarına bağlı', async () => {
    mockApi({ '/me': me('OWNER'), '/overview': { ...overview, getting_started: true } })
    renderAt('/overview', '/overview', <Overview />)
    const box = await screen.findByRole('region', { name: 'İlk adımlar' })
    expect(within(box).getAllByRole('link').map((a) => a.getAttribute('href')))
      .toEqual(['/settings/crawl', '/settings/data', '/settings/widget', '/settings/team'])
  })

  it('dolu şirkette ilk adımlar kutusu yok', async () => {
    mockApi({ '/me': me('OWNER'), '/overview': overview })
    renderAt('/overview', '/overview', <Overview />)
    await screen.findByText('Kısıtlama')
    expect(screen.queryByRole('region', { name: 'İlk adımlar' })).toBeNull()
  })

  it('en çok kullanılan makaleler: getirilen ve kaynak gösterilen ayrı, makaleye bağlı', async () => {
    mockApi({ '/me': me('APPROVER'), '/overview': overview })
    renderAt('/overview', '/overview', <Overview />)
    const link = await screen.findByRole('link', { name: 'Otomatik ödeme' })
    expect(link).toHaveAttribute('href', '/articles/18/edit')
    const row = link.closest('li')!
    expect(row).toHaveTextContent('5')
    expect(row).toHaveTextContent('0')
    expect(screen.getByText('1 makale getirildi ama hiç kaynak gösterilmedi')).toBeInTheDocument()
  })

  it('ısı haritası ve bekleme dağılımı klavyeyle gezilir, değer kutusu çıkar', async () => {
    mockApi({ '/me': me('APPROVER'), '/overview': overview })
    renderAt('/overview', '/overview', <Overview />)
    const map = await screen.findByRole('img', { name: /en yoğun/ })
    act(() => map.focus())  // zirve hücreden başlar
    expect(tipOf(map)).toHaveTextContent('Çarşamba 10:00')
    expect(tipOf(map)).toHaveTextContent('Gelen talep9')
    await userEvent.keyboard('{ArrowRight}{ArrowDown}')
    expect(tipOf(map)).toHaveTextContent('Perşembe 11:00')
    expect(tipOf(map)).toHaveTextContent('Gelen talep1')
    const waits = screen.getByRole('img', { name: /kararın bekleme süreleri/ })
    act(() => waits.focus())  // ortanca karardan başlar: [5, 30, 90, 600] → 90 dk, kararların %75'i ≤
    expect(tipOf(waits)).toHaveTextContent('1 sa 30 dk')
    expect(tipOf(waits)).toHaveTextContent('%75')
    act(() => waits.blur())
    expect(tipOf(waits)).toBeNull()
  })

  it('tarih aralığı adreste tutulur ve API\'ye gider', async () => {
    mockApi({ '/me': me('APPROVER'), '/overview': overview })
    const asked = (q: string) => vi.mocked(fetch).mock.calls.some(([u]) => String(u).endsWith(`/overview?range=${q}`))
    renderAt('/overview?range=all', '/overview', <Overview />)
    expect(await screen.findByRole('button', { name: 'Tümü', pressed: true })).toBeInTheDocument()
    await waitFor(() => expect(asked('all')).toBe(true))
    await userEvent.click(screen.getByRole('button', { name: '7 gün' }))
    await waitFor(() => expect(asked('7')).toBe(true))
    expect(screen.getByRole('button', { name: '7 gün', pressed: true })).toBeInTheDocument()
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
    expect(screen.getByRole('img', { name: 'Görev başarısı 0,79, önceki 0,60' })).toBeInTheDocument()  // çubuk
    expect(screen.getByText('kararsız')).toBeInTheDocument()
    expect(screen.getByText('must_refuse')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /^Plan sorusu/ }))
    expect(screen.queryByText('Mars?')).toBeNull()
    expect(screen.getAllByText('Son 30 günde model çağrısı yok').length).toBeGreaterThan(0)
  })
})

describe('Quality grafikleri', () => {
  const local = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  const today = local(new Date())
  const quality = { eval: null, cost_by_day: [
    { day: today, model: 'gemini-3.5-flash-lite', input_tokens: 5138, output_tokens: 85, cost_usd: '0.0017539' },
    { day: today, model: 'qwen3:8b', input_tokens: 2000, output_tokens: 40, cost_usd: '0' }] }

  const mockQuality = () => mockApi({ '/me': me('VIEWER'), '/overview': overview, '/quality': quality, '/evals/agent': { reports: [], baseline: null },
    '/evals/search': { reports: [], baseline: null }, '/evals/injection': { reports: [], baseline: null } })

  it('ajan görevleri: seri başına yığılmış sütun; lejantta seriye gelince diğerleri soluk; odakta gün, → sonraki gün', async () => {
    mockQuality()
    renderAt('/quality', '/quality', <Quality />)
    const runs = await screen.findByRole('img', { name: /ajan görevi/ })
    expect(runs.querySelectorAll('.recharts-bar')).toHaveLength(4)
    await userEvent.hover(screen.getByRole('button', { name: 'Hata' }))
    expect([...runs.querySelectorAll('.recharts-bar')].map((b) => b.classList.contains('opacity-20'))).toEqual([true, true, false, true])
    await userEvent.unhover(screen.getByRole('button', { name: 'Hata' }))
    act(() => runs.focus())
    await waitFor(() => expect(tipOf(runs)).toHaveTextContent('Toplam0'))  // 10 Aralık: done = 0 % 3
    await userEvent.keyboard('{ArrowRight}')
    await waitFor(() => expect(tipOf(runs)).toHaveTextContent('Toplam1'))
  })

  it('maliyet: token çizgileri ve maliyet sütunları iki grafik; ipucunda token, maliyet ve model kırılımı', async () => {
    mockQuality()
    renderAt('/quality', '/quality', <Quality />)
    const cost = await screen.findByRole('img', { name: 'Son 30 günde günlük token ve maliyet' })
    expect(cost.closest('figure')!.querySelectorAll('svg.recharts-surface')).toHaveLength(2)
    act(() => cost.focus())
    await userEvent.keyboard('{ArrowRight>29/}')  // odak ilk günde açılır; bugün 30. gün
    await waitFor(() => expect(tipOf(cost)).toHaveTextContent('7.138'))  // girdi token: iki modelin toplamı
    expect(tipOf(cost)).toHaveTextContent('$0,0018')
    expect(tipOf(cost)).toHaveTextContent('gemini-3.5-flash-lite')
  })
})

const endpoint = { id: 1, url: 'https://hooks.example.com/opsagent', events: ['reply.approved'], active: true, secret_version: 1,
  created_at: '2026-12-25T10:00:00Z' }
const delivery = { id: 'd1', endpoint_id: 1, event: 'reply.approved', status: 'FAILED', attempts: 6, last_status_code: 500,
  last_error: 'HTTP 500', next_attempt_at: null, delivered_at: null, created_at: '2026-12-25T10:01:00Z', payload: {} }

describe('Webhooks', () => {
  it('silme ve sır yenileme panel içi onay penceresi ister; vazgeçince istek gitmez', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/webhooks': [endpoint], 'DELETE /webhooks/1': null,
      'POST /webhooks/1/rotate': { secret: 'whsec_new' } })
    renderAt('/settings/webhooks', '/settings/webhooks', <Webhooks />)
    await menu('Sil')
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Geri alınamaz')
    await userEvent.click(screen.getByRole('button', { name: 'Vazgeç' }))
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    await menu('Sırrı yenile')
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Yenile' }))
    expect(await screen.findByText('whsec_new')).toBeInTheDocument()
    await menu('Sil')
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true))
  })

  it('webhook ekleyince sır bir kez gösterilir', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/webhooks': [], 'POST /webhooks': { ...endpoint, secret: 'whsec_abc123' } })
    renderAt('/settings/webhooks', '/settings/webhooks', <Webhooks />)
    await userEvent.click(screen.getByRole('button', { name: 'Adres ekle' }))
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
    renderAt('/settings/webhooks/deliveries', '/settings/webhooks/deliveries', <WebhookDeliveries />)
    expect(await screen.findByText('HTTP 500')).toBeInTheDocument()
    expect(within(screen.getByRole('table')).getByText('Başarısız')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Bekliyor' }))
    expect(screen.getByText('Gönderim yok')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Hepsi' }))
    await userEvent.click(screen.getByRole('button', { name: 'Yeniden gönder' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/webhooks/deliveries/d1/resend')).toBe(true))
  })
})

describe('DataIO', () => {
  it('makale dosyaları: önizleme, okunamayan dosya ötekini engellemez, yayındaki makale uyarısı, kaydet', async () => {
    const file = (o: object) => ({ name: 'iade.docx', outcome: 'created', title: 'İade', paragraphs: 3, excerpt: '14 gün içinde', published: false, article_id: null, message: '', ...o })
    const files = [file({}), file({ name: 'plan.pdf', outcome: 'updated', title: 'Planlar', published: true, article_id: 7 }),
      file({ name: 'tarama.pdf', outcome: 'error', title: '', excerpt: '', message: 'Bu PDF’te okunacak metin yok' })]
    const calls = mockApi({ '/me': me('OWNER'), 'POST /import/articles': (n: number) => ({ files, saved: n > 1 }) })
    renderAt('/settings/data?tab=articles', '/settings/data', <DataIO />)
    expect(screen.queryByRole('link', { name: /dışa aktar/ })).toBeNull()
    await userEvent.upload(await screen.findByLabelText('Makale dosyalarını seçin'), [new File(['a'], 'iade.docx'), new File(['b'], 'plan.pdf'), new File(['c'], 'tarama.pdf')])
    expect(await screen.findByText('Bu PDF’te okunacak metin yok')).toBeInTheDocument()
    expect(screen.getByText('Bu makale yayında: kaydedince ajan yeni metni okur.')).toBeInTheDocument()
    expect((calls.at(-1)!.body as FormData).getAll('files')).toHaveLength(3)
    await userEvent.click(screen.getByRole('button', { name: '2 makaleyi kaydet' }))
    expect(await screen.findByRole('status')).toHaveTextContent('taslak')
    expect(screen.getByRole('link', { name: 'Planlar' })).toHaveAttribute('href', '/articles/7/edit')
    expect(vi.mocked(fetch).mock.calls.map(([u]) => String(u)).filter((u) => u.includes('import')).map((u) => u.split('=')[1])).toEqual(['true', 'false'])
  })
  it('csv önizleme sayıları ve hatalar gösterir, kaydet düğmesi hata varken kapalı', async () => {
    const calls = mockApi({ '/me': me('OWNER'), 'POST /import/customers': { created: 2, updated: 1, unchanged: 7, saved: false,
      errors: [{ row: 3, message: 'plan_code GOLD bu şirkette yok' }] } })
    renderAt('/settings/data', '/settings/data', <DataIO />)
    const file = new File(['email,company_name\n'], 'musteriler.csv', { type: 'text/csv' })
    await userEvent.click(await screen.findByRole('button', { name: 'Müşteriler' }))
    await userEvent.upload(await screen.findByLabelText('Müşteri dosyası seçin'), file)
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
  it('anahtar yenileme onay penceresinden geçer', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/widget': widgetCfg, 'POST /widget/rotate-key': { ...widgetCfg, public_key: 'wk_new' } })
    renderAt('/settings/widget/install', '/settings/widget/install', <WidgetInstall />)
    await userEvent.click(await screen.findByRole('button', { name: 'Anahtarı yenile' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Eski anahtar hemen çalışmayı bırakır')
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Yenile' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
  })

  const { public_key: _key, snippet: _snippet, ...body } = { ...widgetCfg, allowed_origins: ['https://ornek.com'] }

  it('kurulum: script satırı, site ekleme, formu açma; diğer ayarlar korunur', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/widget': widgetCfg, 'PUT /widget': { ...widgetCfg, allowed_origins: ['https://ornek.com'] } })
    const puts = () => calls.filter((c) => c.method === 'PUT').map((c) => c.body)
    renderAt('/settings/widget/install', '/settings/widget/install', <WidgetInstall />)
    expect(await screen.findByText(/data-key="wk_abc"/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('İzinli siteler'), 'https://ornek.com{enter}')
    expect(await screen.findByText('https://ornek.com')).toBeInTheDocument()
    expect(puts()).toEqual([body])
    await userEvent.click(screen.getByLabelText('Widget açık'))
    await waitFor(() => expect(puts()[1]).toEqual({ ...body, enabled: true }))
    await userEvent.click(screen.getByRole('button', { name: 'https://ornek.com sitesini kaldır' }))
    await waitFor(() => expect(puts()[2]).toEqual({ ...body, allowed_origins: [] }))
  })

  it('görünüm: yer ve dil kaydedilir, izinli siteler korunur', async () => {
    const cfg = { ...widgetCfg, allowed_origins: ['https://ornek.com'] }
    const calls = mockApi({ '/me': me('OWNER'), '/widget': cfg, 'PUT /widget': cfg })
    renderAt('/settings/widget', '/settings/widget', <WidgetSettings />)
    await userEvent.click(await screen.findByLabelText('Sayfa içi'))
    await userEvent.click(screen.getByRole('button', { name: 'English' }))
    await userEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ ...body, placement: 'inline', language: 'en' }))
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
    expect(screen.getByText('Form').querySelector('svg')).toBeInTheDocument()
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

it('tarama bitince makalelere yönlendirir', async () => {
  mockApi({ '/me': me('OWNER'), '/crawl': (n: number) => (n === 1 ? crawlSrc : { ...crawlSrc, last_finished_at: '2026-12-27T10:00:00Z' }), 'POST /crawl/run': { queued: true } })
  renderAt('/settings/crawl', '/settings/crawl', <CrawlSettings />)
  await userEvent.click(await screen.findByRole('button', { name: 'Şimdi tara' }))
  expect(await screen.findByText(/Tarama kuyruğa alındı/)).toBeInTheDocument()
  expect(await screen.findByRole('link', { name: 'Makalelere git' }, { timeout: 4500 })).toHaveAttribute('href', '/articles')
  expect(screen.queryByText(/Tarama kuyruğa alındı/)).toBeNull()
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

describe('Makale silme', () => {
  const own = { id: 8, slug: 'iade', title: 'İade', body: 'metin', kind: 'HELP', status: 'DRAFT', updated_at: '2026-12-26T10:00:00Z', source: 'MANUAL', source_url: null }
  const crawled = { ...own, id: 9, slug: 'fatura', title: 'Fatura', source: 'CRAWL', source_url: 'https://help.example.com/f' }

  it('listede onay sorar, sayfaya gitmez; taranan makalede menü yok', async () => {
    const calls = mockApi({ '/me': me('APPROVER'), '/articles': [own, crawled], 'DELETE /articles/8': null })
    renderAt('/articles', '/articles', <Articles />)
    expect(await screen.findAllByRole('button', { name: 'Diğer işlemler' })).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Diğer işlemler' }))
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Sil' }))
    expect(await screen.findByText(/“İade” silinecek.*Geri alınamaz/)).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    await userEvent.click(screen.getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true))
    expect(screen.getByText('Fatura')).toBeInTheDocument()
  })

  it('temsilci silemez, onaylayan makale sayfasından siler', async () => {
    mockApi({ '/me': me('AGENT'), '/articles/8': own })
    const { unmount } = renderAt('/articles/8/edit', '/articles/:id/edit', <ArticleEdit />)
    expect(await screen.findByRole('button', { name: 'Kaydet' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sil' })).toBeNull()
    unmount()
    const calls = mockApi({ '/me': me('APPROVER'), '/articles/8': own, 'DELETE /articles/8': null })
    renderAt('/articles/8/edit', '/articles/:id/edit', <ArticleEdit />)
    await userEvent.click(await screen.findByRole('button', { name: 'Sil' }))
    await userEvent.click((await screen.findAllByRole('button', { name: 'Sil' })).at(-1)!)
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true))
    expect(calls.some((c) => c.method === 'PUT')).toBe(false)
  })
})

it('makale kaynak numaraları sunucudaki bölme kuralıyla aynı (app/services/docs.py::split)', () => {
  const nos = (...lens: number[]) => sections(lens.map((n) => 'a'.repeat(n)).join('\n\n')).flatMap((x) => (x.no ? [[x.text.length, x.no]] : []))
  expect(nos(250, 300)).toEqual([[250, 1], [300, 2]])
  expect(nos(50, 300, 400)).toEqual([[50, 1], [400, 2]])      // kısa paragraf sonrakiyle birleşir
  expect(nos(250, 60)).toEqual([[250, 1]])                     // sondaki kısa parça öncekine eklenir
  expect(nos(1300, 250)).toEqual([[1300, 1], [250, 3]])        // uzun parça ikiye bölünür
  expect(nos(1150, 100)).toEqual([[1150, 1], [100, 2]])        // öncekine sığmayan kısa parça ayrı
  expect(nos(30)).toEqual([[30, 1]])
  expect(sections('').some((x) => x.no)).toBe(false)
})

describe('McpSettings', () => {
  const server = { id: 1, name: 'odeme_sistemi', label: 'Ödeme sistemi', url: 'https://billing.example.com/mcp', auth: 'token', token_version: 1, active: true,
    enabled_tools: [], last_checked_at: '2026-12-27T10:00:00Z', last_error: null, created_at: '2026-12-27T09:00:00Z',
    tools: [{ name: 'get_payments', description: 'Müşterinin son ödemeleri', read_only: true, agent_name: 'odeme_sistemi__get_payments' },
      { name: 'cancel', description: '', read_only: null, agent_name: 'odeme_sistemi__cancel' },
      { name: 'x'.repeat(70), description: 'uzun', read_only: true, agent_name: null }] }

  it('sunucu ekleyince token bir kez gösterilir', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mcp-servers': [], 'POST /mcp-servers': { ...server, tools: [], token: 'mcpt_abc' } })
    renderAt('/settings/mcp', '/settings/mcp', <McpSettings />)
    await userEvent.click(await screen.findByRole('button', { name: 'Sunucu bağla' }))
    await userEvent.type(await screen.findByLabelText(/^Ad(?!res)/), 'Ödeme sistemi')
    await userEvent.type(screen.getByLabelText('Adres'), server.url)
    await userEvent.click(screen.getByRole('button', { name: 'Bağla' }))
    expect(await screen.findByText('mcpt_abc')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')!.body).toEqual({ label: 'Ödeme sistemi', url: server.url, auth: 'token' })
  })

  it('araç kutusu izin listesini gönderir; salt okunur demeyen araçta uyarı, uymayan ad kapalı', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mcp-servers': [server],
      'PUT /mcp-servers/1/tools': { ...server, enabled_tools: ['get_payments'] } })
    renderAt('/settings/mcp', '/settings/mcp', <McpSettings />)
    await userEvent.click(await screen.findByRole('checkbox', { name: /get_payments/ }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ names: ['get_payments'] }))
    // Salt okunur demeyen araç onay grubunda.
    const write = screen.getByRole('heading', { name: 'Onayınızla çalışır' }).closest('section')!
    expect(within(write).getAllByRole('checkbox')).toHaveLength(1)
    expect(within(write).getByRole('checkbox', { name: /^Cancel/ })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /xxxx/ })).toBeDisabled()
  })

  it('silme ve token yenileme onay penceresi ister', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mcp-servers': [server], 'DELETE /mcp-servers/1': null,
      'POST /mcp-servers/1/rotate': { token: 'mcpt_new' } })
    renderAt('/settings/mcp', '/settings/mcp', <McpSettings />)
    await menu('Token yenile')
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Eski token hemen çalışmayı bırakır')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Yenile' }))
    expect(await screen.findByText('mcpt_new')).toBeInTheDocument()
    await menu('Sil')
    const del = await screen.findByRole('alertdialog')
    expect(del).toHaveTextContent('Ödeme sistemi')
    await userEvent.click(within(del).getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true))
  })

  it('yeniden adlandırma: Esc vazgeçer, kaydedince sadece görünen ad gider', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/mcp-servers': [server], 'PATCH /mcp-servers/1': { ...server, label: 'Fatura' } })
    renderAt('/settings/mcp', '/settings/mcp', <McpSettings />)
    await menu('Yeniden adlandır')
    const box = screen.getByRole('textbox', { name: 'Görünen ad' })
    expect(box).toHaveValue('Ödeme sistemi')
    await userEvent.type(box, '{Escape}')
    expect(screen.queryByRole('textbox', { name: 'Görünen ad' })).toBeNull()
    await menu('Yeniden adlandır')
    await userEvent.clear(screen.getByRole('textbox', { name: 'Görünen ad' }))
    await userEvent.type(screen.getByRole('textbox', { name: 'Görünen ad' }), 'Fatura{Enter}')
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ label: 'Fatura' }))
  })

  it('görünen ad ve açıklama önde, teknik adlar ikinci planda; açıklamasız araç okunur ad alır', async () => {
    mockApi({ '/me': me('OWNER'), '/mcp-servers': [server] })
    renderAt('/settings/mcp', '/settings/mcp', <McpSettings />)
    expect(await screen.findByText('Ödeme sistemi')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Müşterinin son ödemeleri/ })).toHaveAccessibleName(/get_payments/)
    expect(screen.getByRole('checkbox', { name: /^Cancel/ })).toBeInTheDocument()
    expect(screen.getByText('Araçları getir', { selector: 'ol *' })).toBeInTheDocument() // üç adımlı rehber
  })
})

const team = {
  members: [
    { user_id: 1, email: 'sahip@example.com', role: 'OWNER', joined_at: '2026-12-01T08:00:00Z' },
    { user_id: 3, email: 'temsilci@example.com', role: 'AGENT', joined_at: '2026-12-02T08:00:00Z' },
  ],
  invites: [{ id: 7, email: 'bekleyen@example.com', role: 'VIEWER', invited_by: 'sahip@example.com', expires_at: '2027-01-03T08:00:00Z', created_at: '2026-12-27T08:00:00Z' }],
}

describe('TeamSettings', () => {
  it('üyeleri ve bekleyen davetleri listeler, davet gönderir', async () => {
    const calls = mockApi({ '/me': me('OWNER'), '/team': team, 'POST /team/invites': team.invites[0] })
    renderAt('/settings/team', '/settings/team', <TeamSettings />)
    expect(await screen.findByText('temsilci@example.com')).toBeInTheDocument()
    expect(screen.getByText('bekleyen@example.com')).toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Davet et' }))
    await user.type(await screen.findByLabelText('E-posta'), 'yeni@example.com')
    await user.click(screen.getByRole('radio', { name: 'Onaylayan' }))
    await user.click(screen.getByRole('button', { name: 'Davet gönder' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ email: 'yeni@example.com', role: 'APPROVER' }))
  })

  it('rol değişikliği reddedilince sunucunun mesajını gösterir', async () => {
    mockApi({ '/me': me('OWNER'), '/team': team, 'PATCH /team/members/1': new ApiFail(409, 'Şirketin son sahibi çıkarılamaz ya da rolü düşürülemez.') })
    renderAt('/settings/team', '/settings/team', <TeamSettings />)
    const select = await screen.findByLabelText('sahip@example.com rolü')
    await userEvent.setup().selectOptions(select, 'VIEWER')
    expect(await screen.findByRole('alert')).toHaveTextContent('son sahibi')
  })
})

describe('Demo şirketi', () => {
  const demoMe = { ...me('OWNER'), tenant_kind: 'DEMO', demo_urls: ['http://127.0.0.1:8050/mcp', 'http://127.0.0.1:8040/'] }
  it.each([
    ['Webhooks', <Webhooks />, '/settings/webhooks', '/webhooks', 'Giden kutusuna'],
    ['CrawlSettings', <CrawlSettings />, '/settings/crawl', '/crawl', 'http://127.0.0.1:8040/'],
    ['McpSettings', <McpSettings />, '/settings/mcp', '/mcp-servers', 'http://127.0.0.1:8050/mcp'],
  ])('%s: demoda açık, üstte demo notu', async (_name, page, path, api, note) => {
    const calls = mockApi({ '/me': demoMe })
    renderAt(path, path, page)
    expect(await screen.findByText((t) => t.includes(note))).toBeInTheDocument()
    await waitFor(() => expect(calls.some((c) => c.url === api)).toBe(true))
  })

  it('widget: demoda örnek müşteri sayfası bağlantısı', async () => {
    mockApi({ '/me': demoMe, '/widget': widgetCfg })
    renderAt('/settings/widget/install', '/settings/widget/install', <WidgetInstall />)
    expect(await screen.findByRole('link', { name: 'Örnek müşteri sayfasını aç' }))
      .toHaveAttribute('href', `/demo/site?key=${widgetCfg.public_key}`)
  })

  it('giden kutusu: sadece kendi kökenimizdeki bağlantı tıklanır', async () => {
    const own = `${window.location.origin}/invite/abc`
    mockApi({ '/me': demoMe, '/outbox': [
      { id: 2, kind: 'MAIL', recipient: 'ayse@demo.invalid', subject: 'Davet', body: `Kabul için: ${own}\nBaşka: https://evil.example/x`, created_at: '2026-12-27T20:00:00Z' },
      { id: 1, kind: 'WEBHOOK', recipient: 'https://hooks.example/a', subject: 'webhook.test', body: 'webhook-id: x\n\n{}', created_at: '2026-12-27T19:00:00Z' },
    ] })
    renderAt('/outbox', '/outbox', <Outbox />)
    expect(await screen.findByRole('link', { name: own })).toHaveAttribute('href', own)
    expect(screen.queryByRole('link', { name: 'https://evil.example/x' })).toBeNull()
    expect(screen.getByText((t) => t.includes('https://evil.example/x'))).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /webhook.test/ }))
    expect(screen.getByRole('article', { name: 'webhook.test' })).toHaveTextContent('webhook-id: x')
  })
})

it('demoda davet: sadece ad yazılır, @demo.invalid eklenir, not görünür', async () => {
  const calls = mockApi({ '/me': { ...me('OWNER'), tenant_kind: 'DEMO' }, '/team': team, 'POST /team/invites': {} })
  renderAt('/settings/team', '/settings/team', <TeamSettings />)
  expect(await screen.findByText('temsilci@example.com')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Davet et' }))
  expect(await screen.findByText('Demoda davet sahte adreslere gider, e-posta Giden kutusuna düşer.')).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Ad'), 'ayse')
  expect(screen.getByText('@demo.invalid')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Davet gönder' }))
  await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ email: 'ayse@demo.invalid', role: 'AGENT' }))
})

describe('Kayıtla gelen şirket', () => {
  const signup = { ...me('OWNER'), tenant_kind: 'SIGNUP' }
  it('Kalite: eval raporu istenmez, kendi maliyeti ve açıklama görünür', async () => {
    const calls = mockApi({ '/me': signup, '/overview': overview, '/quality': { eval: null, cost_by_day: [] } })
    renderAt('/quality', '/quality', <Quality />)
    expect(await screen.findByText('Bu şirkette henüz ölçüm koşulmadı.')).toBeInTheDocument()
    expect(screen.queryByText(/python -m eval/)).toBeNull()
    expect(calls.some((c) => c.url.startsWith('/evals'))).toBe(false)
  })
  it('İzler: sadece canlı görevler, eval sekmesi yok', async () => {
    const calls = mockApi({ '/me': signup, '/agent/runs': [] })
    renderAt('/traces?tab=eval', '/traces', <Traces />)
    await waitFor(() => expect(calls.some((c) => c.url === '/agent/runs')).toBe(true))
    expect(screen.queryByRole('tab')).toBeNull()
    expect(calls.some((c) => c.url.startsWith('/evals'))).toBe(false)
  })
})
