// Tanıtım sayfası (/, herkese açık). API çağırmaz; görseller ürünün kendisi, kodla çizilir (uydurma resim yok).
// Hep koyu (landing.html data-theme="dark"). Sayılar docs/interview/DECISIONS.md'deki ölçümlerden (#44, #48, #50).
// Hareket: açılışta hero-in, kaydırınca .reveal (useReveal), hero penceresi CSS zaman çizelgesi, yapışkan bölümler useScrollProgress.
import { ArrowRight, Code, Languages } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Hero } from './landing/Hero'
import { LogoMark } from './Logo'
import { DEMO, LOGIN, REPO, SIGNUP } from './landing/links'
import { Pipeline } from './landing/Pipeline'
import { Numbers, Stack } from './landing/Measured'
import { Trust, Webhooks, WidgetDemo } from './landing/Sections'
import { useReveal } from './landing/useReveal'

export default function Landing() {
  const { t, i18n } = useTranslation()
  useReveal()
  const switchLang = () => {
    const next = i18n.language === 'tr' ? 'en' : 'tr'
    localStorage.setItem('lang', next)
    void i18n.changeLanguage(next)
  }
  return (
    <div className="min-h-dvh bg-page">
      <header className="sticky top-0 z-20 border-b border-line bg-page/85 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-[1200px] items-center gap-8 px-6">
          <a href="/" className="flex items-center gap-2 text-[15px] font-semibold"><LogoMark className="size-5 text-accent-ink" />OpsAgent</a>
          <nav aria-label={t('landing.nav')} className="hidden gap-6 text-[13px] text-ink-2 md:flex">
            <a href="#how" className="hover:text-ink">{t('landing.navHow')}</a>
            <a href="#widget" className="hover:text-ink">{t('landing.navWidget')}</a>
            <a href="#trust" className="hover:text-ink">{t('landing.navTrust')}</a>
            <a href="#numbers" className="hover:text-ink">{t('landing.navNumbers')}</a>
          </nav>
          <span className="flex-1" />
          <button type="button" onClick={switchLang} className="inline-flex items-center gap-1.5 text-[13px] text-ink-3 hover:text-ink">
            <Languages className="size-4" strokeWidth={1.5} />{t('nav.language')}
          </button>
          <a href={LOGIN} className="inline-flex h-8 items-center rounded-lg border border-line-strong px-3 text-[13px] text-ink transition-colors duration-150 hover:bg-raised">
            {t('landing.login')}
          </a>
          <a href={SIGNUP} className="inline-flex h-8 items-center rounded-lg bg-ink px-3 text-[13px] font-medium text-page transition-colors duration-150 hover:bg-ink/85">
            {t('landing.signup')}
          </a>
        </div>
      </header>

      <main>
        <Hero />
        <Pipeline />
        {/* İki yapışkan sahne (Pipeline, Trust) arka arkaya gelmez: arada sıradan bir bölüm. */}
        <WidgetDemo />
        <Trust />
        <Webhooks />
        <Numbers />
        <Stack />
        <section className="px-6 pt-8 pb-24">
          <div className="reveal mx-auto flex max-w-[1200px] flex-col items-start justify-between gap-6 rounded-2xl border border-line-strong bg-card px-8 py-10 md:flex-row md:items-center">
            <div>
              <h2 className="text-2xl leading-8">{t('landing.ctaTitle')}</h2>
              <p className="mt-2 text-sm text-ink-2">{t('landing.ctaText')}</p>
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              <a href={DEMO} className="inline-flex h-11 items-center gap-2 rounded-lg bg-ink px-5 text-sm font-medium text-page transition-colors duration-150 hover:bg-ink/85">
                {t('landing.demo')}<ArrowRight className="size-4" strokeWidth={1.5} />
              </a>
              <a href={SIGNUP} className="inline-flex h-11 items-center rounded-lg border border-line-strong px-5 text-sm text-ink transition-colors duration-150 hover:bg-raised">
                {t('landing.signupCta')}
              </a>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-6 py-8 text-[13px] text-ink-3">
          <span className="flex items-center gap-2"><LogoMark className="size-4" />OpsAgent · {t('landing.footer')}</span>
          <a href={REPO} className="inline-flex items-center gap-1.5 hover:text-ink" rel="noopener noreferrer">
            <Code className="size-4" strokeWidth={1.5} />{t('landing.source')}
          </a>
        </div>
      </footer>
    </div>
  )
}
