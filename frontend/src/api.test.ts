import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setCsrf } from './api'
import i18n from './i18n'

function reply(status: number, body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
}

afterEach(() => vi.restoreAllMocks())

describe('api', () => {
  it('GET veriyi döndürür ve CSRF başlığı eklemez', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(() => reply(200, { success: true, data: [1] }))
    expect(await api.get('/tickets')).toEqual([1])
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/tickets')
    expect(new Headers(init?.headers).has('X-CSRF-Token')).toBe(false)
  })

  it('yazma isteğine oturumun CSRF değerini ekler', async () => {
    setCsrf('tok123')
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(() => reply(200, { success: true, data: {} }))
    await api.post('/agent/runs', { question: 'x' })
    const init = fetchMock.mock.calls[0][1]
    expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('tok123')
    expect(init?.credentials).toBe('same-origin')
  })

  it('hata cevabındaki mesajı ApiError olarak fırlatır', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      reply(409, { success: false, error: { code: 'INVALID_TRANSITION', message: 'Taslak değişti' } }))
    await expect(api.post('/x', {})).rejects.toEqual(new ApiError(409, 'Taslak değişti', 'INVALID_TRANSITION'))
  })

  it('401 gelince giriş sayfasına yönlendirir', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      reply(401, { success: false, error: { code: 'AUTH_REQUIRED', message: 'Oturum yok' } }))
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    await expect(api.get('/me')).rejects.toBeInstanceOf(ApiError)
    expect(assign).toHaveBeenCalledWith('/login')
    vi.unstubAllGlobals()
  })

  it('oturum var ama şirket yoksa şirket seçimine yönlendirir', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      reply(401, { success: false, error: { code: 'TENANT_REQUIRED', message: 'Şirket seçin' } }))
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    await expect(api.get('/me')).rejects.toBeInstanceOf(ApiError)
    expect(assign).toHaveBeenCalledWith('/select-tenant')
    vi.unstubAllGlobals()
  })

  it('sunucunun düz metin 413 cevabını okunur mesaja çevirir', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(new Response('Content Too Large', { status: 413 })))
    await expect(api.post('/x', {})).rejects.toMatchObject({ status: 413, message: i18n.t('common.tooLarge') })
  })
})
