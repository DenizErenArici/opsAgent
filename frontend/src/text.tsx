// Ajan metnini okunur çizer: kalın, madde listesi, PII etiketi rozeti, kaynak rozeti.
// Güvenlik: dangerouslySetInnerHTML yok; her parça React metin düğümü (Jinja'daki |safe yasağının karşılığı).
import type { ReactNode } from 'react'

const MARKER = /<<\s*\/?\s*veri[^>]*>>/gi
const INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\[Kaynak:\s*[^\]]+\]|\[[A-ZÇĞİÖŞÜ]+_\d+\])/g

export function stripMarkers(text: string): string {
  return text.replace(MARKER, '').replace(/^\s*\n|\n\s*$/g, '').trim()
}

function inline(line: string): ReactNode[] {
  return line.split(INLINE).filter(Boolean).map((part, i) => {
    if (part.startsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>
    if (/^`[^`]+`$/.test(part)) return <code key={i} className="font-mono text-[13px]">{part.slice(1, -1)}</code>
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

/** Teknik araç adını okunur yapar: get_payments / getPayments → "Get payments". */
export function humanize(name: string): string {
  const words = name.replace(/([a-z])([A-Z])/g, '$1 $2').split(/[_\-\s]+/).filter(Boolean).join(' ').toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** Araç açıklamasının ilk cümlesi/başlığı: ilk ':' / '. ' / satır sonuna kadar, en çok 60 karakter.
 * Parantez içi atılır: "(ör. DKN-42-01)" içindeki nokta cümle sonu sanılmasın. */
export function shortDesc(desc: string, max = 60): string {
  const head = desc.replace(/\s*\([^)]*\)/g, '').split(/:|\.\s|\n/)[0].trim().replace(/\.$/, '')
  return head.length <= max ? head : `${head.slice(0, head.lastIndexOf(' ', max - 1) > 0 ? head.lastIndexOf(' ', max - 1) : max - 1)}…`
}
