import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { RichText, stripMarkers } from './text'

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
