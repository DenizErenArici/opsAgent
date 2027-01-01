import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import en from '../locales/en.json'
import tr from '../locales/tr.json'
import Webhooks from '../pages/Webhooks'
import { me, mockApi, renderAt } from '../test/render'
import type { Overview } from '../types'

const overview: Overview = { pending_approvals: 0, open_tickets: 0, range_days: 30, getting_started: false, runs: 0, runs_prev: null, approval_wait_minutes: null,
  runs_by_day: [], queue: [], heat: Array.from({ length: 7 }, () => Array(24).fill(0)), topics: [], tools: [], waits: [], articles: [],
  funnel: { runs: 0, proposed: 0, approved: 0, executed: 0, failed: 0, undone: 0, rejected: 0, pending: 0 } }
beforeEach(() => localStorage.removeItem('tour:main:1'))
afterEach(() => vi.restoreAllMocks())

const title = (k: 'overview' | 'queue' | 'tickets' | 'admin' | 'help') => tr.tour.steps.main[k].title
const open = (role: string) => { mockApi({ '/me': me(role), '/overview': overview }); return renderAt('/overview', '/*', <App />) }
const heading = (name: string) => screen.findByRole('heading', { name, level: 2 })

describe('tanıtım turu', () => {
  it('iki dilde aynı adımlar var', () => {
    const shape = (x: object) => Object.entries(x).map(([k, v]) => [k, Object.keys(v)])
    expect(shape(en.tour.steps)).toEqual(shape(tr.tour.steps))
  })

  it('ilk girişte açılır, sırayla ilerler, gerisi kararır', async () => {
    open('VIEWER')
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent(tr.tour.steps.main.overview.text)
    expect(document.querySelectorAll('.tour-hole')).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'İleri' }))
    expect(dialog).toHaveTextContent(tr.tour.steps.main.queue.text)
    await userEvent.click(screen.getByRole('button', { name: 'Geri' }))
    expect(dialog).toHaveTextContent(tr.tour.steps.main.overview.text)
  })

  it.each([['VIEWER', false], ['OWNER', true]] as const)('%s: sonuna kadar gider, Yönetim adımı %s', async (role, admin) => {
    open(role)
    const dialog = await screen.findByRole('dialog')
    let seen = ''
    while (screen.queryByRole('button', { name: 'İleri' })) {
      seen += dialog.textContent
      await userEvent.click(screen.getByRole('button', { name: 'İleri' }))
    }
    expect(seen.includes(tr.tour.steps.main.admin.items[2].text)).toBe(admin)
    expect(dialog).toHaveTextContent(title('help'))
    await userEvent.click(screen.getByRole('button', { name: 'Bitir' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('kapatılınca bir daha kendiliğinden açılmaz, ampul yeniden açar', async () => {
    const first = open('VIEWER')
    await userEvent.click(await screen.findByRole('button', { name: 'Turu kapat' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    first.unmount()
    vi.restoreAllMocks()
    open('VIEWER')
    expect(await heading('Onayınızı bekleyenler')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Tanıtım turu' }))
    expect(await screen.findByRole('dialog')).toHaveTextContent(title('overview'))
  })

  it('ayar sayfasının kendi turu var, Esc kapatır', async () => {
    localStorage.removeItem('tour:webhooks:1')
    mockApi({ '/me': me('OWNER'), '/webhooks': [] })
    renderAt('/settings/webhooks', '/settings/webhooks', <Webhooks />)
    expect(await screen.findByRole('dialog')).toHaveTextContent('Webhook nedir?')
    expect(screen.getByText('1 / 3')).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.querySelector('.tour-hole')).toBeNull()
  })
})
