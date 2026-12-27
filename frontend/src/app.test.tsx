import { screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import App from './App'
import { me, mockApi, renderAt } from './test/render'

afterEach(() => { vi.restoreAllMocks() })

// Giden kutusunda davet bağlantıları ve kodlar var: sadece demo şirketinin sahibi görür.
it.each([['DEMO', 'OWNER', true], ['SEED', 'OWNER', false], ['DEMO', 'VIEWER', false]] as const)(
  'menüde Giden kutusu: %s %s → %s', async (kind, role, shown) => {
    mockApi({ '/me': { ...me(role), tenant_kind: kind }, '/outbox': [] })
    renderAt('/plans-yok', '/*', <App />)
    expect(await screen.findByText('Defterix')).toBeInTheDocument()  // /me yüklendi
    expect(screen.queryByRole('link', { name: 'Giden kutusu' }) !== null).toBe(shown)
  })
