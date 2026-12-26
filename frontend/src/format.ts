// Süre, token ve maliyet biçimleri (İzler ve eval sayfaları aynı biçimi kullanır).
export const seconds = (ms: number | null | undefined) => (ms == null ? '—' : `${(ms / 1000).toFixed(1).replace('.', ',')} sn`)
export const tokens = (i: number | null | undefined, o: number | null | undefined) =>
  i == null ? '—' : `${i.toLocaleString('tr-TR')} / ${(o ?? 0).toLocaleString('tr-TR')}`
export const usd = (v: string | number | null | undefined) => (v == null || Number(v) === 0 ? '—' : `$${Number(v).toFixed(4)}`)
