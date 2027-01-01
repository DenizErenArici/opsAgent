import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import RunCompare from './pages/RunCompare'
import { me, mockApi, renderAt } from './test/render'

afterEach(() => vi.restoreAllMocks())

describe('yan menü modülleri', () => {
  it('tıklayınca alt sayfalar açılır; içindeyken kendiliğinden açıktır', async () => {
    mockApi({ '/me': me('OWNER'), '/webhooks': [] })
    renderAt('/settings/webhooks', '/*', <App />)
    expect(await screen.findByRole('link', { name: 'Teslimatlar' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Kurulum' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Widget' }))
    expect(screen.getByRole('link', { name: 'Kurulum' })).toHaveAttribute('href', '/settings/widget/install')
  })

  it('sahip olmayan maili tek bağlantı olarak görür, ayarları görmez', async () => {
    mockApi({ '/me': me('AGENT'), '/plans': [] })
    renderAt('/plans', '/*', <App />)
    expect(await screen.findByRole('link', { name: 'Gelen mailler' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Mail' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Webhooklar' })).toBeNull()
  })
})

it('görev karşılaştırma: "sadece farklar" aynı satırları gizler', async () => {
  const run = (id: string, model: string) => ({ id, question: 'Aynı soru', model, status: 'DONE', answer: 'Aynı cevap', steps: [],
    created_at: '2026-12-23T10:00:00Z', input_tokens: 1, output_tokens: 1, cost_usd: null, pending_actions: [] })
  mockApi({ '/me': me('AGENT'), '/agent/runs/a': run('a', 'qwen3:8b'), '/agent/runs/b': run('b', 'gemini') })
  renderAt('/agent/compare?a=a&b=b', '/agent/compare', <RunCompare />)
  expect(await screen.findAllByText('Aynı cevap')).toHaveLength(2)
  await userEvent.click(screen.getByRole('switch'))
  expect(screen.queryByText('Aynı cevap')).toBeNull()
  expect(screen.getByText('gemini')).toBeInTheDocument()
})
