import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bike,
  CalendarDays,
  CloudSun,
  Eye,
  Globe2,
  Play,
  Send,
  TrafficCone,
} from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate, formatTgHtml, statusTone } from '../lib'
import type { AiDigest, DigestSettings } from '../types'
import {
  Badge,
  Button,
  Card,
  Empty,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Switch,
  Textarea,
  useToast,
} from '../ui'

const KIND_ICONS = {
  weather: CloudSun,
  traffic: TrafficCone,
  holidays: CalendarDays,
  moto_news: Bike,
  world_news: Globe2,
} as const

const STATUS_LABELS: Record<string, string> = {
  idle: 'не запускался',
  ok: 'отправлен',
  error: 'ошибка',
  skipped: 'пропущен',
  not_configured: 'нет источника',
}

export function DigestsPage() {
  const { t } = useI18n()
  const { chatId, chats } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [items, setItems] = useState<AiDigest[]>([])
  const [preview, setPreview] = useState<{ kind: string; content: string } | null>(null)

  const query = useQuery({
    queryKey: ['digests', chatId],
    queryFn: () => api.get<{ items: AiDigest[] }>(`/chats/${chatId}/digests`),
    enabled: Boolean(chatId),
  })

  useEffect(() => {
    if (query.data?.items) setItems(query.data.items)
  }, [query.data])

  const save = useMutation({
    mutationFn: (item: AiDigest) =>
      api.patch<AiDigest>(`/chats/${chatId}/digests/${item.kind}`, {
        enabled: item.enabled,
        time_local: item.time_local,
        target_chat_id: item.target_chat_id,
        settings: item.settings,
      }),
    onSuccess: (data) => {
      setItems((current) => current.map((item) => (item.kind === data.kind ? data : item)))
      queryClient.invalidateQueries({ queryKey: ['digests', chatId] })
      push('Настройки дайджеста сохранены', 'success')
    },
    onError: (error: any) => push(error?.message || 'Не удалось сохранить', 'error'),
  })

  const test = useMutation({
    mutationFn: ({ item, dryRun }: { item: AiDigest; dryRun: boolean }) =>
      api.post<{ ok: boolean; content?: string; reason?: string; status?: string }>(
        `/chats/${chatId}/digests/${item.kind}/test`,
        { dry_run: dryRun },
      ),
    onSuccess: (data, vars) => {
      if (!data.ok) {
        push(data.reason || 'Не удалось сформировать дайджест', 'error')
        return
      }
      if (vars.dryRun) {
        setPreview({ kind: vars.item.kind, content: data.content || '' })
      } else {
        push('Тестовый пост отправлен', 'success')
        queryClient.invalidateQueries({ queryKey: ['digests', chatId] })
      }
    },
    onError: (error: any) => push(error?.message || 'Ошибка теста', 'error'),
  })

  const update = (kind: string, patch: Partial<AiDigest>) => {
    setItems((current) => current.map((item) => (item.kind === kind ? { ...item, ...patch } : item)))
  }

  const updateSettings = (kind: string, patch: Partial<DigestSettings>) => {
    setItems((current) =>
      current.map((item) =>
        item.kind === kind ? { ...item, settings: { ...item.settings, ...patch } } : item,
      ),
    )
  }

  if (!chatId) {
    return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />
  }
  if (query.isLoading) return <Spinner />
  if (!items.length) {
    return <Empty title="Дайджесты не найдены" description="Обновите страницу или перезапустите бота." />
  }

  return (
    <div>
      <PageHeader
        title="AI-дайджесты"
        subtitle="Пять ежедневных автопостов по МСК. По умолчанию выключены."
        actions={<Badge tone="accent">DeepSeek</Badge>}
      />
      <div className="grid gap-4 xl:grid-cols-2">
        {items.map((item) => {
          const Icon = KIND_ICONS[item.kind] || CloudSun
          const isBusy = test.isPending && test.variables?.item.kind === item.kind
          return (
            <Card key={item.kind} title={item.title} subtitle={`${item.time_local} · ${item.timezone}`}>
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--panel-2)] text-[var(--accent)]">
                    <Icon size={19} />
                  </div>
                  <Switch
                    checked={item.enabled}
                    onChange={(value) => update(item.kind, { enabled: value })}
                    label={item.enabled ? 'Включён' : 'Выключен'}
                  />
                  <Badge tone={statusTone(item.last_status)}>
                    {STATUS_LABELS[item.last_status] || item.last_status}
                  </Badge>
                  {item.last_run_at && (
                    <span className="text-[10px] text-[var(--muted)]">
                      последний: {fmtDate(item.last_run_at)}
                    </span>
                  )}
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Время (МСК)">
                    <Input
                      type="time"
                      value={item.time_local}
                      onChange={(event) => update(item.kind, { time_local: event.target.value })}
                    />
                  </Field>
                  <Field label="Куда отправлять">
                    <Select
                      value={item.target_chat_id ?? ''}
                      onChange={(event) =>
                        update(item.kind, {
                          target_chat_id: event.target.value ? Number(event.target.value) : null,
                        })
                      }
                    >
                      <option value="">Текущий чат</option>
                      {chats.map((chat) => (
                        <option key={chat.id} value={chat.id}>
                          {chat.title}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>

                {item.kind === 'weather' && (
                  <Field label="Города" hint="Через запятую">
                    <Input
                      value={item.settings.cities.join(', ')}
                      onChange={(event) =>
                        updateSettings(item.kind, {
                          cities: event.target.value.split(',').map((value) => value.trim()).filter(Boolean),
                        })
                      }
                    />
                  </Field>
                )}

                {(item.kind === 'moto_news' || item.kind === 'world_news') && (
                  <>
                    <Field label="RSS-источники" hint="По одному URL на строку">
                      <Textarea
                        rows={4}
                        value={item.settings.feeds.join('\n')}
                        onChange={(event) =>
                          updateSettings(item.kind, {
                            feeds: event.target.value.split('\n').map((value) => value.trim()).filter(Boolean),
                          })
                        }
                      />
                    </Field>
                    <Field label="Максимум новостей">
                      <Input
                        type="number"
                        min={1}
                        max={10}
                        value={item.settings.max_items}
                        onChange={(event) =>
                          updateSettings(item.kind, { max_items: Number(event.target.value) })
                        }
                      />
                    </Field>
                  </>
                )}

                <Field label="Дополнительные требования к AI" hint="Необязательно">
                  <Textarea
                    rows={2}
                    value={item.settings.custom_prompt}
                    onChange={(event) =>
                      updateSettings(item.kind, { custom_prompt: event.target.value })
                    }
                  />
                </Field>

                {item.kind === 'traffic' && item.last_status === 'not_configured' && (
                  <div className="rounded-xl border border-[var(--warning)]/30 bg-[var(--warning)]/10 p-3 text-xs">
                    Нужен `YANDEX_TRAFFIC_KEY` в `.env` на VPS.
                  </div>
                )}
                {item.last_error && item.last_status !== 'not_configured' && (
                  <div className="rounded-xl border border-[var(--danger)]/30 bg-[var(--danger)]/10 p-2.5 text-[11px] text-[var(--danger)]">
                    {item.last_error}
                  </div>
                )}

                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => save.mutate(item)}
                    loading={save.isPending && save.variables?.kind === item.kind}
                  >
                    Сохранить
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => test.mutate({ item, dryRun: true })}
                    loading={isBusy}
                    icon={<Eye size={13} />}
                  >
                    Предпросмотр
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => test.mutate({ item, dryRun: false })}
                    loading={isBusy}
                    icon={<Send size={13} />}
                  >
                    Тест-отправка
                  </Button>
                </div>

                {preview?.kind === item.kind && (
                  <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                    <div className="mb-2 flex items-center gap-2 text-[10px] uppercase tracking-wider text-[var(--muted)]">
                      <Play size={12} /> предпросмотр
                    </div>
                    <div
                      className="pre text-xs leading-relaxed"
                      dangerouslySetInnerHTML={{ __html: formatTgHtml(preview.content) }}
                    />
                  </div>
                )}
              </div>
            </Card>
          )
        })}
      </div>
    </div>
  )
}
