import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { useMe } from '../session'
import type { WidgetConfig } from '../types'
import { Button, Card, ConfirmButton, ErrorText, Field, Loader, PageHeader } from '../ui'

// Sadece sahip. Form müşteriye açık: izinli siteler CSP frame-ancestors'a yazılır (sunucu doğrular).
export default function WidgetSettings() {
  return <DemoNote kind="mail"><WidgetSettingsPage /></DemoNote>
}

function WidgetSettingsPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['widget'], queryFn: () => api.get<WidgetConfig>('/widget') })
  return (
    <>
      <PageHeader title={t('widget.title')} meta={t('widget.hint')} />
      <Loader q={q}>{(cfg) => <WidgetForm cfg={cfg} onSaved={(c) => qc.setQueryData(['widget'], c)} />}</Loader>
    </>
  )
}

function WidgetForm({ cfg, onSaved }: { cfg: WidgetConfig; onSaved: (c: WidgetConfig) => void }) {
  const { t } = useTranslation()
  const me = useMe()
  const [enabled, setEnabled] = useState(cfg.enabled)
  const [origins, setOrigins] = useState(cfg.allowed_origins.join('\n'))
  const [placement, setPlacement] = useState(cfg.placement)
  const [color, setColor] = useState(cfg.color)
  const [language, setLanguage] = useState(cfg.language)
  const [copied, setCopied] = useState(false)
  useEffect(() => { if (!copied) return; const id = setTimeout(() => setCopied(false), 2000); return () => clearTimeout(id) }, [copied])

  const save = useMutation({
    mutationFn: () => api.put<WidgetConfig>('/widget', {
      enabled, placement, color, language,
      allowed_origins: origins.split('\n').map((o) => o.trim()).filter(Boolean),
    }),
    onSuccess: onSaved,
  })
  const rotate = useMutation({ mutationFn: () => api.post<WidgetConfig>('/widget/rotate-key', {}), onSuccess: onSaved })
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate() }

  return (
    <div className="grid gap-6">
      <Card title={t('widget.settings')}>
        <form onSubmit={submit} className="flex flex-col gap-4 p-5">
          <label className="inline-flex items-center gap-2 text-[13px] text-ink">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />{t('widget.enabled')}
          </label>
          <Field label={t('widget.origins')} hint={t('widget.originsHint')}>
            <textarea rows={3} aria-label={t('widget.origins')} value={origins} onChange={(e) => setOrigins(e.target.value)} placeholder="https://ornek.com"
              className="control font-mono text-[13px]" />
          </Field>
          <div className="flex flex-wrap gap-4">
            <Field label={t('widget.placement')}>
              <select value={placement} onChange={(e) => setPlacement(e.target.value as WidgetConfig['placement'])} className="control">
                <option value="launcher">{t('widget.launcher')}</option>
                <option value="inline">{t('widget.inline')}</option>
              </select>
            </Field>
            <Field label={t('widget.color')}>
              <input type="color" value={color} onChange={(e) => setColor(e.target.value)} className="control h-9 w-16 p-1" />
            </Field>
            <Field label={t('widget.language')}>
              <select value={language} onChange={(e) => setLanguage(e.target.value as WidgetConfig['language'])} className="control">
                <option value="tr">Türkçe</option>
                <option value="en">English</option>
              </select>
            </Field>
          </div>
          <div><Button type="submit" variant="primary" disabled={save.isPending}>{t('widget.save')}</Button></div>
          <ErrorText error={save.error} />
        </form>
      </Card>

      {me.data?.tenant_kind === 'DEMO' && (
        <Card title={t('widget.demoSiteTitle')}>
          <p className="px-5 py-4 text-sm text-ink-2">
            {t('widget.demoSiteText')}{' '}
            <a href={`/demo/site?key=${encodeURIComponent(cfg.public_key)}`} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">{t('widget.demoSite')}</a>
          </p>
        </Card>
      )}

      <Card title={t('widget.snippet')} actions={
        <div className="flex gap-1">
          <Button size="sm" variant="ghost" onClick={() => { void navigator.clipboard?.writeText(cfg.snippet); setCopied(true) }}>
            {t(copied ? 'widget.copied' : 'widget.copy')}
          </Button>
          <ConfirmButton size="sm" variant="ghost" disabled={rotate.isPending} title={t('widget.rotateTitle')}
            description={t('widget.rotateConfirm')} confirmLabel={t('common.renew')} onConfirm={() => rotate.mutate()}>{t('widget.rotate')}</ConfirmButton>
        </div>}>
        <div className="p-5">
          <textarea readOnly rows={3} value={cfg.snippet} aria-label={t('widget.snippet')}
            className="control w-full font-mono text-xs" onFocus={(e) => e.currentTarget.select()} />
          <p className="mt-2 text-xs text-ink-3">{t('widget.snippetHint')}</p>
          <ErrorText error={rotate.error} />
        </div>
      </Card>

      {cfg.enabled && (
        <Card title={t('widget.preview')}>
          <iframe title={t('widget.preview')} src={`/w/${cfg.public_key}`} className="block h-[560px] w-full max-w-[420px] border-0" />
        </Card>
      )}
    </div>
  )
}
