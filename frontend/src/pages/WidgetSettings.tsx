import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { Tour } from '../components/Tour'
import type { WidgetConfig } from '../types'
import { Button, Card, Empty, ErrorText, Loader, NextStep, PageHeader, Segmented, cn } from '../ui'

/** İki sayfa aynı ayarı değiştirir: her biri kendi alanlarını, kalanını kayıttaki haliyle gönderir. */
export function useWidget() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['widget'], queryFn: () => api.get<WidgetConfig>('/widget') })
  const store = (c: WidgetConfig) => qc.setQueryData(['widget'], c)
  const save = useMutation({
    mutationFn: ({ cfg, change }: { cfg: WidgetConfig; change: Partial<WidgetConfig> }) => {
      const { enabled, allowed_origins, placement, color, language } = { ...cfg, ...change }
      return api.put<WidgetConfig>('/widget', { enabled, allowed_origins, placement, color, language })
    },
    onSuccess: store,
  })
  return { q, save, store }
}

// Görünüm: sadece sahip. Kaydetmeden çizim değişir; kaydedince gerçek form yenilenir.
export default function WidgetSettings() {
  const { t } = useTranslation()
  const w = useWidget()
  return (
    <DemoNote kind="mail">
      <PageHeader title={t('widget.title')} meta={t('widget.hint')} actions={<Tour name="widget" ready={w.q.isSuccess} />} />
      <Loader q={w.q}>{(cfg) => <Look cfg={cfg} save={w.save} />}</Loader>
    </DemoNote>
  )
}

const PALETTE = ['#2f4fb0', '#2f5d50', '#171717', '#b45309', '#9f1239']

function Look({ cfg, save }: { cfg: WidgetConfig; save: ReturnType<typeof useWidget>['save'] }) {
  const { t } = useTranslation()
  const [placement, setPlacement] = useState(cfg.placement)
  const [color, setColor] = useState(cfg.color)
  const [language, setLanguage] = useState(cfg.language)
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <div className="flex flex-col gap-4">
        <Card tour="settings">
          <form className="flex flex-col gap-6 p-5" onSubmit={(e) => { e.preventDefault(); save.mutate({ cfg, change: { placement, color, language } }) }}>
            <fieldset>
              <legend className="mb-2 text-[13px] font-medium text-ink">{t('widget.placement')}</legend>
              <div className="grid grid-cols-2 gap-3">
                {(['launcher', 'inline'] as const).map((p) => (
                  <label key={p} className={cn('flex cursor-pointer flex-col gap-3 rounded-xl border p-3 text-[13px] has-focus-visible:outline-2 has-focus-visible:outline-accent', placement === p ? 'border-accent bg-accent-soft' : 'border-line-strong hover:bg-raised/60')}>
                    <Sketch inline={p === 'inline'} />
                    <span className="inline-flex items-center gap-2 text-ink"><input type="radio" name="placement" checked={placement === p} onChange={() => setPlacement(p)} />{t(`widget.${p}`)}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div>
              <p className="mb-2 text-[13px] font-medium text-ink">{t('widget.color')}</p>
              <div className="flex flex-wrap items-center gap-2">
                {PALETTE.map((c) => (
                  <button key={c} type="button" aria-label={c} aria-pressed={color === c} onClick={() => setColor(c)}
                    className={cn('grid size-8 place-items-center rounded-lg border', color === c ? 'border-accent ring-2 ring-accent-soft' : 'border-line')}>
                    <svg aria-hidden viewBox="0 0 20 20" className="size-5"><rect width="20" height="20" rx="5" fill={c} /></svg>
                  </button>
                ))}
                <input type="color" aria-label={t('widget.customColor')} value={color} onChange={(e) => setColor(e.target.value)} className="control h-8 w-14 p-1" />
                <span className="font-mono text-xs text-ink-3">{color}</span>
              </div>
            </div>
            <div>
              <p className="mb-2 text-[13px] font-medium text-ink">{t('widget.language')}</p>
              <Segmented label={t('widget.language')} value={language} onChange={setLanguage} options={[{ value: 'tr', label: 'Türkçe' }, { value: 'en', label: 'English' }]} />
            </div>
            <div><Button type="submit" variant="primary" disabled={save.isPending}>{t('widget.save')}</Button></div>
            <ErrorText error={save.error} />
          </form>
        </Card>
        {save.isSuccess && <NextStep to="/settings/widget/install" label={t('nav.widgetInstall')}>{t('widget.savedNext')}</NextStep>}
      </div>
      <Card title={t('widget.preview')} className="overflow-hidden">
        {cfg.enabled ? (
          <Browser placement={placement} color={color}>
            {/* Kayıtlı ayarla gerçek form; renk/dil kaydedilince çerçeve yeniden yüklenir. */}
            <iframe key={`${cfg.color}${cfg.language}`} title={t('widget.preview')} src={`/w/${cfg.public_key}`} className="block h-[520px] w-full border-0 bg-white" />
          </Browser>
        ) : (
          <Empty title={t('widget.off')} action={<Link to="/settings/widget/install" className="text-sm font-medium text-accent-ink hover:underline">{t('widget.goInstall')}</Link>}>{t('widget.offText')}</Empty>
        )}
      </Card>
    </div>
  )
}

/** Yerleşim seçeneğinin küçük resmi. */
function Sketch({ inline }: { inline: boolean }) {
  return (
    <svg aria-hidden viewBox="0 0 120 72" className="w-full rounded-lg border border-line bg-card">
      <rect x="10" y="12" width="52" height="5" rx="2.5" className="fill-line-strong" />
      <rect x="10" y="23" width="84" height="4" rx="2" className="fill-line" />
      {inline ? <rect x="10" y="34" width="100" height="30" rx="4" className="fill-accent/25 stroke-accent" />
        : <><rect x="10" y="32" width="70" height="4" rx="2" className="fill-line" /><circle cx="106" cy="58" r="7" className="fill-accent" /></>}
    </svg>
  )
}

/** Formun müşterinin sitesindeki yeri: köşe düğmesinde panel sağ altta açılmış, sayfa içinde metnin altında. */
function Browser({ placement, color, children }: { placement: WidgetConfig['placement']; color: string; children: ReactNode }) {
  const launcher = placement === 'launcher'
  return (
    <div className="bg-raised p-4">
      <div className="overflow-hidden rounded-lg border border-line-strong bg-card">
        <div aria-hidden className="flex h-8 items-center gap-1.5 border-b border-line px-3">{[0, 1, 2].map((i) => <span key={i} className="size-2 rounded-full bg-line-strong" />)}</div>
        <div className="flex flex-col gap-4 p-4">
          <div aria-hidden className="flex flex-col gap-2"><span className="h-3 w-2/5 rounded bg-line-strong" /><span className="h-2 w-4/5 rounded bg-line" /><span className="h-2 w-3/5 rounded bg-line" /></div>
          <div className={cn('overflow-hidden rounded-xl border border-line', launcher && 'ml-auto w-full max-w-[380px] shadow-[0_12px_32px_rgba(0,0,0,0.14)]')}>{children}</div>
          {launcher && <svg aria-hidden viewBox="0 0 48 48" className="ml-auto size-12"><circle cx="24" cy="24" r="24" fill={color} /><path d="M16 18h16v11H23l-4 4v-4h-3z" fill="none" stroke="#fff" strokeWidth="2" strokeLinejoin="round" /></svg>}
        </div>
      </div>
    </div>
  )
}
