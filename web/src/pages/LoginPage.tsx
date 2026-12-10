import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { KeyRound, Loader2, ShieldCheck, Sparkles, Send, Zap } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { Button, Field, Input, useToast } from '../ui'

declare global {
  interface Window {
    onTelegramAuth?: (user: Record<string, string>) => void
  }
}

interface Flags {
  password_login: boolean
  telegram_login: boolean
  bot_username: string
}

export function LoginPage() {
  const { user, loginPassword, loginTelegram } = useAuth()
  const { t } = useI18n()
  const navigate = useNavigate()
  const location = useLocation()
  const { push } = useToast()
  const [password, setPassword] = useState('')
  const [login, setLogin] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const widgetRef = useRef<HTMLDivElement>(null)

  const flagsQuery = useQuery({
    queryKey: ['auth-config'],
    queryFn: () => api.get<{ flags: Flags }>('/auth/config'),
  })
  const flags = flagsQuery.data?.flags

  useEffect(() => {
    if (!flags?.telegram_login || !flags.bot_username || !widgetRef.current) return
    window.onTelegramAuth = async (data) => {
      try {
        await loginTelegram(data)
        const from = (location.state as { from?: string } | null)?.from || '/'
        navigate(from, { replace: true })
      } catch (err: any) {
        push(err?.message || t('login.error'), 'error')
      }
    }
    const script = document.createElement('script')
    script.src = 'https://telegram.org/js/telegram-widget.js?22'
    script.async = true
    script.setAttribute('data-telegram-login', flags.bot_username)
    script.setAttribute('data-size', 'large')
    script.setAttribute('data-radius', '10')
    script.setAttribute('data-userpic', 'true')
    script.setAttribute('data-onauth', 'onTelegramAuth(user)')
    script.setAttribute('data-request-access', 'write')
    widgetRef.current.innerHTML = ''
    widgetRef.current.appendChild(script)
    return () => {
      delete window.onTelegramAuth
      if (widgetRef.current) widgetRef.current.innerHTML = ''
    }
  }, [flags?.telegram_login, flags?.bot_username, loginTelegram, navigate, location.state, push, t])

  if (user) return <Navigate to="/" replace />

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      await loginPassword(login, password)
      const from = (location.state as { from?: string } | null)?.from || '/'
      navigate(from, { replace: true })
    } catch (err: any) {
      setError(err?.message || t('login.error'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_0.9fr]">
      <section className="relative hidden overflow-hidden p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="absolute inset-0 bg-[radial-gradient(900px_500px_at_20%_0%,rgba(99,102,241,0.32),transparent_60%),radial-gradient(700px_400px_at_90%_80%,rgba(34,211,238,0.18),transparent_55%)]" />
        <div className="relative">
          <div className="mb-10 flex items-center gap-3">
            <img
              src="/mjolnir.svg"
              alt="TG Admin Bot"
              className="h-12 w-12 rounded-2xl shadow-xl shadow-cyan-950/40"
            />
            <div>
              <div className="text-lg font-extrabold tracking-tight">TG Admin Bot</div>
              <div className="text-[11px] uppercase tracking-[0.2em] text-[var(--muted)]">control center</div>
            </div>
          </div>
          <h1 className="max-w-xl text-5xl font-black leading-[1.05] tracking-tight">
            Порядок в чате.
            <br />
            <span className="bg-gradient-to-r from-[var(--accent-2)] to-[var(--accent)] bg-clip-text text-transparent">
              Без рутины.
            </span>
          </h1>
          <p className="mt-5 max-w-lg text-sm leading-relaxed text-[var(--muted)]">
            Модерация, ранги, тегалка, активность, AI-ассистент и автопосты — в одной панели.
            Настраивается под ваш чат за пару минут.
          </p>
        </div>
        <div className="relative grid grid-cols-2 gap-3">
          {[
            { icon: ShieldCheck, title: 'Умная модерация', text: 'Капча, антифлуд, ссылки и AI-токсичность' },
            { icon: Sparkles, title: 'AI с памятью', text: 'RAG, персоны, vision и саммари' },
            { icon: Zap, title: 'Автоматизация', text: 'Тегалка, инвайты, предупреждения' },
            { icon: Send, title: 'Автопосты', text: 'Cron, медиа, кнопки и превью' },
          ].map((item) => (
            <div key={item.title} className="card p-4">
              <item.icon size={18} className="text-[var(--accent-2)]" />
              <div className="mt-2 text-sm font-bold">{item.title}</div>
              <div className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{item.text}</div>
            </div>
          ))}
        </div>
        <div className="relative text-[11px] text-[var(--muted)]">
          © {new Date().getFullYear()} TG Admin Bot · aiogram + FastAPI + React
        </div>
      </section>

      <section className="flex items-center justify-center p-5">
        <div className="card w-full max-w-[420px] p-7">
          <div className="mb-6 flex items-center gap-3 lg:hidden">
            <img src="/mjolnir.svg" alt="TG Admin Bot" className="h-10 w-10 rounded-xl" />
            <div className="text-base font-extrabold">TG Admin Bot</div>
          </div>
          <h2 className="text-2xl font-extrabold tracking-tight">{t('login.title')}</h2>
          <p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{t('login.subtitle')}</p>

          {flags?.telegram_login && (
            <div className="mt-6">
              <div ref={widgetRef} className="flex min-h-[44px] justify-center" />
              {flags.password_login && (
                <div className="my-5 flex items-center gap-3 text-[10px] uppercase tracking-wider text-[var(--muted)]">
                  <span className="h-px flex-1 bg-[var(--border)]" />
                  или
                  <span className="h-px flex-1 bg-[var(--border)]" />
                </div>
              )}
            </div>
          )}

          {flags?.password_login && (
            <form onSubmit={submit} className="mt-5 space-y-4">
              <Field label={t('login.login')} hint={t('login.loginHint')}>
                <Input
                  value={login}
                  onChange={(event) => setLogin(event.target.value)}
                  placeholder={t('login.loginPlaceholder')}
                  autoComplete="username"
                />
              </Field>
              <Field label={t('login.password')}>
                <Input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  required
                />
              </Field>
              {error && <div className="rounded-lg border border-[color-mix(in_srgb,var(--danger)_35%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,transparent)] px-3 py-2 text-xs text-[var(--danger)]">{error}</div>}
              <Button type="submit" variant="primary" className="w-full" loading={loading} icon={!loading ? <KeyRound size={15} /> : undefined}>
                {t('login.submit')}
              </Button>
            </form>
          )}

          {flagsQuery.isLoading && (
            <div className="mt-6 flex justify-center text-[var(--muted)]">
              <Loader2 size={18} className="animate-spin" />
            </div>
          )}

          {!flagsQuery.isLoading && !flags?.password_login && !flags?.telegram_login && (
            <div className="mt-6 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-4 text-xs leading-relaxed text-[var(--muted)]">
              Вход не настроен. Укажите <code>ADMIN_PASSWORD</code> или <code>BOT_TOKEN</code> + домен в
              <code> .env</code> и перезапустите приложение.
            </div>
          )}

          <p className="mt-6 text-center text-[10px] leading-relaxed text-[var(--muted)]">
            Защищённый вход · сессии в HttpOnly cookie · CSRF-защита
          </p>
        </div>
      </section>
    </div>
  )
}
