import { Menu } from '@base-ui/react/menu'
import { Activity, BookOpen, Bot, Gauge, LayoutDashboard, ChevronsUpDown, FileSpreadsheet, Inbox, Languages, LogOut, PanelsTopLeft, ScrollText, SunMoon, Tags, Webhook, MessageSquare, Globe, MailOpen, Plug, Users } from 'lucide-react'
import { Suspense, lazy, useRef, useState, type ComponentType, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, Navigate, Route, Routes } from 'react-router'
import { can, useMe } from './session'
import { THEMES, getTheme, setTheme } from './theme'
import { cn } from './ui'
import Agent from './pages/Agent'
import ArticleEdit from './pages/ArticleEdit'
import Articles from './pages/Articles'
import Audit from './pages/Audit'
import DataIO from './pages/DataIO'
import WidgetSettings from './pages/WidgetSettings'
import CrawlSettings from './pages/CrawlSettings'
import Overview from './pages/Overview'
import Plans from './pages/Plans'
import Outbox from './pages/Outbox'
import Traces from './pages/Traces'
import EvalCompare from './pages/EvalCompare'
import EvalTrace from './pages/EvalTrace'
import RunCompare from './pages/RunCompare'
import RunDetail from './pages/RunDetail'
import TicketDetail from './pages/TicketDetail'
import Tickets from './pages/Tickets'
import Webhooks from './pages/Webhooks'
import McpSettings from './pages/McpSettings'
import TeamSettings from './pages/TeamSettings'
import { LogoMark } from './Logo'

// Grafik kütüphanesi (Recharts, ~127 KB gz) sadece Kalite sayfasında: o sayfa açılınca iner.
const Quality = lazy(() => import('./pages/Quality'))

function Item({ to, icon: Icon, label }: { to: string; icon: ComponentType<{ className?: string; strokeWidth?: number }>; label: string }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) => cn(
        'flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors duration-150',
        isActive ? 'bg-card font-medium text-ink shadow-[0_1px_2px_rgba(0,0,0,0.06)] ring-1 ring-line' : 'text-ink-2 hover:bg-ink/[0.04] hover:text-ink',
      )}
    >
      <Icon className="size-4 shrink-0 text-ink-3" strokeWidth={1.5} />
      <span className="truncate">{label}</span>
    </NavLink>
  )
}

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="mt-6 first:mt-0">
      <p className="mb-2 px-2.5 text-xs text-ink-3">{label}</p>
      <div className="flex flex-col gap-0.5">{children}</div>
    </div>
  )
}

const menuItem = 'flex h-8 cursor-default items-center gap-2.5 rounded-md px-2.5 text-sm text-ink-2 outline-none select-none data-highlighted:bg-raised data-highlighted:text-ink [&_svg]:size-4 [&_svg]:text-ink-3'

function Account() {
  const { t, i18n } = useTranslation()
  const me = useMe().data
  const logout = useRef<HTMLFormElement>(null)
  const switchLang = () => {
    const next = i18n.language === 'tr' ? 'en' : 'tr'
    localStorage.setItem('lang', next)
    void i18n.changeLanguage(next)
  }
  const [theme, setThemeState] = useState(getTheme)
  // Sırayla: sistem → açık → koyu.
  const nextTheme = () => {
    const next = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]
    setTheme(next)
    setThemeState(next)
  }
  if (!me) return null
  return (
    <>
      <Menu.Root>
        <Menu.Trigger className="flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors duration-150 hover:bg-ink/[0.04] data-popup-open:bg-ink/[0.04]">
          <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-lg bg-ink text-[13px] font-medium text-page">
            {me.display.slice(0, 1).toUpperCase()}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] text-ink">{me.display}</span>
            <span className="block truncate text-xs text-ink-3">{t(`role.${me.role}`)}</span>
          </span>
          <ChevronsUpDown className="size-4 shrink-0 text-ink-3" strokeWidth={1.5} />
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Positioner side="top" align="start" sideOffset={8} className="outline-none">
            <Menu.Popup className="w-56 origin-[var(--transform-origin)] rounded-xl border border-line bg-card p-1 shadow-[0_8px_24px_rgba(0,0,0,0.08)] outline-none transition-[scale,opacity] duration-150 ease-out data-ending-style:scale-[0.98] data-ending-style:opacity-0 data-starting-style:scale-[0.98] data-starting-style:opacity-0">
              <Menu.Item className={menuItem} onClick={switchLang}><Languages strokeWidth={1.5} />{t('nav.language')}</Menu.Item>
              <Menu.Item className={menuItem} onClick={nextTheme} closeOnClick={false}><SunMoon strokeWidth={1.5} />{t('nav.theme', { mode: t(`theme.${theme}`) })}</Menu.Item>
              <Menu.Item className={menuItem} onClick={() => window.location.assign('/tickets')}><PanelsTopLeft strokeWidth={1.5} />{t('nav.oldPanel')}</Menu.Item>
              <Menu.Separator className="my-1 h-px bg-line" />
              <Menu.Item className={menuItem} onClick={() => logout.current?.requestSubmit()}><LogOut strokeWidth={1.5} />{t('nav.logout')}</Menu.Item>
            </Menu.Popup>
          </Menu.Positioner>
        </Menu.Portal>
      </Menu.Root>
      {/* Çıkış sunucunun formu: oturum iptali + çerez silme orada (app/web/auth_routes.py). */}
      <form ref={logout} method="post" action="/logout" hidden>
        <input type="hidden" name="csrf_token" value={me.csrf_token ?? ''} />
      </form>
    </>
  )
}

export default function App() {
  const { t } = useTranslation()
  const me = useMe().data
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr] print:block">
      <aside className="no-print flex flex-col border-b border-line bg-raised/60 px-3 py-4 lg:sticky lg:top-0 lg:h-dvh lg:border-r lg:border-b-0">
        <div className="mb-6 px-2.5">
          <p className="flex items-center gap-2 text-base leading-5 font-semibold"><LogoMark className="size-5 text-accent-ink" />OpsAgent</p>
          <p className="truncate text-xs text-ink-3">{me?.tenant_name ?? ' '}</p>
        </div>
        <nav aria-label={t('nav.main')} className="flex-1">
          <Group label={t('nav.ops')}>
            <Item to="/overview" icon={LayoutDashboard} label={t('nav.overview')} />
            <Item to="/tickets" icon={Inbox} label={t('nav.tickets')} />
            <Item to="/agent" icon={Bot} label={t('nav.agent')} />
            <Item to="/traces" icon={Activity} label={t('nav.traces')} />
            <Item to="/quality" icon={Gauge} label={t('nav.quality')} />
            {me?.tenant_kind === 'DEMO' && can(me, 'OWNER') && <Item to="/outbox" icon={MailOpen} label={t('nav.outbox')} />}
          </Group>
          <Group label={t('nav.knowledge')}>
            <Item to="/articles" icon={BookOpen} label={t('nav.articles')} />
            <Item to="/plans" icon={Tags} label={t('nav.plans')} />
          </Group>
          {can(me, 'OWNER') && (
            <Group label={t('nav.admin')}>
              <Item to="/settings/team" icon={Users} label={t('nav.team')} />
              <Item to="/audit" icon={ScrollText} label={t('nav.audit')} />
              <Item to="/settings/webhooks" icon={Webhook} label={t('nav.webhooks')} />
              <Item to="/settings/data" icon={FileSpreadsheet} label={t('nav.data')} />
              <Item to="/settings/widget" icon={MessageSquare} label={t('nav.widget')} />
              <Item to="/settings/crawl" icon={Globe} label={t('nav.crawl')} />
              <Item to="/settings/mcp" icon={Plug} label={t('nav.mcp')} />
            </Group>
          )}
        </nav>
        <div className="mt-6 border-t border-line pt-3"><Account /></div>
      </aside>
      <main className="min-w-0 px-6 py-8 lg:px-10">
        <div className="mx-auto max-w-[1280px]">
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            <Route path="/overview" element={<Overview />} />
            <Route path="/tickets" element={<Tickets />} />
            <Route path="/tickets/:id" element={<TicketDetail />} />
            <Route path="/agent" element={<Agent />} />
            <Route path="/agent/compare" element={<RunCompare />} />
            <Route path="/agent/runs/:id" element={<RunDetail />} />
            <Route path="/plans" element={<Plans />} />
            <Route path="/quality" element={<Suspense fallback={null}><Quality /></Suspense>} />
            <Route path="/traces" element={<Traces />} />
            <Route path="/outbox" element={<Outbox />} />
            <Route path="/quality/compare" element={<EvalCompare />} />
            <Route path="/quality/traces/:report/:case/:repeat" element={<EvalTrace />} />
            <Route path="/articles" element={<Articles />} />
            <Route path="/articles/new" element={<ArticleEdit />} />
            <Route path="/articles/:id/edit" element={<ArticleEdit />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/settings/webhooks" element={<Webhooks />} />
            <Route path="/settings/mcp" element={<McpSettings />} />
            <Route path="/settings/team" element={<TeamSettings />} />
            <Route path="/settings/data" element={<DataIO />} />
            <Route path="/settings/widget" element={<WidgetSettings />} />
            <Route path="/settings/crawl" element={<CrawlSettings />} />
            <Route path="*" element={<Navigate to="/overview" replace />} />
          </Routes>
        </div>
      </main>
    </div>
  )
}
