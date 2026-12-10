import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import {
  BarChart3,
  Bot,
  CalendarClock,
  ChevronDown,
  Languages,
  LayoutDashboard,
  LogOut,
  Menu,
  MessagesSquare,
  Moon,
  Newspaper,
  ScrollText,
  Settings,
  Sparkles,
  Sun,
  Tag,
  Trophy,
  UserPlus,
  Users,
  X,
} from 'lucide-react'
import { useAuth } from './auth'
import { useChat } from './chat'
import { useI18n } from './i18n'
import { cx } from './lib'
import { IconButton, Select } from './ui'

const navItems = [
  { to: '/', key: 'nav.dashboard', icon: LayoutDashboard, end: true },
  { to: '/chats', key: 'nav.chats', icon: MessagesSquare },
  { to: '/members', key: 'nav.members', icon: Users },
  { to: '/tagging', key: 'nav.tagging', icon: Tag },
  { to: '/gamification', key: 'nav.gamification', icon: Trophy },
  { to: '/analytics', key: 'nav.analytics', icon: BarChart3 },
  { to: '/posts', key: 'nav.posts', icon: CalendarClock },
  { to: '/digests', key: 'nav.digests', icon: Newspaper },
  { to: '/ai', key: 'nav.ai', icon: Sparkles },
  { to: '/invites', key: 'nav.invites', icon: UserPlus },
  { to: '/logs', key: 'nav.logs', icon: ScrollText },
  { to: '/system', key: 'nav.system', icon: Settings },
]

export function Layout() {
  const { user, logout } = useAuth()
  const { chats, chatId, selectChat } = useChat()
  const { t, lang, setLang } = useI18n()
  const location = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [theme, setTheme] = useState<'dark' | 'light'>(() =>
    localStorage.getItem('tgab-theme') === 'light' ? 'light' : 'dark',
  )

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    localStorage.setItem('tgab-theme', theme)
  }, [theme])

  useEffect(() => {
    setMobileOpen(false)
  }, [location.pathname])

  useEffect(() => {
    const source = new EventSource('/api/v1/events', { withCredentials: true })
    const refresh = () => {
      queryClient.invalidateQueries({ queryKey: ['tag-runs'] })
      queryClient.invalidateQueries({ queryKey: ['posts'] })
      queryClient.invalidateQueries({ queryKey: ['chats'] })
      queryClient.invalidateQueries({ queryKey: ['members'] })
    }
    source.addEventListener('job.progress', refresh)
    source.addEventListener('job.failed', refresh)
    source.addEventListener('tag.completed', refresh)
    return () => source.close()
  }, [queryClient])

  const initials = (user?.display_name || 'A')
    .split(' ')
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()

  return (
    <div className="min-h-screen">
      {mobileOpen && (
        <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={() => setMobileOpen(false)} />
      )}
      <aside
        className={cx(
          'fixed inset-y-0 left-0 z-50 flex w-[248px] flex-col border-r border-[var(--border)] bg-[color-mix(in_srgb,var(--panel-solid)_86%,transparent)] px-3 py-4 backdrop-blur-xl transition-transform lg:translate-x-0',
          mobileOpen ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="mb-6 flex items-center gap-3 px-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-[var(--accent)] to-[var(--accent-2)] text-white shadow-lg">
            <Bot size={21} />
          </div>
          <div>
            <div className="text-[15px] font-extrabold tracking-tight">TG Admin</div>
            <div className="text-[10px] uppercase tracking-[0.16em] text-[var(--muted)]">control center</div>
          </div>
          <button className="ml-auto lg:hidden" onClick={() => setMobileOpen(false)}>
            <X size={18} />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-auto">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => cx('nav-link', isActive && 'active')}
            >
              <item.icon size={17} />
              {t(item.key)}
            </NavLink>
          ))}
        </nav>

        <div className="mt-4 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
          <div className="mb-2 text-[10px] font-bold uppercase tracking-wider text-[var(--muted)]">
            {t('common.language')} / {t('common.theme')}
          </div>
          <div className="flex items-center gap-2">
            <button
              className={cx('btn btn-sm flex-1', lang === 'ru' && 'btn-primary')}
              onClick={() => setLang('ru')}
            >
              RU
            </button>
            <button
              className={cx('btn btn-sm flex-1', lang === 'en' && 'btn-primary')}
              onClick={() => setLang('en')}
            >
              EN
            </button>
            <IconButton
              aria-label="Theme"
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            >
              {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
            </IconButton>
          </div>
        </div>
      </aside>

      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-[color-mix(in_srgb,var(--bg)_72%,transparent)] backdrop-blur-xl">
          <div className="flex h-16 items-center gap-3 px-4 lg:px-6">
            <IconButton className="lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Menu">
              <Menu size={18} />
            </IconButton>
            <div className="hidden items-center gap-2 text-xs text-[var(--muted)] sm:flex">
              <Languages size={14} />
              <span>Telegram</span>
              <ChevronDown size={13} className="-rotate-90" />
              <span className="text-[var(--text)]">{t('common.settings')}</span>
            </div>
            <div className="ml-auto flex items-center gap-2">
              <Select
                value={chatId ?? ''}
                onChange={(event) => selectChat(Number(event.target.value))}
                className="max-w-[220px] py-2 text-xs sm:max-w-[300px]"
                aria-label={t('common.selectChat')}
              >
                {chats.length === 0 && <option value="">{t('common.selectChat')}</option>}
                {chats.map((chat) => (
                  <option key={chat.id} value={chat.id}>
                    {chat.title}
                  </option>
                ))}
              </Select>
              <div className="hidden items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-2.5 py-1.5 sm:flex">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-[var(--accent)] to-[var(--accent-2)] text-[10px] font-bold text-white">
                  {initials}
                </div>
                <div className="leading-tight">
                  <div className="max-w-[120px] truncate text-xs font-semibold">{user?.display_name}</div>
                  <div className="text-[10px] text-[var(--muted)]">
                    {user?.role === 'owner' ? t('common.owner') : t('common.admin')}
                  </div>
                </div>
              </div>
              <IconButton
                aria-label="Logout"
                onClick={async () => {
                  await logout()
                  navigate('/login')
                }}
              >
                <LogOut size={16} />
              </IconButton>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1500px] px-4 py-6 lg:px-7">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
