import { act, fireEvent, render, renderHook, screen } from '@testing-library/react'
import { Line, LineChart, Tooltip, XAxis } from 'recharts'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ChartLegend, useReducedMotion, useSeriesFocus } from './charts'

afterEach(() => vi.unstubAllGlobals())

describe('ortak grafik katmanı', () => {
  it('odaktaki seri tam, diğerleri 0.2; son görünen seri gizlenmez', () => {
    const { result } = renderHook(() => useSeriesFocus(['a', 'b']))
    act(() => result.current.setActive('a'))
    expect(result.current.opacity('a')).toBe(1)
    expect(result.current.opacity('b')).toBe(0.2)
    act(() => result.current.setActive(null))
    expect(result.current.opacity('b')).toBe(1)
    act(() => result.current.toggle('a'))
    act(() => result.current.toggle('b'))
    expect([...result.current.hidden]).toEqual(['a'])
  })

  it('azaltılmış hareket: matchMedia yoksa false, reduce ise true', () => {
    vi.stubGlobal('matchMedia', undefined)
    expect(renderHook(() => useReducedMotion()).result.current).toBe(false)
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), addEventListener() {}, removeEventListener() {} }))
    expect(renderHook(() => useReducedMotion()).result.current).toBe(true)
  })

  it('lejant: üstüne gelince diğer madde soluk, tıklayınca gizli', () => {
    function Harness() {
      const focus = useSeriesFocus(['a', 'b'])
      return <ChartLegend focus={focus} items={[{ key: 'a', label: 'Alfa', swatch: 'fill-s1' }, { key: 'b', label: 'Beta', swatch: 'fill-s2' }]} />
    }
    render(<Harness />)
    const a = screen.getByRole('button', { name: 'Alfa' }), b = screen.getByRole('button', { name: 'Beta' })
    fireEvent.mouseEnter(a)
    expect(b).toHaveClass('opacity-40')
    expect(a).not.toHaveClass('opacity-40')
    fireEvent.mouseLeave(a)
    fireEvent.click(a)
    expect(a).toHaveAttribute('aria-pressed', 'false')
    expect(b).toHaveAttribute('aria-pressed', 'true')
  })

  it('keşif: Recharts jsdom\'da sabit boyutla çizer, odak + ok tuşu ipucunu değiştirir', async () => {
    const data = [{ d: 'x', v: 1 }, { d: 'y', v: 2 }, { d: 'z', v: 3 }]
    const { container } = render(
      <LineChart width={640} height={200} data={data} accessibilityLayer>
        <XAxis dataKey="d" />
        <Line dataKey="v" isAnimationActive={false} />
        <Tooltip isAnimationActive={false} content={({ active, label }) => (active ? <p data-tip>{String(label)}</p> : null)} />
      </LineChart>,
    )
    expect(container.querySelectorAll('.recharts-line')).toHaveLength(1)
    const surface = container.querySelector('.recharts-wrapper svg, .recharts-surface')!
    const target = container.querySelector('[tabindex="0"]') ?? surface
    act(() => { (target as HTMLElement).focus() })  // odak ilk noktayı açar
    expect(await screen.findByText('x', { selector: '[data-tip]' })).toBeInTheDocument()
    fireEvent.keyDown(target, { key: 'ArrowRight' })
    expect(await screen.findByText('y', { selector: '[data-tip]' })).toBeInTheDocument()
  })
})
