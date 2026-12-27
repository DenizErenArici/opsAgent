import { Info } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { useMe } from '../session'

type Kind = 'mail' | 'webhook' | 'egress'

// Demo şirketinde dışarıya istek/e-posta atan sayfalar açık; üstte nereye gittiğini söyleyen not.
// Sunucu kuralı: e-posta ve webhook Giden kutusuna (outbox), MCP/tarayıcı izin listesine (demo.check_egress).
export function DemoNote({ kind, children }: { kind: Kind; children: ReactNode }) {
  const { t } = useTranslation()
  const me = useMe().data
  return (
    <>
      {me?.tenant_kind === 'DEMO' && (
        <p className="no-print mb-4 flex items-start gap-2 rounded-lg border border-line bg-raised px-4 py-3 text-[13px] text-ink-2">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-ink-3" strokeWidth={1.5} />
          <span>
            {kind === 'egress' ? t('demo.egressNote', { urls: me.demo_urls.join(', ') }) : t(`demo.${kind}Note`)}
            {kind !== 'egress' && <> <Link to="/outbox" className="text-accent-ink hover:underline">{t('nav.outbox')}</Link></>}
          </span>
        </p>
      )}
      {children}
    </>
  )
}
