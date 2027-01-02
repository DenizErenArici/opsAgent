import { Menu } from '@base-ui/react/menu'
import { Activity, BookOpen, Bot, Building2, ChevronRight, ChevronsUpDown, FileSpreadsheet, Gauge, Globe, Inbox, Languages, LayoutDashboard, ListChecks, LogOut, Mail, MailOpen, Menu as MenuIcon, MessageSquare, Plug, ScrollText, SunMoon, Tags, Users, Webhook, X } from 'lucide-react'
import { Suspense, lazy, useEffect, useRef, useState, type ComponentType, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, Navigate, Route, Routes, useLocation } from 'react-router'
import { can, useMe } from './session'
import { THEMES, getTheme, setTheme } from './theme'
import { Button, cn, menuItem, menuPopup } from './ui'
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
import WorkQueue from './pages/WorkQueue'
import Webhooks from './pages/Webhooks'
import WebhookDeliveries from './pages/WebhookDeliveries'
import WidgetInstall from './pages/WidgetInstall'
import MailInbox from './pages/MailInbox'
import MailRules from './pages/MailRules'
import McpSettings from './pages/McpSettings'
import TeamSettings from './pages/TeamSettings'
import { Bell } from './components/Bell'
import { LogoMark } from './Logo'

// Grafik kütüphanesi (Recharts, ~127 KB gz) sadece Kalite sayfasında: o sayfa açılınca iner.
const Quality = lazy(() => import('./pages/Quality'))

type Icon = ComponentType<{ className?: string; strokeWidth?: number }>
const row = 'flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-sm transition-colors duration-150'
const idle = 'text-ink-2 hover:bg-ink/[0.04] hover:text-ink'

function Item({ to, icon: Icon, label, end }: { to: string; icon?: Icon; label: string; end?: boolean }) {
  return (
    <NavLink to={to} end={end} data-tour={to.slice(1)}
      className={({ isActive }) => cn(row, !Icon && 'h-8 pl-9 text-[13px]', isActive ? 'bg-accent-soft font-medium text-accent-ink' : idle)}>
      {Icon && <Icon className="size-4 shrink-0" strokeWidth={1.5} />}
      <span className="truncate">{label}</span>
    </NavLink>
  )
}

/** Birden çok sayfası olan bölüm: tıklayınca alt sayfaları açılır. İçindeyken kendiliğinden açıktır. */
function Module({ base, icon: Icon, label, items }: { base: string; icon: Icon; label: string; items: [to: string, label: string][] }) {
  const inside = useLocation().pathname.startsWith(base)
  const [choice, setChoice] = useState<boolean | null>(null)
  useEffect(() => setChoice(null), [inside])
  const open = choice ?? inside
  return (
    <div data-tour={base.slice(1)}>
      <button type="button" aria-expanded={open} onClick={() => setChoice(!open)} className={cn(row, 'group', idle, inside && 'font-medium text-ink')}>
        <Icon className="size-4 shrink-0" strokeWidth={1.5} />
        <span className="flex-1 truncate">{label}</span>
        <ChevronRight aria-hidden className="size-4 text-ink-3 transition-transform duration-150 group-aria-expanded:rotate-90" strokeWidth={1.5} />
      </button>
      {open && <div className="mt-0.5 flex flex-col gap-0.5">{items.map(([to, text]) => <Item key={to} to={to} label={text} end />)}</div>}
    </div>
  )
}

function Group({ label, tour, children }: { label: string; tour?: string; children: ReactNode }) {
  return (
    <div data-tour={tour} className="mt-6 first:mt-0">
      <p className="mb-1.5 px-2.5 text-xs font-medium text-ink-3">{label}</p>
      <div className="flex flex-col gap-0.5">{children}</div>
    </div>
  )
}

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
            <Menu.Popup className={cn(menuPopup, 'w-56')}>
              <Menu.Item className={menuItem} onClick={switchLang}><Languages strokeWidth={1.5} />{t('nav.language')}</Menu.Item>
              <Menu.Item className={menuItem} onClick={nextTheme} closeOnClick={false}><SunMoon strokeWidth={1.5} />{t('nav.theme', { mode: t(`theme.${theme}`) })}</Menu.Item>
              <Menu.Item className={menuItem} onClick={() => window.location.assign('/select-tenant')}><Building2 strokeWidth={1.5} />{t('nav.switchCompany')}</Menu.Item>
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
  const owner = can(me, 'OWNER')
  const { pathname } = useLocation()
  const [menu, setMenu] = useState(false)  // dar ekranda yan menü gizli, üst çubuktan açılır
  useEffect(() => setMenu(false), [pathname])
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr] print:block">
      <div className="no-print sticky top-0 z-20 flex h-14 items-center justify-between border-b border-line bg-card px-4 lg:hidden">
        <p className="flex items-center gap-2 font-semibold"><LogoMark className="size-5 text-accent-ink" />OpsAgent</p>
        <div className="flex items-center gap-1">
          <Bell />
          <Button variant="ghost" className="w-9 px-0" aria-label={t('nav.main')} aria-expanded={menu} onClick={() => setMenu(!menu)}>
            {menu ? <X strokeWidth={1.5} /> : <MenuIcon strokeWidth={1.5} />}
          </Button>
        </div>
      </div>
      <aside className={cn('no-print flex flex-col border-b border-line bg-card px-3 py-4 lg:sticky lg:top-0 lg:h-dvh lg:border-r lg:border-b-0', !menu && 'max-lg:hidden')}>
        <div className="mb-6 flex items-start justify-between gap-2 pl-2.5">
          <div className="min-w-0">
            <p className="flex items-center gap-2 text-base leading-5 font-semibold max-lg:hidden"><LogoMark className="size-5 text-accent-ink" />OpsAgent</p>
            <p className="truncate text-xs text-ink-3 lg:mt-1">{me?.tenant_name ?? ' '}</p>
          </div>
          <div className="-mt-1 max-lg:hidden"><Bell /></div>
        </div>
        <nav aria-label={t('nav.main')} className="flex-1 lg:-mx-3 lg:min-h-0 lg:overflow-y-auto lg:px-3">
          <Group label={t('nav.ops')}>
            <Item to="/overview" icon={LayoutDashboard} label={t('nav.overview')} />
            <Item to="/work" icon={ListChecks} label={t('work.title')} />
            <Item to="/tickets" icon={Inbox} label={t('nav.tickets')} />
            {owner ? <Module base="/mail" icon={Mail} label={t('nav.mail')} items={[['/mail', t('nav.mailInbox')], ['/mail/rules', t('nav.mailRules')]]} />
              : <Item to="/mail" icon={Mail} label={t('nav.mailInbox')} />}
            <Item to="/agent" icon={Bot} label={t('nav.agent')} />
            <Item to="/traces" icon={Activity} label={t('nav.traces')} />
            <Item to="/quality" icon={Gauge} label={t('nav.quality')} />
            {me?.tenant_kind === 'DEMO' && owner && <Item to="/outbox" icon={MailOpen} label={t('nav.outbox')} />}
          </Group>
          <Group label={t('nav.knowledge')}>
            <Item to="/articles" icon={BookOpen} label={t('nav.articles')} />
            <Item to="/plans" icon={Tags} label={t('nav.plans')} />
          </Group>
          {owner && (
            <Group label={t('nav.admin')} tour="admin">
              <Item to="/settings/team" icon={Users} label={t('nav.team')} />
              <Item to="/audit" icon={ScrollText} label={t('nav.audit')} />
              <Module base="/settings/webhooks" icon={Webhook} label={t('nav.webhooks')}
                items={[['/settings/webhooks', t('nav.webhookEndpoints')], ['/settings/webhooks/deliveries', t('nav.webhookDeliveries')]]} />
              <Module base="/settings/widget" icon={MessageSquare} label={t('nav.widget')}
                items={[['/settings/widget', t('nav.widgetLook')], ['/settings/widget/install', t('nav.widgetInstall')]]} />
              <Item to="/settings/crawl" icon={Globe} label={t('nav.crawl')} />
              <Item to="/settings/mcp" icon={Plug} label={t('nav.mcp')} />
              <Item to="/settings/data" icon={FileSpreadsheet} label={t('nav.data')} />
            </Group>
          )}
        </nav>
        <div data-tour="account" className="mt-6 border-t border-line pt-3 lg:mt-0"><Account /></div>
      </aside>
      <main className="min-w-0 px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
        <div className="mx-auto max-w-[1280px]">
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            <Route path="/overview" element={<Overview />} />
            <Route path="/work" element={<WorkQueue />} />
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
            <Route path="/settings/webhooks/deliveries" element={<WebhookDeliveries />} />
            <Route path="/mail" element={<MailInbox />} />
            <Route path="/mail/rules" element={<MailRules />} />
            <Route path="/settings/mail" element={<Navigate to="/mail/rules" replace />} />
            <Route path="/settings/mcp" element={<McpSettings />} />
            <Route path="/settings/team" element={<TeamSettings />} />
            <Route path="/settings/data" element={<DataIO />} />
            <Route path="/settings/widget" element={<WidgetSettings />} />
            <Route path="/settings/widget/install" element={<WidgetInstall />} />
            <Route path="/settings/crawl" element={<CrawlSettings />} />
            <Route path="*" element={<Navigate to="/overview" replace />} />
          </Routes>
        </div>
      </main>
    </div>
  )
}
