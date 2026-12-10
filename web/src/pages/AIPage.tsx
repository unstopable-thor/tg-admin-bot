import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, Bot, FileText, Sparkles, Trash2, Upload, Wand2 } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate, fmtNumber } from '../lib'
import type { Persona } from '../types'
import { Badge, Button, Card, Empty, Field, Input, PageHeader, Select, Spinner, Switch, Textarea, useToast } from '../ui'

export function AIPage() {
  const { t } = useI18n()
  const { chat, chatId } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [config, setConfig] = useState<any>(null)
  const [prompt, setPrompt] = useState('Привет! Кто ты и чем можешь помочь?')
  const [answer, setAnswer] = useState('')
  const [persona, setPersona] = useState({ name: '', system_prompt: '', style: 'friendly', language: 'auto' })

  const aiQuery = useQuery({
    queryKey: ['ai', chatId],
    queryFn: () => api.get<any>(`/chats/${chatId}/ai`),
    enabled: Boolean(chatId),
  })
  const usageQuery = useQuery({
    queryKey: ['ai-usage', chatId],
    queryFn: () => api.get<any>(`/chats/${chatId}/ai/usage`),
    enabled: Boolean(chatId),
  })

  useEffect(() => {
    if (aiQuery.data?.config) setConfig(aiQuery.data.config)
  }, [aiQuery.data])

  const save = useMutation({
    mutationFn: () => api.patch(`/chats/${chatId}/ai`, config),
    onSuccess: () => {
      push('AI-настройки сохранены', 'success')
      queryClient.invalidateQueries({ queryKey: ['ai', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const test = useMutation({
    mutationFn: () => api.post<{ text: string }>(`/chats/${chatId}/ai/test`, { prompt }),
    onSuccess: (data) => setAnswer(data.text),
    onError: (error: any) => push(error?.message || 'AI недоступен', 'error'),
  })
  const createPersona = useMutation({
    mutationFn: () => api.post<Persona>(`/chats/${chatId}/personas`, { ...persona, triggers: {} }),
    onSuccess: () => {
      push('Персона создана', 'success')
      setPersona({ name: '', system_prompt: '', style: 'friendly', language: 'auto' })
      queryClient.invalidateQueries({ queryKey: ['ai', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const deletePersona = useMutation({
    mutationFn: (id: number) => api.del(`/personas/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['ai', chatId] }),
  })
  const uploadDoc = useMutation({
    mutationFn: (file: File) => api.upload<any>(`/chats/${chatId}/ai/documents`, file),
    onSuccess: () => {
      push('Документ загружен, индексация запущена', 'success')
      queryClient.invalidateQueries({ queryKey: ['ai', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка загрузки', 'error'),
  })
  const digest = useMutation({
    mutationFn: () => api.post(`/chats/${chatId}/ai/digest`),
    onSuccess: () => push('Дайджест запущен', 'success'),
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  if (!chatId) return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />
  if (aiQuery.isLoading || !config) return <Spinner />

  const data = aiQuery.data
  return (
    <div>
      <PageHeader
        title={t('ai.title')}
        subtitle={`${chat?.title ?? ''} · DeepSeek`}
        actions={<><Badge tone={data.available ? 'success' : 'warning'}>{data.available ? 'AI готов' : 'нет ключа'}</Badge><Button variant="primary" size="sm" onClick={() => save.mutate()} loading={save.isPending}>Сохранить</Button></>}
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">Запросов всего</div><div className="stat-value">{fmtNumber(usageQuery.data?.total_requests ?? 0)}</div></div>
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">Токенов сегодня</div><div className="stat-value">{fmtNumber(data.usage_today)}</div></div>
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">Лимит/день</div><div className="stat-value">{fmtNumber(config.daily_token_cap)}</div></div>
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">RAG-документов</div><div className="stat-value">{fmtNumber(data.documents.length)}</div></div>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <div className="space-y-5">
          <Card title="Поведение" subtitle="Триггеры и лимиты">
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                {[
                  ['enabled', 'AI включён'],
                  ['auto_reply', 'Автоответы'],
                  ['rag_enabled', 'RAG-память'],
                  ['vision_enabled', 'Vision (изображения)'],
                  ['moderation_enabled', 'AI-модерация'],
                ].map(([key, label]) => (
                  <div key={key} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
                    <Switch
                      checked={Boolean(config[key])}
                      onChange={(value) => setConfig({ ...config, [key]: value })}
                      label={label}
                      disabled={key === 'vision_enabled' && !data.vision_available}
                      hint={key === 'vision_enabled' && !data.vision_available ? 'Vision-модель не настроена' : undefined}
                    />
                  </div>
                ))}

              </div>
              <Field label="Имя для отклика" hint="Бот отвечает, если имя встречается отдельным словом; «работа» и «робот» не считаются">
                <Input
                  value={config.triggers?.name ?? 'бот'}
                  onChange={(event) =>
                    setConfig({
                      ...config,
                      triggers: { ...(config.triggers || {}), name: event.target.value },
                    })
                  }
                />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Контекст, сообщений"><Input type="number" value={config.context_messages} onChange={(event) => setConfig({ ...config, context_messages: Number(event.target.value) })} /></Field>
                <Field label="Max токенов"><Input type="number" value={config.max_tokens} onChange={(event) => setConfig({ ...config, max_tokens: Number(event.target.value) })} /></Field>
                <Field label="Температура"><Input type="number" step={0.1} value={config.temperature} onChange={(event) => setConfig({ ...config, temperature: Number(event.target.value) })} /></Field>
                <Field label="Cooldown, сек"><Input type="number" value={config.cooldown_seconds} onChange={(event) => setConfig({ ...config, cooldown_seconds: Number(event.target.value) })} /></Field>
                <Field label="Дневной лимит токенов"><Input type="number" value={config.daily_token_cap} onChange={(event) => setConfig({ ...config, daily_token_cap: Number(event.target.value) })} /></Field>
                <Field label="Порог ИИ-модерации"><Input type="number" step={0.05} value={config.moderation_threshold} onChange={(event) => setConfig({ ...config, moderation_threshold: Number(event.target.value) })} /></Field>
              </div>
              <Field label="Дополнительные инструкции"><Textarea rows={3} value={config.system_extra} onChange={(event) => setConfig({ ...config, system_extra: event.target.value })} /></Field>
            </div>
          </Card>

          <Card title="Общение с чатом" subtitle="Инициатива, частота и характер">
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
                  <Switch
                    checked={Boolean(config.proactive_enabled)}
                    onChange={(value) => setConfig({ ...config, proactive_enabled: value })}
                    label="Инициативные сообщения"
                  />
                </div>
                <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
                  <Switch
                    checked={Boolean(config.proactive_only_when_active)}
                    onChange={(value) => setConfig({ ...config, proactive_only_when_active: value })}
                    label="Только при активности"
                  />
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Частота инициативы">
                  <Select
                    value={config.proactive_frequency ?? '1h'}
                    onChange={(event) => setConfig({ ...config, proactive_frequency: event.target.value })}
                  >
                    <option value="1h">1 сообщение в час</option>
                    <option value="10h">10 сообщений в час</option>
                    <option value="30h">30 сообщений в час</option>
                    <option value="1min">1 сообщение в минуту</option>
                  </Select>
                </Field>
                <Field label="Окно активности, минут">
                  <Input
                    type="number"
                    min={5}
                    max={240}
                    value={config.proactive_active_window_minutes ?? 30}
                    onChange={(event) =>
                      setConfig({ ...config, proactive_active_window_minutes: Number(event.target.value) })
                    }
                  />
                </Field>
              </div>
              <Field label={`Наглость: ${config.rudeness ?? 0} / 5`} hint="0 — милейший, 5 — самый борзый байкер">
                <input
                  type="range"
                  min={0}
                  max={5}
                  step={1}
                  value={config.rudeness ?? 0}
                  onChange={(event) => setConfig({ ...config, rudeness: Number(event.target.value) })}
                  className="w-full accent-[var(--accent)]"
                />
              </Field>
              <div className="text-[11px] leading-relaxed text-[var(--muted)]">
                Ответы на сообщения боту всегда отправляются вне очереди. Частота ограничивает только самостоятельные сообщения бота.
                {config.proactive_frequency === '1min' && (
                  <div className="mt-1 text-[var(--warning)]">
                    Режим 1 сообщение в минуту — очень высокий темп. Используйте его только в активном чате.
                  </div>
                )}
                {data.proactive?.next_at && <> Следующая инициатива: {fmtDate(data.proactive.next_at)}.</>}
                {data.proactive?.last_error && <div className="mt-1 text-[var(--danger)]">{data.proactive.last_error}</div>}
              </div>
            </div>
          </Card>

          <Card title="Персоны" subtitle="Характер и стиль общения">
            <div className="space-y-2">
              {data.personas.map((item: Persona) => (
                <div key={item.id} className="flex items-start justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                  <div>
                    <div className="flex items-center gap-2 text-sm font-semibold">{item.name} {item.is_default && <Badge tone="accent">default</Badge>}</div>
                    <div className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-[var(--muted)]">{item.system_prompt}</div>
                    <div className="mt-1 text-[10px] text-[var(--muted)]">{item.style} · {item.language} · t={item.temperature}</div>
                  </div>
                  <Button size="sm" variant="danger" onClick={() => deletePersona.mutate(item.id)} icon={<Trash2 size={12} />} />
                </div>
              ))}
            </div>
            <div className="mt-4 space-y-2 rounded-xl border border-[var(--border)] p-3">
              <div className="text-xs font-semibold">Новая персона</div>
              <div className="grid gap-2 sm:grid-cols-2">
                <Input placeholder="Имя" value={persona.name} onChange={(event) => setPersona({ ...persona, name: event.target.value })} />
                <Select value={persona.style} onChange={(event) => setPersona({ ...persona, style: event.target.value })}>
                  <option value="friendly">Дружелюбный</option>
                  <option value="professional">Деловой</option>
                  <option value="sarcastic">Саркастичный</option>
                  <option value="mentor">Наставник</option>
                </Select>
              </div>
              <Textarea rows={3} placeholder="System prompt" value={persona.system_prompt} onChange={(event) => setPersona({ ...persona, system_prompt: event.target.value })} />
              <Button size="sm" onClick={() => createPersona.mutate()} loading={createPersona.isPending} icon={<Bot size={13} />}>Создать</Button>
            </div>
          </Card>
        </div>

        <div className="space-y-5">
          <Card title="Проверка AI" subtitle="Тестовый запрос">
            <div className="space-y-3">
              <Textarea rows={3} value={prompt} onChange={(event) => setPrompt(event.target.value)} />
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" size="sm" onClick={() => test.mutate()} loading={test.isPending} icon={<Sparkles size={14} />}>Спросить</Button>
                <Button size="sm" onClick={() => digest.mutate()} loading={digest.isPending} icon={<Wand2 size={14} />}>Дайджест</Button>
              </div>
              {answer && <div className="pre rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">{answer}</div>}
            </div>
          </Card>

          <Card title="База знаний (RAG)" subtitle="FAQ, документация, правила" actions={<label className="btn btn-sm cursor-pointer"><Upload size={13} /> Загрузить<input type="file" className="hidden" accept=".txt,.md,.pdf,.docx" onChange={(event) => { const file = event.target.files?.[0]; if (file) uploadDoc.mutate(file) }} /></label>}>
            {data.documents.length === 0 ? (
              <Empty title="Документов нет" description="Загрузите PDF, DOCX или TXT — AI будет отвечать по базе знаний." icon={<BookOpen size={20} />} />
            ) : (
              <div className="space-y-2">
                {data.documents.map((doc: any) => (
                  <div key={doc.id} className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-2.5">
                    <div className="flex min-w-0 items-center gap-2">
                      <FileText size={15} className="flex-none text-[var(--muted)]" />
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold">{doc.title}</div>
                        <div className="text-[10px] text-[var(--muted)]">{doc.status} · {doc.chunks} чанков</div>
                      </div>
                    </div>
                    <Badge tone={doc.status === 'ready' ? 'success' : 'warning'}>{doc.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card title="Расход токенов" subtitle="Последние 30 дней">
            {(usageQuery.data?.daily ?? []).length === 0 ? <div className="text-xs text-[var(--muted)]">Пока нет запросов.</div> : (
              <div className="space-y-1">
                {usageQuery.data.daily.slice(0, 10).map((row: any) => (
                  <div key={row.day} className="flex items-center justify-between text-[11px]">
                    <span className="text-[var(--muted)]">{row.day}</span>
                    <span>{fmtNumber(row.tokens_in + row.tokens_out)} токенов · {row.requests} запросов</span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  )
}
