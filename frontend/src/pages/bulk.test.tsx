import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { Bell } from '../components/Bell'
import { ApiFail, me, mockApi, renderAt } from '../test/render'
import TicketDetail from './TicketDetail'
import Tickets from './Tickets'
import WebhookDeliveries from './WebhookDeliveries'

afterEach(() => vi.restoreAllMocks())

const ticket = (id: number, status = 'OPEN') => ({ id, customer_id: 1, company_name: 'Eval Ltd', subject: `Konu ${id}`, category: 'BILLING',
  priority: 'MEDIUM', status, created_at: '2026-12-23T10:00:00Z', channel: 'WIDGET' })
/** Onay penceresindeki düğme: arkadaki aynı adlı düğmeyle karışmasın. */
const confirm = async (name: string) => userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name }))

it('talepler: hepsi seçilir, onaydan sonra her talebe ayrı istek gider, biri olmazsa nedeni yazar', async () => {
  const calls = mockApi({ '/me': me('AGENT'), '/tickets': [ticket(1), ticket(2), ticket(3, 'WITHDRAWN')],
    'PATCH /tickets/1': new ApiFail(409, 'Talep az önce değişti.'), 'PATCH /tickets/2': ticket(2) })
  renderAt('/tickets', '/tickets', <Tickets />)
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Tümünü seç' }))
  expect(screen.getByText('2 seçili')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox', { name: 'Seç: Konu 3' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Uygula' })).toBeDisabled()
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Değiştir…' }), 'priority:HIGH')
  await userEvent.click(screen.getByRole('button', { name: 'Uygula' }))
  expect(calls.some((c) => c.method === 'PATCH')).toBe(false)
  await confirm('Uygula')
  expect(await screen.findByText('1 kayıtta yapıldı.')).toBeInTheDocument()
  expect(screen.getByText(/1 kayıtta yapılamadı: Talep az önce değişti/)).toBeInTheDocument()
  expect(calls.filter((c) => c.method === 'PATCH').map((c) => [c.url, c.body])).toEqual([1, 2].map((id) => [`/tickets/${id}`, { priority: 'HIGH', seen: { priority: 'MEDIUM' } }]))
})

it('izleyici seçim kutusu görmez', async () => {
  mockApi({ '/me': me('VIEWER'), '/tickets': [ticket(1)] })
  renderAt('/tickets', '/tickets', <Tickets />)
  expect(await screen.findByText('Konu 1')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).toBeNull()
})

it('teslimatlar: sadece başarısız olanlar seçilir', async () => {
  const d = (id: string, status: string) => ({ id, event: 'ticket.created', status, attempts: 6, response_status: 500, last_error: 'HTTP 500',
    created_at: '2026-12-25T10:00:00Z', delivered_at: null, next_attempt_at: null })
  const calls = mockApi({ '/me': me('OWNER'), '/webhooks': [{ id: 1, url: 'https://a.example.com', events: ['ticket.created'], active: true }],
    '/webhooks/1/deliveries': [d('d1', 'FAILED'), d('d2', 'DELIVERED')], 'POST /webhooks/deliveries/d1/resend': d('d1', 'PENDING') })
  renderAt('/settings/webhooks/deliveries', '/settings/webhooks/deliveries', <WebhookDeliveries />)
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Tümünü seç' }))
  const bar = screen.getByText('1 seçili').parentElement as HTMLElement
  await userEvent.click(within(bar).getByRole('button', { name: 'Yeniden gönder' }))
  await confirm('Yeniden gönder')
  expect(await screen.findByText('1 kayıtta yapıldı.')).toBeInTheDocument()
  expect(calls.filter((c) => c.method === 'POST').map((c) => c.url)).toEqual(['/webhooks/deliveries/d1/resend'])
})

it('zil: yeni sayısını gösterir, açılınca en yeni görünen ana kadar okundu sayar, satır ilgili sayfaya gider', async () => {
  const items = [
    { id: 'h1', kind: 'HIGH', at: '2027-01-02T10:00:00Z', title: 'Fatura kesemiyoruz', tool: null, ticket_id: 42, run_id: null, unread: true },
    { id: 'a1', kind: 'APPROVAL', at: '2027-01-02T09:00:00Z', title: null, tool: 'update_ticket_status', ticket_id: null, run_id: 'r1', unread: false }]
  const calls = mockApi({ '/notifications': { items, unread: 1 }, 'POST /notifications/seen': null })
  renderAt('/', '/', <Bell />)
  await userEvent.click(await screen.findByRole('button', { name: 'Bildirimler, 1 yeni' }))
  expect(await screen.findByRole('link', { name: /Yüksek öncelikli talep #42/ })).toHaveAttribute('href', '/tickets/42')
  expect(screen.getByRole('link', { name: /Onayınızı bekleyen öneri/ })).toHaveAttribute('href', '/agent/runs/r1')
  await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ until: '2027-01-02T10:00:00Z' }))
  expect(await screen.findByRole('button', { name: 'Bildirimler' })).toBeInTheDocument()
})

it('talep sayfası önceliği OpsAgent belirlediyse nedenini yazar', async () => {
  mockApi({ '/me': me('AGENT'), '/tickets/1': { ...ticket(1), priority: 'HIGH', messages: [], customer: { id: 1, company_name: 'Eval Ltd', contact_name: 'Ayşe', email: 'a@example.com', phone: null, plan: null }, priority_reason: 'WORK_STOPPED' }, '/plans': [], '/agent/runs': [] })
  renderAt('/tickets/1', '/tickets/:id', <TicketDetail />)
  expect(await screen.findByText('OpsAgent belirledi: iş tamamen durmuş')).toBeInTheDocument()
})
