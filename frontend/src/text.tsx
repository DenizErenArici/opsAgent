// Ajan metnini okunur çizer: kalın, madde listesi, PII etiketi rozeti, kaynak rozeti.
// Güvenlik: dangerouslySetInnerHTML yok; her parça React metin düğümü (Jinja'daki |safe yasağının karşılığı).
import type { ReactNode } from 'react'

const MARKER = /<<\s*\/?\s*veri[^>]*>>/gi
const INLINE = /(\*\*[^*]+\*\*|\[Kaynak:\s*[^\]]+\]|\[[A-ZÇĞİÖŞÜ]+_\d+\])/g

export function stripMarkers(text: string): string {
  return text.replace(MARKER, '').replace(/^\s*\n|\n\s*$/g, '').trim()
}

function inline(line: string): ReactNode[] {
  return line.split(INLINE).filter(Boolean).map((part, i) => {
    if (part.startsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>
    if (/^\[Kaynak:/i.test(part)) return <span key={i} className="source">{part.slice(8, -1).trim()}</span>
    if (/^\[[A-ZÇĞİÖŞÜ]+_\d+\]$/.test(part)) return <span key={i} className="pii" title="maskelenmiş kişisel veri">{part.slice(1, -1)}</span>
    return part
  })
}

export function RichText({ text }: { text: string | null | undefined }) {
  const blocks: ReactNode[] = []
  let items: ReactNode[] = []
  const flush = () => {
    if (items.length) blocks.push(<ul key={`ul${blocks.length}`}>{items}</ul>)
    items = []
  }
  stripMarkers(text ?? '').split('\n').forEach((raw, i) => {
    const line = raw.trim()
    const bullet = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/)
    if (bullet) return void items.push(<li key={i}>{inline(bullet[1])}</li>)
    flush()
    if (line) blocks.push(<p key={i}>{inline(line)}</p>)
  })
  flush()
  return <div className="rich">{blocks}</div>
}
