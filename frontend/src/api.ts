// API istemcisi: aynı köken, oturum çerezi. Yazma isteklerine X-CSRF-Token (değer /api/v1/me'den;
// backend: app/core/auth.py::bind_principal). 401 = oturum yok/bitti → sunucunun giriş sayfası.
import i18n from 'i18next'

export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

let csrf: string | null = null
export function setCsrf(token: string | null) {
  csrf = token
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  const form = body instanceof FormData  // dosya yükleme: tarayıcı multipart sınırını kendisi yazar
  if (body !== undefined && !form) headers.set('Content-Type', 'application/json')
  if (method !== 'GET' && csrf) headers.set('X-CSRF-Token', csrf)
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : form ? body : JSON.stringify(body),
  })
  const json = await res.json().catch(() => null)
  // Çıkarıldığı şirketin oturumu: başka şirketi varsa onu seçer, yeniden giriş yapmaz.
  if (res.status === 401) window.location.assign(json?.error?.code === 'TENANT_REQUIRED' ? '/select-tenant' : '/login')
  if (res.status === 413 && !json) throw new ApiError(413, i18n.t('common.tooLarge'))  // sunucu gövdeyi okumadan düz metin döner
  if (!res.ok || !json?.success) {
    throw new ApiError(res.status, json?.error?.message ?? json?.detail?.[0]?.msg ?? `HTTP ${res.status}`, json?.error?.code)
  }
  return json.data as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body: unknown) => request<T>('POST', path, body),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, form),
}
