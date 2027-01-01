import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { RichText, humanize, shortDesc, stripMarkers } from './text'

describe('stripMarkers', () => {
  it('güvenilmeyen veri işaretlerini siler, içeriği bırakır', () => {
    expect(stripMarkers('<<veri:talep:ab12>>\nMerhaba\n<</veri:ab12>>')).toBe('Merhaba')
  })
})

describe('RichText', () => {
  it('kalın, liste, PII etiketi ve kaynağı HTML enjekte etmeden çizer', () => {
    const { container } = render(
      <RichText text={'**Pro** planı:\n- 449 TL [Kaynak: Planlar §1]\n- tel [TEL_1]\n<img src=x onerror=alert(1)>'} />)
    expect(screen.getByText('Pro').tagName).toBe('STRONG')
    expect(container.querySelectorAll('li')).toHaveLength(2)
    expect(screen.getByText('TEL_1')).toHaveClass('pii')
    expect(screen.getByText('Planlar §1')).toHaveClass('source')
    expect(container.querySelector('img')).toBeNull() // ham HTML metin olarak kalır
    expect(container.textContent).toContain('<img src=x onerror=alert(1)>')
  })
})

describe('araç adları', () => {
  it('teknik adı okunur yapar', () => {
    expect(humanize('get_payments')).toBe('Get payments')
    expect(humanize('readWikiStructure')).toBe('Read wiki structure')
  })
  it('açıklamanın başını alır, uzunsa kelime sınırında keser', () => {
    expect(shortDesc('Müşterinin son ödemeleri (en yeni önce): tarih, tutar.')).toBe('Müşterinin son ödemeleri')
    expect(shortDesc('Bir ödemeyi dekont numarasıyla (ör. DKN-42-01) tam tutarıyla iade eder.')).toBe('Bir ödemeyi dekont numarasıyla tam tutarıyla iade eder')
    expect(shortDesc('Get the structure. Then more')).toBe('Get the structure')
    const long = shortDesc('Bir iki üç dört beş altı yedi sekiz dokuz on on bir on iki on üç on dört')
    expect(long.endsWith('…') && long.length <= 61 && !long.includes('  ')).toBe(true)
  })
})
