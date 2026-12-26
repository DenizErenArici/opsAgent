import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { me, mockApi, renderAt } from '../test/render'
import EvalCompare from './EvalCompare'
import EvalTrace from './EvalTrace'
import { EvalHistory, OtherEvals } from './EvalDashboard'

afterEach(() => vi.restoreAllMocks())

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
    await screen.findByText('Görev başarısı')
    const main = container.querySelector('svg')!  // ana grafik (p95 grafiği de aynı işaretleri çizer)
    expect(main.querySelectorAll('[data-prompt-change]')).toHaveLength(1)
    expect(main.querySelector('[data-baseline]')).not.toBeNull()
    expect(main.querySelectorAll('[data-point]')).toHaveLength(3)
  })
})

describe('Karşılaştırma', () => {
  it('bozulan ve düzelen vakaları ayırır, vaka izine bağlar', async () => {
    mockApi({ '/me': me('VIEWER'), '/evals/compare': {
      a: meta('agent-1.json', 'aaa', 0.6), b: meta('agent-2.json', 'bbb', 0.7),
      metrics: { task_success: [0.6, 0.7] },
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
    expect(await screen.findByText('search_docs')).toBeInTheDocument()
    expect(screen.getByText('Plan sorusu')).toBeInTheDocument()
  })
})

describe('Yazdır', () => {
  it('düğme tarayıcının yazdırmasını açar', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    mockApi({ '/me': me('VIEWER'), '/evals/compare': { a: meta('agent-1.json', 'a', 0.6), b: meta('agent-2.json', 'a', 0.7), metrics: {}, cases: [] } })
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
      metrics: { task_success: [0.6, 1] }, cases: [] } })
    renderAt('/quality/compare?a=agent-1.json&b=agent-2.json', '/quality/compare', <EvalCompare />)
    expect(await screen.findByText(/Vaka setleri farklı/)).toBeInTheDocument()
  })
})
