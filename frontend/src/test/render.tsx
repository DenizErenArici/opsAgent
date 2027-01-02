import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { vi } from 'vitest'

// Sahte API: yol → cevap verisi (fonksiyonsa çağrı sayısına göre). Yapılan istekler calls'ta.
/** mockApi rotası hata dönsün: { 'PATCH /team/members/1': new ApiFail(409, '...') } */
export class ApiFail {
  status: number
  message: string
  code: string
  constructor(status: number, message: string, code = 'ERR') { this.status = status; this.message = message; this.code = code }
}

export function mockApi(routes: Record<string, unknown | ((n: number) => unknown)>) {
  const counts: Record<string, number> = {}
  const calls: { method: string; url: string; body: unknown; headers: Headers }[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input).replace('/api/v1', '').split('?')[0]
    const method = init?.method ?? 'GET'
    calls.push({ method, url, body: typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body, headers: new Headers(init?.headers) })
    const key = `${method} ${url}`
    const entry = routes[key] ?? routes[url]
    counts[key] = (counts[key] ?? 0) + 1
    const data = typeof entry === 'function' ? (entry as (n: number) => unknown)(counts[key]) : entry
    if (data instanceof ApiFail) {
      return new Response(JSON.stringify({ success: false, data: null, error: { code: data.code, message: data.message } }), { status: data.status })
    }
    return new Response(JSON.stringify({ success: true, data }), { status: 200 })
  })
  return calls
}

export function renderAt(path: string, pattern: string, element: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path={pattern} element={element} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

export const me = (role: string) => ({ display: `${role.toLowerCase()}@example.com`, role, user_id: 1, tenant_id: 1, tenant_name: 'Defterix', tenant_kind: 'SEED', demo_urls: [] as string[], csrf_token: 'csrf-x' })
