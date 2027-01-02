import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { ApiFail, me, mockApi, renderAt } from '../test/render'
import WorkQueue from './WorkQueue'

afterEach(() => vi.restoreAllMocks())

const item = (kind: string, id: string, title: string, claim: object | null = null) => ({ kind, id, title, claim, ticket_id: kind === 'run' ? null : 5, run_id: kind === 'draft' ? null : 'r1',
  detail: kind === 'run' ? 'MAX_STEPS' : '', created_at: '2026-12-23T10:00:00Z', channel: 'MAIL', priority: kind === 'run' ? null : 'HIGH' })
const other = { by: 'onay@example.com', at: '2026-12-23T11:00:00Z', mine: false }
const board = { more: false, items: [item('action', 'a1', 'Talep #5'), item('draft', '7', 'Çift çekim', { ...other, mine: true }), item('run', 'r1', 'Özet çıkar', other)] }
const open = (role: string, routes = {}) => { const calls = mockApi({ '/me': me(role), '/queue': board, ...routes }); renderAt('/work', '/work', <WorkQueue />); return calls }
const row = async (name: string) => (await screen.findByText(name)).closest('tr') as HTMLElement

it('işler doğru sayfaya gider; süzgeç kendi işimi ve sahipsizi ayırır', async () => {
  open('AGENT')
  expect(within(await row('Talep #5')).getByRole('link')).toHaveAttribute('href', '/agent/runs/r1')
  expect(within(await row('Çift çekim')).getByRole('link')).toHaveAttribute('href', '/tickets/5')
  await userEvent.click(screen.getByRole('button', { name: 'Benim (1)' }))
  expect(screen.queryByText('Talep #5')).toBeNull()
  expect(screen.getByText('Siz')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Sahipsiz (1)' }))
  expect(screen.getByText('Talep #5')).toBeInTheDocument()
})

it('üstlenme; başkası önce aldıysa kimde olduğu yazar', async () => {
  const calls = open('AGENT', { 'PUT /queue/action/a1/claim': new ApiFail(409, 'Bu işi onay@example.com üstlenmiş.') })
  await userEvent.click(within(await row('Talep #5')).getByRole('button', { name: 'Ben alıyorum' }))
  expect(await screen.findByText(/onay@example.com üstlenmiş/)).toBeInTheDocument()
  expect(calls.filter((c) => c.url === '/queue').length).toBeGreaterThan(1)
})

it('devralma ve kapatma onay ister', async () => {
  const calls = open('AGENT', { 'PUT /queue/run/r1/claim': null, 'POST /queue/run/r1/close': null })
  const confirm = async (name: string) => {
    await userEvent.click(within(await row('Özet çıkar')).getByRole('button', { name }))
    const n = calls.filter((c) => c.method !== 'GET').length
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name }))
    await waitFor(() => expect(calls.filter((c) => c.method !== 'GET')).toHaveLength(n + 1))
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  }
  await confirm('Devral')
  await confirm('Kapat')
  expect(calls.filter((c) => c.method !== 'GET').map((c) => [c.method, c.url, c.body])).toEqual([
    ['PUT', '/queue/run/r1/claim', { take_over: true }], ['POST', '/queue/run/r1/close', {}]])
})

it('izleyici listeyi görür, düğme görmez', async () => {
  open('VIEWER')
  await row('Talep #5')
  expect(screen.queryByRole('button', { name: 'Ben alıyorum' })).toBeNull()
})
