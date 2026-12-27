import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import i18n from '../i18n'
import Landing from '../Landing'

afterEach(() => { vi.unstubAllGlobals() })

beforeEach(() => { void i18n.changeLanguage('tr') })

test('tanıtım: başlık, giriş bağlantısı, API çağrısı yok', () => {
  const fetchSpy = vi.spyOn(globalThis, 'fetch')
  render(<Landing />)
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Destek ekibiniz onaylar, OpsAgent hazırlar')
  expect(screen.getAllByRole('link', { name: /Panele gir/ })[0]).toHaveAttribute('href', '/login')
  expect(screen.getByRole('link', { name: /Demoyu dene/ })).toHaveAttribute('href', '/login#demo')
  for (const a of screen.getAllByRole('link', { name: /Kayıt ol|Şirketini kaydet/ })) expect(a).toHaveAttribute('href', '/signup')
  expect(screen.getAllByRole('link', { name: /Kayıt ol|Şirketini kaydet/ })).toHaveLength(2)
  expect(fetchSpy).not.toHaveBeenCalled()
})

test('tanıtım: maskeli örnek ham metne döner, fiş onaylanınca mühür çıkar', async () => {
  const user = userEvent.setup()
  render(<Landing />)
  expect(screen.queryByText(/Selin Aydın/)).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Ham metni göster' }))
  expect(screen.getByText(/Selin Aydın/)).toBeInTheDocument()
  // Hero penceresi de son halinde mühürlü (aria-hidden); fişteki onay bir mühür daha ekler.
  const before = screen.getAllByText('ONAYLANDI').length
  await user.click(screen.getByRole('button', { name: 'Onayla' }))
  expect(screen.getAllByText('ONAYLANDI')).toHaveLength(before + 1)
})

test('tanıtım: widget düğmesi paneli açıp kapatır', async () => {
  const user = userEvent.setup()
  render(<Landing />)
  const toggle = screen.getByRole('button', { name: 'Destek' })
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  await user.click(screen.getByRole('button', { name: 'Kapat' }))
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
})

test('tanıtım: ölçümler önce/sonra Türkçe biçimde, kaputun altı listelenir', () => {
  render(<Landing />)
  expect(screen.getByText('0,70')).toBeInTheDocument()
  expect(screen.getByText('120 ms')).toBeInTheDocument()
  expect(screen.getByText('14 sn')).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Kaputun altı' })).toBeInTheDocument()
})

test('tanıtım: kaputun altı sekmesi katmanın gerçeklerini gösterir', async () => {
  const user = userEvent.setup()
  render(<Landing />)
  expect(screen.queryByText('Redis yok')).not.toBeInTheDocument()
  await user.click(screen.getByRole('tab', { name: /Kuyruk/ }))
  expect(screen.getByRole('tab', { name: /Kuyruk/ })).toHaveAttribute('aria-selected', 'true')
  expect(screen.getByText('Redis yok')).toBeInTheDocument()
})

test('tanıtım: talebin yolunda durak düğmesi sayfayı o katmana kaydırır, ilk katman etkin', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  const scrollTo = vi.fn()
  vi.stubGlobal('scrollTo', scrollTo)
  const user = userEvent.setup()
  render(<Landing />)
  const stop = screen.getByRole('button', { name: /Denetleyen ajan/ })
  await user.click(stop)
  expect(scrollTo).toHaveBeenCalledOnce()
  expect(screen.getByRole('button', { name: /Şirket yalıtımı/ })).toHaveAttribute('aria-current', 'step') // etkin durağı kaydırma belirler
  expect(stop).not.toHaveAttribute('aria-current')
})

test('tanıtım: hareket azaltılmışsa canlı şerit son adımı sabit gösterir', () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true })) // (prefers-reduced-motion: reduce) tutar
  render(<Landing />)
  expect(screen.getByText('Onaylandı: talep müşteri yanıtını bekliyor')).toBeInTheDocument()
  expect(screen.getByText('6/6')).toBeInTheDocument()
})
