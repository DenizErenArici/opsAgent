import { useMutation } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { Tour } from '../components/Tour'
import { useMe } from '../session'
import type { WidgetConfig } from '../types'
import { Button, Card, ConfirmButton, CopyButton, ErrorText, Loader, PageHeader, Switch } from '../ui'
import { useWidget } from './WidgetSettings'

// Kurulum: sadece sahip. Form müşteriye açık: izinli siteler CSP frame-ancestors'a yazılır (sunucu doğrular).
export default function WidgetInstall() {
  const { t } = useTranslation()
  const w = useWidget()
  return (
    <DemoNote kind="mail">
      <PageHeader title={t('widget.installTitle')} meta={t('widget.installHint')} actions={<Tour name="widgetInstall" ready={w.q.isSuccess} />} />
      <Loader q={w.q}>{(cfg) => <Steps cfg={cfg} save={w.save} store={w.store} />}</Loader>
    </DemoNote>
  )
}

function Steps({ cfg, save, store }: { cfg: WidgetConfig } & Pick<ReturnType<typeof useWidget>, 'save' | 'store'>) {
  const { t } = useTranslation()
  const demo = useMe().data?.tenant_kind === 'DEMO'
  const [origin, setOrigin] = useState('')
  const set = (change: Partial<WidgetConfig>, done?: () => void) => save.mutate({ cfg, change }, { onSuccess: done })
  const rotate = useMutation({ mutationFn: () => api.post<WidgetConfig>('/widget/rotate-key', {}), onSuccess: store })
  return (
    <div className="max-w-3xl">
      <Card>
        <ol>
          <Step n={1} tour="settings" title={t('widget.origins')} text={t('widget.originsHint')}>
            {cfg.allowed_origins.length > 0 && (
              <ul className="mb-3 flex flex-wrap gap-2">
                {cfg.allowed_origins.map((o) => (
                  <li key={o} className="inline-flex items-center gap-1 rounded-lg border border-line bg-raised/60 py-1 pr-1 pl-2.5 font-mono text-xs text-ink">
                    {o}
                    <button type="button" aria-label={t('widget.removeOrigin', { origin: o })} disabled={save.isPending} onClick={() => set({ allowed_origins: cfg.allowed_origins.filter((x) => x !== o) })}
                      className="grid size-6 place-items-center rounded-md text-ink-3 hover:bg-raised hover:text-ink"><X className="size-3.5" strokeWidth={1.5} /></button>
                  </li>
                ))}
              </ul>
            )}
            <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); set({ allowed_origins: [...new Set([...cfg.allowed_origins, origin.trim()])] }, () => setOrigin('')) }}>
              <input type="url" required aria-label={t('widget.origins')} placeholder="https://ornek.com" value={origin} onChange={(e) => setOrigin(e.target.value)} className="control min-w-56 flex-1 font-mono text-[13px]" />
              <Button type="submit" disabled={save.isPending}><Plus strokeWidth={1.5} />{t('widget.addOrigin')}</Button>
            </form>
          </Step>
          <Step n={2} tour="snippet" title={t('widget.snippet')} text={t('widget.snippetHint')}>
            <div className="flex flex-wrap items-start gap-2">
              <code className="min-w-0 flex-1 basis-72 rounded-lg border border-line bg-raised px-3 py-2.5 font-mono text-xs leading-5 break-all text-ink select-all">{cfg.snippet}</code>
              <CopyButton value={cfg.snippet} />
            </div>
          </Step>
          <Step n={3} title={t('widget.turnOn')} text={t('widget.turnOnText')}>
            <Switch label={t('widget.enabled')} checked={cfg.enabled} disabled={save.isPending} onChange={(e) => set({ enabled: e.target.checked })} />
          </Step>
        </ol>
        <div className="px-5 pb-5 empty:hidden"><ErrorText error={save.error ?? rotate.error} /></div>
      </Card>
      {demo && (
        <Card className="mt-4" title={t('widget.demoSiteTitle')}>
          <p className="px-5 py-4 text-sm text-ink-2">
            {t('widget.demoSiteText')}{' '}
            <a href={`/demo/site?key=${encodeURIComponent(cfg.public_key)}`} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">{t('widget.demoSite')}</a>
          </p>
        </Card>
      )}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 px-1 text-[13px] text-ink-3">
        {t('widget.rotateHint')}
        <ConfirmButton size="sm" variant="ghost" disabled={rotate.isPending} title={t('widget.rotateTitle')} tone="danger"
          description={t('widget.rotateConfirm')} confirmLabel={t('common.renew')} onConfirm={() => rotate.mutate()}>{t('widget.rotate')}</ConfirmButton>
      </div>
    </div>
  )
}

function Step({ n, title, text, tour, children }: { n: number; title: string; text: string; tour?: string; children: ReactNode }) {
  return (
    <li data-tour={tour} className="flex gap-4 border-b border-line px-5 py-5 last:border-b-0">
      <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft font-mono text-xs text-accent-ink">{n}</span>
      <div className="min-w-0 flex-1">
        <h2 className="text-sm leading-6 font-semibold">{title}</h2>
        <p className="mb-3 text-[13px] leading-5 text-ink-3">{text}</p>
        {children}
      </div>
    </li>
  )
}
