// Taslak sürümleri arasında kelime farkı (en uzun ortak alt dizi). Kelime, arkasındaki boşlukla birlikte
// bir parçadır; böylece parçalar birleşince metin aynen geri gelir.
// shortcut: O(n·m) bellek; taslak üst sınırı 4.000 karakter (~700 kelime) için yeterli, daha uzun metinde Myers'a geç.
export type Part = { op: 'same' | 'add' | 'del'; text: string }

const words = (s: string) => s.match(/\S+\s*|\s+/g) ?? []

export function wordDiff(before: string, after: string): Part[] {
  const a = words(before), b = words(after)
  const n = a.length, m = b.length
  const lcs = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1))
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1])
  const out: Part[] = []
  const push = (op: Part['op'], text: string) => {
    const last = out[out.length - 1]
    if (last?.op === op) last.text += text
    else out.push({ op, text })
  }
  let i = 0, j = 0
  while (i < n && j < m) {
    if (a[i] === b[j]) { push('same', a[i]); i++; j++ }
    else if (lcs[i + 1][j] >= lcs[i][j + 1]) push('del', a[i++])
    else push('add', b[j++])
  }
  while (i < n) push('del', a[i++])
  while (j < m) push('add', b[j++])
  return out
}
