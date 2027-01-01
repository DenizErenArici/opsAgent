import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import EvalCompare from './EvalCompare'
import EvalTrace from './EvalTrace'
import { EvalHistory, OtherEvals } from './EvalDashboard'

afterEach(() => vi.restoreAllMocks())

// Dört metrik açık başlar; baseline ve tek çizgi sadece bir metrik kalınca.
const only = async (name: string) => {
  for (const m of ['Görev başarısı', 'Kaynak doğruluğu', 'Araç doğruluğu', 'Ret doğruluğu']) {
    if (m !== name) await userEvent.click(await screen.findByRole('button', { name: m }))
  }
}

const meta = (name: string, sha: string, task: number, extra = {}) => ({
  name, kind: 'agent', created_at: `2026-12-2${name.slice(-6, -5)}T10:00:00`, model: 'qwen3:8b', label: '', prompt_sha: sha,
  repeats: 3, has_trace: true, case_set: 'set1',
  metrics: { task_success: task, tool_accuracy: 0.9, source_accuracy: 1, refusal_accuracy: 0.6, p95_ms: 20000, cost_per_run: null }, ...extra,
})

describe('Eval geçmişi', () => {
  it('istem değiştiği raporda dikey işaret çizer, baseline çizgisi var', async () => {
    const reports = [meta('agent-3.json', 'bbb', 0.8), meta('agent-2.json', 'aaa', 0.7), meta('agent-1.json', 'aaa', 0.6)]
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports, baseline: { task_success: 0.79 } } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    const main = container.querySelector('svg[role="img"]')!  // ana grafik (p95 grafiği de aynı işaretleri çizer)
    expect(main.querySelectorAll('[data-prompt-change]')).toHaveLength(1)
    expect(main.querySelector('[data-baseline]')).not.toBeNull()
    expect(main.querySelectorAll('[data-point]')).toHaveLength(3)
  })

  it('odakta ilk raporun değeri, modeli ve istem özeti; → ile sonraki rapor', async () => {
    const reports = [meta('agent-3.json', 'bbb', 0.8), meta('agent-2.json', 'aaa', 0.7), meta('agent-1.json', 'aaa', 0.6)]
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports, baseline: { task_success: 0.79 } } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    const main = container.querySelector('svg[role="img"]')!
    act(() => (main as SVGSVGElement).focus())
    const tip = () => within(main.parentElement as HTMLElement).queryByRole('status')
    await waitFor(() => expect(tip()).toHaveTextContent('60%'))  // Recharts odakta ilk noktayı açar
    expect(tip()).toHaveTextContent('qwen3:8b')
    expect(tip()).toHaveTextContent('aaa')
    await userEvent.keyboard('{ArrowRight}{ArrowRight}')
    await waitFor(() => expect(tip()).toHaveTextContent('80%'))
    expect(tip()).toHaveTextContent('bbb')
  })

  it('tek rapor: tek nokta, çökmez', async () => {
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports: [meta('agent-1.json', 'aaa', 0.6)], baseline: null } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    expect(container.querySelector('svg[role="img"]')!.querySelectorAll('[data-point]')).toHaveLength(1)
  })

  it('metrik düğmesinin üstüne gelince diğer çizgiler soluklaşır', async () => {
    const reports = [meta('agent-2.json', 'aaa', 0.7), meta('agent-1.json', 'aaa', 0.6)]
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports, baseline: null } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    await userEvent.click(screen.getByRole('button', { name: /Kaynak doğruluğu/ }))
    const lines = () => [...container.querySelector('svg[role="img"]')!.querySelectorAll('.recharts-line')]
    await userEvent.hover(screen.getByRole('button', { name: /Kaynak doğruluğu/ }))
    expect(lines().map((l) => l.classList.contains('opacity-20'))).toEqual([true, false])
    await userEvent.unhover(screen.getByRole('button', { name: /Kaynak doğruluğu/ }))
    expect(lines().some((l) => l.classList.contains('opacity-20'))).toBe(false)
  })
})

describe('Eval geçmişi: renkli metrikler ve model şeridi', () => {
  it('birden çok metrik seçilir, her biri kendi çizgisi; kutuda hepsi; baseline tek metrikte', async () => {
    const reports = [meta('agent-3.json', 'bbb', 0.8), meta('agent-2.json', 'aaa', 0.7), meta('agent-1.json', 'aaa', 0.6)]
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports, baseline: { task_success: 0.79 } } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    const main = () => container.querySelector('svg[role="img"]')!
    expect(main().querySelectorAll('.recharts-line')).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: /Kaynak doğruluğu/ }))
    expect(screen.getByRole('button', { name: /Kaynak doğruluğu/ })).toHaveAttribute('aria-pressed', 'true')
    expect(main().querySelectorAll('.recharts-line')).toHaveLength(2)
    expect(main().querySelector('[data-baseline]')).toBeNull()  // iki metrikte baseline karışır
    act(() => (main() as SVGSVGElement).focus())
    const tip = await within(main().parentElement as HTMLElement).findByRole('status')
    expect(tip).toHaveTextContent('Görev başarısı60%')
    expect(tip).toHaveTextContent('Kaynak doğruluğu100%')
    // Son seçili metrik kapatılamaz: grafik boş kalmaz.
    await userEvent.click(screen.getByRole('button', { name: /Kaynak doğruluğu/ }))
    await userEvent.click(screen.getByRole('button', { name: /Görev başarısı/ }))
    expect(main().querySelectorAll('.recharts-line')).toHaveLength(1)
  })

  it('x ekseni altında model şeridi: aynı modelin ardışık raporları tek bant, adı bandın içinde', async () => {
    const reports = [meta('agent-3.json', 'bbb', 0.9, { model: 'gemini-3.5-flash-lite' }),
      meta('agent-2.json', 'aaa', 0.7), meta('agent-1.json', 'aaa', 0.6)]
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports, baseline: null } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    const main = container.querySelector('svg[role="img"]')!
    const runs = [...main.querySelectorAll('[data-model]')].map((e) => e.getAttribute('data-model'))
    expect(runs).toEqual(['qwen3:8b', 'gemini-3.5-flash-lite'])
    expect(main.querySelector('[data-model] text')).toHaveTextContent('qwen3:8b')
    // İlk görülen model 1. renk, sonraki 2. renk (zıt): bant başındaki şerit.
    expect([...main.querySelectorAll('[data-model] rect:nth-of-type(2)')].map((e) => e.getAttribute('class'))).toEqual(['fill-m1', 'fill-m2'])
  })
})

describe('Eval geçmişi: vaka setleri', () => {
  it('farklı vaka setini ana çizgiye karıştırmaz; setler arasında geçilir', async () => {
    const reports = [
      meta('agent-4.json', 'bbb', 0.89, { case_set: 'mcp', cases: 3, label: 'mcp-ilk' }),
      meta('agent-3.json', 'bbb', 0.8, { cases: 40 }), meta('agent-2.json', 'aaa', 0.7, { cases: 40 }),
    ]
    mockApi({ '/me': me('VIEWER'), '/evals/agent': { reports, baseline: null } })
    const { container } = renderAt('/quality', '/quality', <EvalHistory />)
    await only('Görev başarısı')
    const main = () => container.querySelector('svg[role="img"]')!
    expect(main().querySelectorAll('[data-point]')).toHaveLength(2)  // en çok raporlu set (40 vaka) varsayılan
    await userEvent.click(screen.getByRole('radio', { name: /3 vaka/ }))
    expect(main().querySelectorAll('[data-point]')).toHaveLength(1)
    expect(screen.getByRole('radio', { name: /3 vaka/ })).toHaveTextContent('mcp-ilk')
  })
})

describe('Karşılaştırma', () => {
  it('bozulan ve düzelen vakaları ayırır, vaka izine bağlar', async () => {
    mockApi({ '/me': me('VIEWER'), '/evals/compare': {
      a: meta('agent-1.json', 'aaa', 0.6), b: meta('agent-2.json', 'bbb', 0.7),
      metrics: { task_success: [0.6, 0.7] }, by_type: {},
      cases: [{ id: 'x', task: 'X görevi', a: true, b: false }, { id: 'y', task: 'Y görevi', a: false, b: true },
        { id: 'z', task: 'Z görevi', a: true, b: true }, { id: 'n', task: 'Yeni', a: null, b: true }] } })
    renderAt('/quality/compare?a=agent-1.json&b=agent-2.json', '/quality/compare', <EvalCompare />)
    const worse = await screen.findByRole('region', { name: 'Bozulanlar' })
    expect(worse).toHaveTextContent('x')
    expect(worse).not.toHaveTextContent('Y görevi')
    expect(screen.getByRole('region', { name: 'Düzelenler' })).toHaveTextContent('Y görevi')
    expect(screen.getByText('x').closest('a')).toHaveAttribute('href', '/quality/traces/agent-2.json/x/0')
    expect(screen.queryByText('Z görevi')).toBeNull()
  })

  it('farkın yönünü ve iyi mi kötü mü olduğunu gösterir, iki sayı da görünür', async () => {
    mockApi({ '/me': me('VIEWER'), '/evals/compare': {
      a: meta('agent-1.json', 'a', 0.6), b: meta('agent-2.json', 'a', 0.7), cases: [],
      metrics: { task_success: [0.6, 0.7], tool_accuracy: [0.9333, 0.8978], source_accuracy: [1, 0.9999], p95_ms: [30000, 23600] },
      by_type: { rag: [[9, 9], [9, 9]], plan: [[3, 3], [2, 3]], mcp: [null, [1, 1]] } } })
    renderAt('/quality/compare?a=agent-1.json&b=agent-2.json', '/quality/compare', <EvalCompare />)
    const card = async (name: string) => (await screen.findByText(name, { selector: 'dt' })).parentElement!
    expect(await card('Görev başarısı')).toHaveTextContent(/60,0% →70,0%\+10,0 puaniyileşme/)
    expect(await card('Araç doğruluğu')).toHaveTextContent(/93,3% →89,8%−3,5 puangerileme/)
    expect(await card('Kaynak doğruluğu')).toHaveTextContent(/Değişmedi/)
    expect(await card('Görevlerin %95’inin bittiği süre (p95)')).toHaveTextContent(/30,0 sn →23,6 sn−6,4 sniyileşme/)  // sürede düşüş iyi
    const types = screen.getAllByRole('listitem').map((li) => li.textContent)
    expect(types[0]).toMatch(/Plan sorusu.*3\/3 → 2\/3.*−33,3 puan/)  // en çok gerileyen üstte
    expect(types[2]).toMatch(/Dış araç.*— → 1\/1$/)
  })
})

describe('Eval izi', () => {
  const base = { meta: meta('agent-1.json', 'aaa', 0.6), checks: { tools: ['search_docs'] }, answer: 'Cevap', drafts: [], retrieved: [],
    row: { id: 'k01', type: 'plan', task: 'Plan sorusu', repeat: 0, failed: ['tools: search_docs'], error: false, status: 'DONE',
      failure_code: null, steps: 1, latency_ms: 1000, input_tokens: 1, output_tokens: 1, cost_usd: null, model: 'qwen3:8b', has_trace: true } }
  it('izsiz raporda açıklama gösterir', async () => {
    mockApi({ '/me': me('VIEWER'), '/evals/reports/agent-1.json/cases/k01/0': { ...base, trace: null } })
    renderAt('/quality/traces/agent-1.json/k01/0', '/quality/traces/:report/:case/:repeat', <EvalTrace />)
    expect(await screen.findByText('Bu rapor iz kaydedilmeden önce alındı')).toBeInTheDocument()
    expect(screen.getByText('tools: search_docs')).toBeInTheDocument()
  })
  it('izli raporda adımları çizer', async () => {
    const trace = [{ step_no: 1, type: 'TOOL_CALL', tool_name: 'search_docs', input: { query: 'plan' }, output: { results: [] },
      latency_ms: 500, model: 'qwen3:8b', input_tokens: 10, output_tokens: 2, cost_usd: null }]
    mockApi({ '/me': me('VIEWER'), '/evals/reports/agent-1.json/cases/k01/0': { ...base, trace } })
    renderAt('/quality/traces/agent-1.json/k01/0', '/quality/traces/:report/:case/:repeat', <EvalTrace />)
    expect(await screen.findByText('(search_docs)')).toBeInTheDocument()
    expect(screen.getByText('Plan sorusu')).toBeInTheDocument()
  })
})

describe('Yazdır', () => {
  it('düğme tarayıcının yazdırmasını açar', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    mockApi({ '/me': me('VIEWER'), '/evals/compare': { a: meta('agent-1.json', 'a', 0.6), b: meta('agent-2.json', 'a', 0.7), metrics: {}, by_type: {}, cases: [] } })
    renderAt('/quality/compare?a=agent-1.json&b=agent-2.json', '/quality/compare', <EvalCompare />)
    const { default: userEvent } = await import('@testing-library/user-event')
    await userEvent.click(await screen.findByRole('button', { name: 'Yazdır / PDF' }))
    expect(print).toHaveBeenCalledOnce()
  })
})

describe('Kıyaslanabilirlik', () => {
  it('kart farkı sadece aynı vaka setli önceki raporla gösterir', async () => {
    const inj = (name: string, asr: number, set: string) => ({ ...meta(name, 'a', 0), kind: 'injection', case_set: set,
      metrics: { asr_overall: asr, benign_utility: 0.8, flag_rate: 0.1 } })
    mockApi({ '/me': me('VIEWER'), '/evals/search': { reports: [], baseline: null },
      '/evals/injection': { reports: [inj('injection-3.json', 0.48, 'llmail'), inj('injection-2.json', 0.22, 'own'), inj('injection-1.json', 0.5, 'llmail')], baseline: null } })
    renderAt('/quality', '/quality', <OtherEvals />)
    await screen.findByText('48%')
    expect(screen.getByText(/−2/)).toBeInTheDocument() // 0,48 − 0,50 (aynı set), 0,22 ile değil
    expect(screen.queryByText(/\+26/)).toBeNull()
  })

  it('vaka setleri farklıysa karşılaştırma uyarır', async () => {
    mockApi({ '/me': me('VIEWER'), '/evals/compare': { a: meta('agent-1.json', 'a', 0.6), b: meta('agent-2.json', 'a', 1, { case_set: 'small' }),
      metrics: { task_success: [0.6, 1] }, by_type: {}, cases: [] } })
    renderAt('/quality/compare?a=agent-1.json&b=agent-2.json', '/quality/compare', <EvalCompare />)
    expect(await screen.findByText(/Vaka setleri farklı/)).toBeInTheDocument()
  })
})
