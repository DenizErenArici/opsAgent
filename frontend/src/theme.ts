// Tema: 'theme' kaydı light | dark | system (yoksa system). İlk boyamadan önce aynı işi public/theme.js
// yapar (yanıp sönme olmasın); bu modül menüden değiştirmek için.
export type Theme = 'light' | 'dark' | 'system'
export const THEMES: Theme[] = ['system', 'light', 'dark']

export function getTheme(): Theme {
  const t = localStorage.getItem('theme')
  return t === 'light' || t === 'dark' ? t : 'system'
}

export function setTheme(t: Theme) {
  localStorage.setItem('theme', t)
  const dark = t === 'dark' || (t === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}
