import { afterEach, expect, test, vi } from 'vitest'
import { getTheme, setTheme } from './theme'

const media = (dark: boolean) => vi.stubGlobal('matchMedia', () => ({ matches: dark }))

afterEach(() => { localStorage.clear(); vi.unstubAllGlobals() })

test('seçilen tema html etiketine ve kalıcı depoya yazılır', () => {
  media(false)
  setTheme('dark')
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(getTheme()).toBe('dark')
})

test('sistem teması işletim sisteminin tercihine bakar', () => {
  media(true)
  setTheme('system')
  expect(document.documentElement.dataset.theme).toBe('dark')
  media(false)
  setTheme('system')
  expect(document.documentElement.dataset.theme).toBe('light')
})

test('bozuk ya da boş kayıt sistem sayılır', () => {
  localStorage.setItem('theme', 'mor')
  expect(getTheme()).toBe('system')
})
