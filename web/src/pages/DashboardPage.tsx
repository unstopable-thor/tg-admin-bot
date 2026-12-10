import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CalendarClock,
  CheckCircle2,
  MessageSquare,
  Sparkles,
  Users,
  Zap,
} from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { ActivityChart } from '../charts'
import { fmtDate, fmtNumber, fmtRelative, statusTone } from '../lib'
import { Badge, Card, Empty, PageHeader, Spinner, StatCard } from '../ui'

interface Health {
  ok: boolean
  database: boolean
  bot: {
    enabled: boolean
    token_configured: boolean
    polling: boolean
    polling_active: boolean
    polling_conflict: boolean
    username: string | null
    mode: string
  }
  userbot: { status: string; available: boolean; configured: boolean }
  ai: { available: boolean; model: string }
  rag: { enabled: boolean }
}

export function DashboardPage() {
  const { t } = useI18n()
  const { chats, chatId } = useChat()
  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/system/health') })
  const posts = useQuery({ queryKey: ['posts', 'upcoming'], queryFn: () => api.get<any[]>('/posts') })
  const stats = useQuery({
    queryKey: ['chat-stats', chatId],
    queryFn: () => api.get<any>(`/chats/${chatId}/stats`),
    enabled: Boolean(chatId),
  })

  const members = chats.reduce((sum, chat) => sum + (chat.counts?.members ?? 0), 0)
  const messagesToday = chats.reduce((sum, chat) => sum + (chat.counts?.messages_today ?? 0), 0)
  const activeToday = chats.reduce((sum, chat) => sum + (chat.counts?.active_today ?? 0), 0)
  const upcoming = (posts.data ?? [])
    .filter((post) => post.status === 'scheduled' && post.next_run_at)
    .sort((a, b) => String(a.next_run_at).localeCompare(String(b.next_run_at)))
    .slice(0, 5)

  return (
    <div>
      <PageHeader
        title={t('dashboard.title')}
        subtitle={t('dashboard.subtitle')}
        actions={
          <Link to="/posts" className="btn btn-primary">
            <CalendarClock size={15} /> Новый пост
          </Link>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Чаты" value={fmtNumber(chats.length)} hint="подключено" icon={<Bot size={18} />} tone="accent" />
        <StatCard label="Участники" value={fmtNumber(members)} hint="в базе" icon={<Users size={18} />} />
        <StatCard label="Сообщений сегодня" value={fmtNumber(messagesToday)} hint={`${fmtNumber(activeToday)} активных`} icon={<MessageSquare size={18} />} />
        <StatCard label="AI" value={health.data?.ai.available ? 'on' : 'off'} hint={health.data?.ai.model ?? '—'} icon={<Sparkles size={18} />} tone={health.data?.ai.available ? 'success' : 'warning'} />
      </div>

      <div className="mb-5 grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Card
          title={chatId ? `Активность · ${chats.find((chat) => chat.id === chatId)?.title ?? ''}` : 'Активность'}
          subtitle="Последние 30 дней"
          actions={<Link to="/analytics" className="btn btn-sm">Аналитика <ArrowRight size={13} /></Link>}
        >
          {stats.isLoading && <Spinner />}
          {stats.data && <ActivityChart data={stats.data.activity ?? []} />}
          {!chatId && <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />}
        </Card>

        <Card title="Состояние системы" subtitle="Ключевые сервисы">
          {health.isLoading && <Spinner />}
          {health.data && (
            <div className="space-y-3">
              <StatusRow
                ok={health.data.bot.enabled && (health.data.bot.polling_active || health.data.bot.mode === 'webhook')}
                title="Telegram-бот"
                text={
                  health.data.bot.mode === 'webhook'
                    ? `@${health.data.bot.username || 'bot'} · webhook`
                    : health.data.bot.polling_active
                      ? `@${health.data.bot.username || 'bot'} · polling`
                      : health.data.bot.polling_conflict
                        ? 'Конфликт: другой экземпляр использует этот токен'
                        : health.data.bot.token_configured
                          ? 'Токен есть, polling запускается'
                          : 'Токен не задан'
                }
              />
              <StatusRow
                ok={health.data.database}
                title="База данных"
                text={health.data.database ? 'Доступна' : 'Ошибка подключения'}
              />
              <StatusRow
                ok={health.data.userbot.available}
                title="Userbot"
                text={
                  health.data.userbot.available
                    ? 'Подключён'
                    : health.data.userbot.configured
                      ? 'Настроен, но не подключён'
                      : 'Не настроен (опционально)'
                }
                warning={!health.data.userbot.configured}
              />
              <StatusRow
                ok={health.data.ai.available}
                title="AI-провайдер"
                text={health.data.ai.available ? health.data.ai.model : 'Ключ AI_API_KEY не задан'}
                warning={!health.data.ai.available}
              />
              <StatusRow
                ok={health.data.rag.enabled}
                title="RAG"
                text={health.data.rag.enabled ? 'Включён' : 'Выключен'}
                warning={!health.data.rag.enabled}
              />
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        <Card
          title="Ближайшие публикации"
          subtitle="Запланированные посты"
          actions={<Link to="/posts" className="btn btn-sm">Все посты <ArrowRight size={13} /></Link>}
        >
          {upcoming.length === 0 ? (
            <Empty
              title="Нет запланированных постов"
              description="Создайте первый автопост: текст, медиа, кнопки и расписание."
              action={<Link to="/posts" className="btn btn-sm btn-primary">Создать</Link>}
              icon={<CalendarClock size={20} />}
            />
          ) : (
            <div className="space-y-2">
              {upcoming.map((post) => (
                <Link
                  key={post.id}
                  to="/posts"
                  className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 transition hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-semibold">{post.title || 'Без названия'}</div>
                    <div className="text-[11px] text-[var(--muted)]">
                      {fmtDate(post.next_run_at)} · {post.targets?.length ?? 0} чат(ов)
                    </div>
                  </div>
                  <Badge tone={statusTone(post.status)}>{post.status}</Badge>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card title="Чаты" subtitle="Быстрый переход" actions={<Link to="/chats" className="btn btn-sm">Все <ArrowRight size={13} /></Link>}>
          {chats.length === 0 ? (
            <Empty
              title="Бот ещё не добавлен"
              description="Добавьте бота в группу и выдайте права администратора."
              icon={<Bot size={20} />}
            />
          ) : (
            <div className="space-y-2">
              {chats.slice(0, 5).map((chat) => (
                <Link
                  key={chat.id}
                  to={`/chats/${chat.id}`}
                  className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 transition hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-semibold">{chat.title}</div>
                    <div className="text-[11px] text-[var(--muted)]">
                      {fmtNumber(chat.counts.members)} участников · {fmtNumber(chat.counts.messages_today)} сообщений сегодня
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {chat.bot_is_admin ? (
                      <Badge tone="success"><CheckCircle2 size={11} /> admin</Badge>
                    ) : (
                      <Badge tone="warning"><AlertTriangle size={11} /> нет прав</Badge>
                    )}
                    <Zap size={14} className="text-[var(--muted)]" />
                  </div>
                </Link>
              ))}
            </div>
          )}
          <div className="mt-3 text-[11px] text-[var(--muted)]">Обновлено {fmtRelative(new Date().toISOString())}</div>
        </Card>
      </div>
    </div>
  )
}

function StatusRow({ ok, title, text, warning }: { ok: boolean; title: string; text: string; warning?: boolean }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5">
      <span className="mt-0.5" style={{ color: ok ? 'var(--success)' : warning ? 'var(--warning)' : 'var(--danger)' }}>
        {ok ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
      </span>
      <div>
        <div className="text-sm font-semibold">{title}</div>
        <div className="text-[11px] text-[var(--muted)]">{text}</div>
      </div>
    </div>
  )
}
