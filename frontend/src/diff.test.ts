import { describe, expect, it } from 'vitest'
import { wordDiff } from './diff'

describe('wordDiff', () => {
  it('aynı metinde tek parça "same" döner', () => {
    expect(wordDiff('a b', 'a b')).toEqual([{ op: 'same', text: 'a b' }])
  })

  it('eklenen ve silinen kelimeleri ayırır, boşlukları korur', () => {
    expect(wordDiff('fatura iptal edilemez', 'fatura 7 gün içinde iptal edilebilir')).toEqual([
      { op: 'same', text: 'fatura ' },
      { op: 'add', text: '7 gün içinde ' },
      { op: 'same', text: 'iptal ' },
      { op: 'del', text: 'edilemez' },
      { op: 'add', text: 'edilebilir' },
    ])
  })

  it('birleştirilen parçalar yeni metni geri verir', () => {
    const a = 'Merhaba,\n\nkayıt eklenmeli.', b = 'Merhaba Mehmet Bey,\n\nSPF kaydı eklenmeli.\nİyi çalışmalar'
    const parts = wordDiff(a, b)
    expect(parts.filter((p) => p.op !== 'del').map((p) => p.text).join('')).toBe(b)
    expect(parts.filter((p) => p.op !== 'add').map((p) => p.text).join('')).toBe(a)
  })
})
