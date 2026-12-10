import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ExternalLink,
  Link2,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react'
import { api } from '../api'
import { ActivityChart } from '../charts'
import { ConfigCard, type FieldDef } from '../components/ConfigForm'
import { useI18n } from '../i18n'
import { fmtDate, fmtNumber, formatTgHtml, statusTone } from '../lib'
import type { Chat, ChatSettings } from '../types'
import { Badge, Button, Card, Empty, Field, Input, PageHeader, Spinner, Switch, Tabs, Textarea, useToast } from '../ui'

export function ChatDetailPage() {
  const { chatId } = useParams()
  const id = Number(chatId)
  const { t } = useI18n()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState('overview')
  const [settings, setSettings] = useState<ChatSettings | null>(null)

  const chatQuery = useQuery({
    queryKey: ['chat', id],
    queryFn: () => api.get<Chat & { settings: ChatSettings }>(`/chats/${id}`),
    enabled: Number.isFinite(id),
  })
  const statsQuery = useQuery({
    queryKey: ['chat-stats', id],
    queryFn: () => api.get<any>(`/chats/${id}/stats`),
    enabled: Number.isFinite(id),
  })
  const onboardingQuery = useQuery({
    queryKey: ['onboarding', id],
    queryFn: () => api.get<any>(`/chats/${id}/onboarding`),
    enabled: Number.isFinite(id),
  })
  const inactiveQuery = useQuery({
    queryKey: ['inactive', id],
    queryFn: () => api.get<any>(`/chats/${id}/inactive`),
    enabled: Number.isFinite(id) && tab === 'inactivity',
  })

  useEffect(() => {
    if (chatQuery.data?.settings) setSettings(chatQuery.data.settings)
  }, [chatQuery.data])

  const patch = useMutation({
    mutationFn: (body: Record<string, any>) => api.patch<ChatSettings>(`/chats/${id}/settings`, body),
    onSuccess: (data) => {
      setSettings(data)
      queryClient.invalidateQueries({ queryKey: ['chat', id] })
      queryClient.invalidateQueries({ queryKey: ['chats'] })
      push('Настройки сохранены', 'success')
    },
    onError: (error: any) => push(error?.message || 'Не удалось сохранить', 'error'),
  })

  const sync = useMutation({
    mutationFn: () => api.post<any>(`/chats/${id}/sync`),
    onSuccess: (data) => {
      push(`Синхронизировано: ${data.participants} участников`, 'success')
      queryClient.invalidateQueries({ queryKey: ['chat', id] })
    },
    onError: (error: any) => push(error?.message || 'Синхронизация недоступна', 'error'),
  })

  const refresh = useMutation({
    mutationFn: () => api.post<any>(`/chats/${id}/refresh`),
    onSuccess: () => {
      push('Права бота обновлены', 'success')
      queryClient.invalidateQueries({ queryKey: ['chat', id] })
    },
    onError: (error: any) => push(error?.message || 'Не удалось обновить права', 'error'),
  })

  const backfill = useMutation({
    mutationFn: () => api.post<{ job_id: number }>(`/chats/${id}/backfill`),
    onSuccess: (data) => push(`Задача бэкфилла #${data.job_id} запущена`, 'success'),
    onError: (error: any) => push(error?.message || 'Нужен подключённый userbot', 'error'),
  })

  const chat = chatQuery.data
  const config = (settings ?? {}) as ChatSettings

  const updateConfig = (group: keyof ChatSettings, key: string, value: any) => {
    if (!settings) return
    setSettings({ ...settings, [group]: { ...(settings[group] as any), [key]: value } } as ChatSettings)
  }

  const setTop = (key: keyof ChatSettings, value: any) => {
    if (!settings) return
    setSettings({ ...settings, [key]: value } as ChatSettings)
  }

  const tabs = [
    { id: 'overview', label: 'Обзор' },
    { id: 'welcome', label: 'Приветствие' },
    { id: 'moderation', label: 'Модерация' },
    { id: 'links', label: 'Ссылки и слова' },
    { id: 'inactivity', label: 'Молчуны' },
    { id: 'members', label: 'Участники' },
  ]

  if (chatQuery.isLoading) return <Spinner />
  if (!chat) {
    return <Empty title="Чат не найден" description="Возможно, бот удалён из чата." action={<Link className="btn" to="/chats">К списку чатов</Link>} />
  }

  const checklist = onboardingQuery.data?.checklist ?? []

  return (
    <div>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            <Link to="/chats" className="text-[var(--muted)] hover:text-[var(--text)]"><ArrowLeft size={20} /></Link>
            {chat.title}
          </span>
        }
        subtitle={`@${chat.username || 'private'} · ${chat.type} · ID ${chat.tg_id}`}
        actions={
          <>
            <Badge tone={chat.bot_is_admin ? 'success' : 'warning'}>
              {chat.bot_is_admin ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
              {chat.bot_is_admin ? 'бот-админ' : 'нет прав админа'}
            </Badge>
            <Button size="sm" onClick={() => refresh.mutate()} loading={refresh.isPending} icon={<RefreshCw size={14} />}>Права бота</Button>
            <Button size="sm" onClick={() => sync.mutate()} loading={sync.isPending} icon={<RefreshCw size={14} />}>Синхронизировать</Button>
            <Button size="sm" onClick={() => backfill.mutate()} loading={backfill.isPending} icon={<UserPlus size={14} />}>Бэкфилл</Button>
          </>
        }
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <Tabs items={tabs} value={tab} onChange={setTab} />
        <div className="flex gap-2">
          <Link to="/analytics" className="btn btn-sm">Аналитика <ExternalLink size={12} /></Link>
          <Link to="/ai" className="btn btn-sm"><Sparkles size={13} /> AI</Link>
        </div>
      </div>

      {tab === 'overview' && (
        <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
          <div className="space-y-5">
            <Card title="Активность" subtitle="Последние 30 дней">
              {statsQuery.data ? <ActivityChart data={statsQuery.data.activity ?? []} /> : <Spinner />}
            </Card>
            <Card title="Права бота" subtitle="Чек-лист возможностей">
              <div className="grid gap-2 sm:grid-cols-2">
                {checklist.map((item: any) => (
                  <div key={item.key} className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5">
                    <div>
                      <div className="text-sm font-semibold">{item.label}</div>
                      <div className="text-[10px] text-[var(--muted)]">{item.required ? 'обязательно' : 'опционально'}</div>
                    </div>
                    <Badge tone={item.ok ? 'success' : item.required ? 'danger' : 'warning'}>
                      {item.ok ? 'есть' : 'нет'}
                    </Badge>
                  </div>
                ))}
              </div>
            </Card>
          </div>
          <div className="space-y-5">
            <Card title="Статистика">
              <div className="grid grid-cols-2 gap-3">
                {[
                  ['Участники', chat.counts.members],
                  ['Активные', chat.counts.active],
                  ['Сегодня', chat.counts.messages_today],
                  ['Активных сегодня', chat.counts.active_today],
                  ['Выбрано', chat.counts.selected],
                  ['Постов', chat.counts.scheduled_posts],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                    <div className="text-xl font-bold">{fmtNumber(Number(value))}</div>
                    <div className="text-[10px] uppercase tracking-wide text-[var(--muted)]">{label}</div>
                  </div>
                ))}
              </div>
              <div className="mt-3 text-[11px] text-[var(--muted)]">Синхронизация: {fmtDate(chat.last_synced_at)}</div>
            </Card>
            <Card title="Быстрые действия">
              <div className="grid gap-2">
                <Link to="/members" className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 text-sm hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]"><Users size={15} /> Участники</Link>
                <Link to="/tagging" className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 text-sm hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]"><Link2 size={15} /> Тегалка</Link>
                <Link to="/posts" className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 text-sm hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]"><Settings2 size={15} /> Автопосты</Link>
                <Link to="/logs" className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 text-sm hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]"><ShieldCheck size={15} /> Журнал</Link>
              </div>
            </Card>
          </div>
        </div>
      )}

      {tab === 'welcome' && settings && (
        <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
          <div className="space-y-5">
            <Card
              title="Приветствие"
              subtitle="Показывается новым участникам"
              actions={<Button size="sm" variant="primary" onClick={() => patch.mutate({ welcome_enabled: settings.welcome_enabled, welcome_text: settings.welcome_text, welcome_auto_delete_seconds: settings.welcome_auto_delete_seconds })} loading={patch.isPending}>Сохранить</Button>}
            >
              <div className="space-y-4">
                <Switch checked={settings.welcome_enabled} onChange={(value) => setTop('welcome_enabled', value)} label="Включить приветствие" />
                <Field label="Текст" hint="Переменные: {name}, {username}, {chat}, {rank}, {points}">
                  <Textarea value={settings.welcome_text} onChange={(event) => setTop('welcome_text', event.target.value)} rows={5} />
                </Field>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Автоудаление, сек" hint="0 — не удалять">
                    <Input type="number" min={0} value={settings.welcome_auto_delete_seconds} onChange={(event) => setTop('welcome_auto_delete_seconds', Number(event.target.value))} />
                  </Field>
                  <Field label="Медиа-file_id" hint="Фото/видео из Telegram">
                    <Input value={settings.welcome_media_file_id || ''} onChange={(event) => setTop('welcome_media_file_id', event.target.value || null)} placeholder="AgAC..." />
                  </Field>
                </div>
                <Field label="Тип медиа">
                  <select className="select" value={settings.welcome_media_type || ''} onChange={(event) => setTop('welcome_media_type', event.target.value || null)}>
                    <option value="">Без медиа</option>
                    <option value="photo">Фото</option>
                    <option value="video">Видео</option>
                    <option value="animation">GIF</option>
                  </select>
                </Field>
              </div>
            </Card>

            <Card title="Кнопки" subtitle="Inline-кнопки под приветствием">
              <div className="space-y-2">
                {settings.welcome_buttons.map((button, index) => (
                  <div key={index} className="grid gap-2 rounded-xl border border-[var(--border)] p-2 sm:grid-cols-[1fr_1.6fr_auto]">
                    <Input value={button.label} placeholder="Подпись" onChange={(event) => {
                      const next = [...settings.welcome_buttons]
                      next[index] = { ...button, label: event.target.value }
                      setTop('welcome_buttons', next)
                    }} />
                    <Input value={button.url} placeholder="https://…" onChange={(event) => {
                      const next = [...settings.welcome_buttons]
                      next[index] = { ...button, url: event.target.value }
                      setTop('welcome_buttons', next)
                    }} />
                    <Button size="sm" variant="danger" onClick={() => setTop('welcome_buttons', settings.welcome_buttons.filter((_, i) => i !== index))} icon={<Trash2 size={13} />} />
                  </div>
                ))}
                <Button size="sm" onClick={() => setTop('welcome_buttons', [...settings.welcome_buttons, { label: 'Кнопка', url: 'https://' }])}>+ Кнопка</Button>
              </div>
              <div className="mt-3 flex justify-end">
                <Button size="sm" variant="primary" onClick={() => patch.mutate({ welcome_buttons: settings.welcome_buttons })} loading={patch.isPending}>Сохранить кнопки</Button>
              </div>
            </Card>

            <Card title="Соцсети" subtitle="Ссылки на каналы и сообщества">
              <div className="space-y-2">
                {settings.social_links.map((link, index) => (
                  <div key={index} className="grid gap-2 rounded-xl border border-[var(--border)] p-2 sm:grid-cols-[1fr_1fr_1.5fr_auto_auto]">
                    <Input value={link.platform} placeholder="telegram" onChange={(event) => {
                      const next = [...settings.social_links]
                      next[index] = { ...link, platform: event.target.value }
                      setTop('social_links', next)
                    }} />
                    <Input value={link.label} placeholder="Telegram" onChange={(event) => {
                      const next = [...settings.social_links]
                      next[index] = { ...link, label: event.target.value }
                      setTop('social_links', next)
                    }} />
                    <Input value={link.url} placeholder="https://t.me/…" onChange={(event) => {
                      const next = [...settings.social_links]
                      next[index] = { ...link, url: event.target.value }
                      setTop('social_links', next)
                    }} />
                    <Switch checked={link.enabled} onChange={(value) => {
                      const next = [...settings.social_links]
                      next[index] = { ...link, enabled: value }
                      setTop('social_links', next)
                    }} />
                    <Button size="sm" variant="danger" onClick={() => setTop('social_links', settings.social_links.filter((_, i) => i !== index))} icon={<Trash2 size={13} />} />
                  </div>
                ))}
                <Button size="sm" onClick={() => setTop('social_links', [...settings.social_links, { platform: 'telegram', label: 'Telegram', url: 'https://t.me/', icon: 'send', sort_order: settings.social_links.length, enabled: true, clicks: 0 }])}>+ Соцсеть</Button>
              </div>
              <div className="mt-3 flex justify-end">
                <Button size="sm" variant="primary" onClick={() => patch.mutate({ social_links: settings.social_links })} loading={patch.isPending}>Сохранить соцсети</Button>
              </div>
            </Card>
          </div>

          <Card title="Предпросмотр" subtitle="Приблизительно, как увидит участник" className="h-fit">
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--panel-2)] p-4">
              <div
                className="text-sm leading-relaxed [&_a]:text-[var(--accent-2)] [&_a]:underline"
                dangerouslySetInnerHTML={{
                  __html: formatTgHtml(
                    settings.welcome_text
                      .replaceAll('{name}', 'Алексей')
                      .replaceAll('{username}', '@alex')
                      .replaceAll('{chat}', chat.title)
                      .replaceAll('{rank}', '⚡ Активный')
                      .replaceAll('{points}', '240'),
                  ),
                }}
              />
              <div className="mt-3 flex flex-wrap gap-2">
                {settings.welcome_buttons.map((button, index) => (
                  <span key={index} className="rounded-lg border border-[var(--border)] bg-[var(--panel-solid)] px-3 py-1.5 text-xs font-semibold text-[var(--accent-2)]">{button.label || 'Кнопка'}</span>
                ))}
                {settings.social_links.filter((link) => link.enabled).map((link, index) => (
                  <span key={`social-${index}`} className="rounded-lg border border-[var(--border)] bg-[var(--panel-solid)] px-3 py-1.5 text-xs font-semibold text-[var(--accent-2)]">{link.label}</span>
                ))}
              </div>
            </div>
            <div className="mt-3 text-[11px] leading-relaxed text-[var(--muted)]">
              HTML-теги Telegram поддерживаются: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;a href&gt;</code>, <code>&lt;tg-spoiler&gt;</code>.
            </div>
          </Card>
        </div>
      )}

      {tab === 'moderation' && settings && (
        <div className="grid gap-5 xl:grid-cols-2">
          <ConfigCard
            title="Служебные сообщения"
            subtitle="Автоудаление системных событий"
            fields={cleanupFields}
            values={config.service_cleanup}
            onChange={(key, value) => updateConfig('service_cleanup', key, value)}
            onSave={() => patch.mutate({ service_cleanup: config.service_cleanup })}
            saving={patch.isPending}
          />
          <ConfigCard
            title="Ограничения новых участников"
            subtitle="Эвристики Telegram ID и профиля"
            fields={restrictionFields}
            values={config.restrictions}
            onChange={(key, value) => updateConfig('restrictions', key, value)}
            onSave={() => patch.mutate({ restrictions: config.restrictions })}
            saving={patch.isPending}
          />
          <ConfigCard
            title="Капча"
            subtitle="Проверка на человека при входе"
            fields={captchaFields}
            values={config.captcha}
            onChange={(key, value) => updateConfig('captcha', key, value)}
            onSave={() => patch.mutate({ captcha: config.captcha })}
            saving={patch.isPending}
          />
          <ConfigCard
            title="Антифлуд"
            subtitle="Скользящее окно, дубликаты, упоминания"
            fields={antifloodFields}
            values={config.antiflood}
            onChange={(key, value) => updateConfig('antiflood', key, value)}
            onSave={() => patch.mutate({ antiflood: config.antiflood })}
            saving={patch.isPending}
          />
        </div>
      )}

      {tab === 'links' && settings && (
        <div className="grid gap-5 xl:grid-cols-2">
          <ConfigCard
            title="Политика ссылок"
            subtitle="Белый список доменов и действия"
            fields={linkFields}
            values={config.link_policy}
            onChange={(key, value) => updateConfig('link_policy', key, value)}
            onSave={() => patch.mutate({ link_policy: config.link_policy })}
            saving={patch.isPending}
          />
          <Card title="Стоп-слова" subtitle="По одному на строку; re: для регулярных выражений" actions={<Button size="sm" variant="primary" onClick={() => patch.mutate({ stopwords: settings.stopwords })} loading={patch.isPending}>Сохранить</Button>}>
            <Textarea rows={16} value={settings.stopwords.join('\n')} onChange={(event) => setTop('stopwords', event.target.value.split('\n').map((item) => item.trim()).filter(Boolean))} />
          </Card>
        </div>
      )}

      {tab === 'inactivity' && settings && (
        <div className="grid gap-5 xl:grid-cols-2">
          <ConfigCard
            title="Молчуны"
            subtitle="Предупреждение и удаление по неактивности"
            fields={inactivityFields}
            values={config.inactivity}
            onChange={(key, value) => updateConfig('inactivity', key, value)}
            onSave={() => patch.mutate({ inactivity: config.inactivity })}
            saving={patch.isPending}
          />
          <Card title="Неактивные сейчас" subtitle="Предпросмотр без действий">
            {inactiveQuery.isLoading && <Spinner />}
            {inactiveQuery.data && (
              <div className="space-y-2">
                <div className="text-xs text-[var(--muted)]">
                  Порог активности: {inactiveQuery.data.config.active_days} дн.
                </div>
                {inactiveQuery.data.items.slice(0, 12).map((item: any) => (
                  <div key={item.tg_id} className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
                    <div className="text-sm font-semibold">{item.display_name}</div>
                    <div className="text-[11px] text-[var(--muted)]">{item.last_activity_at ? fmtDate(item.last_activity_at) : 'никогда'}</div>
                  </div>
                ))}
                {inactiveQuery.data.items.length === 0 && <Empty title="Все активны" description="Молчунов нет." />}
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === 'members' && (
        <Card title="Участники" subtitle="Управление — в общем разделе" actions={<Link to="/members" className="btn btn-sm">Открыть участников</Link>}>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-4"><div className="stat-value">{fmtNumber(chat.counts.members)}</div><div className="text-xs text-[var(--muted)]">в базе</div></div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-4"><div className="stat-value">{fmtNumber(chat.counts.active)}</div><div className="text-xs text-[var(--muted)]">активных</div></div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-4"><div className="stat-value">{fmtNumber(chat.counts.selected)}</div><div className="text-xs text-[var(--muted)]">выбрано</div></div>
          </div>
        </Card>
      )}
    </div>
  )
}

const cleanupFields: FieldDef[] = [
  { key: 'enabled', label: 'Включить очистку', type: 'bool' },
  { key: 'join', label: 'Вход участников', type: 'bool' },
  { key: 'leave', label: 'Выход участников', type: 'bool' },
  { key: 'title', label: 'Смена названия', type: 'bool' },
  { key: 'photo', label: 'Смена фото', type: 'bool' },
  { key: 'pinned', label: 'Закрепления', type: 'bool' },
  { key: 'videochat', label: 'Видеочаты', type: 'bool' },
  { key: 'migration', label: 'Миграция', type: 'bool' },
  { key: 'bot_message_ttl', label: 'TTL сообщений бота, сек', type: 'int', min: 0, max: 86400 },
]

const restrictionFields: FieldDef[] = [
  { key: 'enabled', label: 'Включить ограничения', type: 'bool' },
  { key: 'require_username', label: 'Требовать username', type: 'bool' },
  { key: 'require_avatar', label: 'Требовать аватар', type: 'bool' },
  { key: 'min_account_score', label: 'Порог Telegram ID', type: 'int', min: 0, hint: 'Аккаунты с ID выше порога считаются новыми. 0 — отключено' },
  { key: 'min_days_in_chat', label: 'Минимум дней в чате', type: 'int', min: 0 },
  { key: 'action', label: 'Действие', type: 'select', options: [{ value: 'warn', label: 'Предупреждение' }, { value: 'mute', label: 'Мут' }, { value: 'kick', label: 'Кик' }] },
  { key: 'mute_minutes', label: 'Мут, минут', type: 'int', min: 1 },
  { key: 'warn_limit', label: 'Лимит варнов', type: 'int', min: 1 },
  { key: 'warn_action', label: 'При лимите', type: 'select', options: [{ value: 'mute', label: 'Мут' }, { value: 'kick', label: 'Кик' }] },
  { key: 'warn_mute_minutes', label: 'Мут при лимите, мин', type: 'int', min: 1 },
  { key: 'exempt_admins', label: 'Исключать админов', type: 'bool' },
  { key: 'exempt_whitelist', label: 'Исключать whitelist', type: 'bool' },
]

const captchaFields: FieldDef[] = [
  { key: 'enabled', label: 'Включить капчу', type: 'bool' },
  { key: 'timeout_seconds', label: 'Таймаут, сек', type: 'int', min: 30, max: 3600 },
  { key: 'attempts', label: 'Попыток', type: 'int', min: 1, max: 10 },
  { key: 'action', label: 'При провале', type: 'select', options: [{ value: 'kick', label: 'Кик' }, { value: 'ban', label: 'Бан' }] },
  { key: 'mode', label: 'Тип', type: 'select', options: [{ value: 'emoji', label: 'Эмодзи' }, { value: 'math', label: 'Математика' }, { value: 'button', label: 'Кнопка «Я не бот»' }] },
  { key: 'restrict_on_join', label: 'Мут до прохождения', type: 'bool' },
]

const antifloodFields: FieldDef[] = [
  { key: 'enabled', label: 'Включить антифлуд', type: 'bool' },
  { key: 'window_seconds', label: 'Окно, сек', type: 'int', min: 2 },
  { key: 'max_messages', label: 'Макс. сообщений', type: 'int', min: 2 },
  { key: 'duplicate_count', label: 'Дубликатов', type: 'int', min: 2 },
  { key: 'duplicate_window_seconds', label: 'Окно дубликатов, сек', type: 'int', min: 10 },
  { key: 'max_mentions', label: 'Макс. упоминаний', type: 'int', min: 1, max: 50 },
  { key: 'mute_minutes', label: 'Мут, минут', type: 'int', min: 1 },
  { key: 'delete', label: 'Удалять сообщение', type: 'bool' },
]

const linkFields: FieldDef[] = [
  { key: 'enabled', label: 'Включить фильтр', type: 'bool' },
  { key: 'action', label: 'Действие', type: 'select', options: [{ value: 'delete', label: 'Удалить' }, { value: 'delete_warn', label: 'Удалить + варн' }, { value: 'delete_mute', label: 'Удалить + мут' }] },
  { key: 'block_invites', label: 'Блокировать инвайты', type: 'bool' },
  { key: 'block_forwarded', label: 'Проверять форварды', type: 'bool' },
  { key: 'mute_minutes', label: 'Мут, минут', type: 'int', min: 1 },
  { key: 'allow_domains', label: 'Разрешённые домены', type: 'list', hint: 'example.com, *.github.com — по одному на строку' },
  { key: 'warn_text', label: 'Текст предупреждения', type: 'text' },
]

const inactivityFields: FieldDef[] = [
  { key: 'enabled', label: 'Включить', type: 'bool' },
  { key: 'active_days', label: 'Активность, дней', type: 'int', min: 1 },
  { key: 'warn_after_days', label: 'Предупредить через, дней', type: 'int', min: 2 },
  { key: 'remove_after_days', label: 'Удалить через, дней', type: 'int', min: 3 },
  { key: 'action', label: 'Действие', type: 'select', options: [{ value: 'kick', label: 'Кик' }, { value: 'ban', label: 'Бан' }] },
  { key: 'dm', label: 'DM-предупреждение', type: 'bool' },
  { key: 'public_warning', label: 'Публичное упоминание', type: 'bool' },
  { key: 'exempt_admins', label: 'Исключать админов', type: 'bool' },
  { key: 'exempt_whitelist', label: 'Исключать whitelist', type: 'bool' },
  { key: 'exempt_ranks', label: 'ID исключаемых рангов', type: 'list' },
]
