import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarClock, FlaskConical, ImagePlus, Pause, Play, Plus, Send, Trash2 } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate, formatTgHtml, isoToLocalInput, statusTone } from '../lib'
import type { Post } from '../types'
import { Badge, Button, Card, Empty, Field, Input, Modal, PageHeader, Select, Spinner, Textarea, useToast } from '../ui'

const emptyForm = {
  title: '',
  content_html: '',
  media: [] as any[],
  buttons: [] as { label: string; url: string }[],
  disable_preview: false,
  silent: false,
  schedule_kind: 'once' as
    | 'once'
    | 'daily'
    | 'weekly'
    | 'monthly'
    | 'dates'
    | 'interval'
    | 'cron',
  run_at: '',
  run_dates: [] as string[],
  interval_seconds: 3600,
  cron_expr: '0 10 * * *',
  timezone: 'Europe/Moscow',
  target_chat_ids: [] as number[],
  catch_up_minutes: 60,
}

function localDateTimeNow(): string {
  const now = new Date()
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset())
  return now.toISOString().slice(0, 16)
}

function splitLocalDateTime(value: string): { date: string; time: string } {
  const [date = '', time = ''] = (value || '').split('T')
  return { date, time: time.slice(0, 5) || '10:00' }
}

function joinLocalDateTime(date: string, time: string): string {
  return date ? `${date}T${time || '10:00'}` : ''
}

export function PostsPage() {
  const { t } = useI18n()
  const { chats, chat } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Post | null>(null)
  const [form, setForm] = useState<any>(emptyForm)
  const [aiBrief, setAiBrief] = useState('')
  const [aiVariants, setAiVariants] = useState<string[]>([])

  const postsQuery = useQuery({ queryKey: ['posts'], queryFn: () => api.get<Post[]>('/posts') })

  const generatePost = useMutation({
    mutationFn: () =>
      api.post<{ variants: string[] }>(`/chats/${chat?.id}/ai/generate-post`, {
        brief: aiBrief,
        tone: 'дружелюбный',
        length: 'средний',
      }),
    onSuccess: (data) => {
      setAiVariants(data.variants)
      if (data.variants.length === 0) push('AI не вернул варианты', 'error')
    },
    onError: (error: any) => push(error?.message || 'AI недоступен: проверьте ключ и чат', 'error'),
  })

  const openCreate = () => {
    setEditing(null)
    setForm({ ...emptyForm, target_chat_ids: chat ? [chat.id] : [] })
    setAiBrief('')
    setAiVariants([])
    setOpen(true)
  }

  const openEdit = (post: Post) => {
    setEditing(post)
    setForm({
      title: post.title,
      content_html: post.content_html,
      media: post.media || [],
      buttons: (post.buttons || []).flat(),
      disable_preview: post.disable_preview,
      silent: post.silent,
      schedule_kind: post.schedule_kind,
      run_at: isoToLocalInput(post.run_at, post.timezone),
      run_dates: (post.run_dates || []).map((value) => isoToLocalInput(value, post.timezone)),
      interval_seconds: post.interval_seconds || 3600,
      cron_expr: post.cron_expr || '0 10 * * *',
      timezone: post.timezone,
      target_chat_ids: post.targets || [],
      catch_up_minutes: post.catch_up_minutes,
    })
    setAiBrief('')
    setAiVariants([])
    setOpen(true)
  }

  const save = useMutation({
    mutationFn: () => {
      const payload = {
        ...form,
        run_at: form.run_at ? form.run_at : null,
        buttons: form.buttons.length ? [form.buttons] : [],
      }
      return editing ? api.patch<Post>(`/posts/${editing.id}`, payload) : api.post<Post>('/posts', payload)
    },
    onSuccess: () => {
      push(editing ? 'Пост обновлён' : 'Пост создан', 'success')
      setOpen(false)
      queryClient.invalidateQueries({ queryKey: ['posts'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка сохранения', 'error'),
  })

  const action = useMutation({
    mutationFn: ({ id, kind }: { id: number; kind: 'pause' | 'resume' | 'delete' | 'deliver' }) => {
      if (kind === 'delete') return api.del(`/posts/${id}`)
      if (kind === 'deliver') return api.post(`/posts/${id}/deliver`)
      return api.post(`/posts/${id}/${kind}`)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['posts'] })
      push('Готово', 'success')
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const testPost = useMutation({
    mutationFn: ({ id, chatId }: { id: number; chatId: number }) => api.post(`/posts/${id}/test?chat_id=${chatId}`),
    onSuccess: () => push('Тестовый пост отправлен', 'success'),
    onError: (error: any) => push(error?.message || 'Не удалось отправить', 'error'),
  })

  const upload = useMutation({
    mutationFn: (file: File) => api.upload<any>('/posts/upload', file),
    onSuccess: (data) => {
      setForm((current: any) => ({ ...current, media: [...current.media, data] }))
      push('Медиа загружено', 'success')
    },
    onError: (error: any) => push(error?.message || 'Ошибка загрузки', 'error'),
  })

  return (
    <div>
      <PageHeader
        title={t('posts.title')}
        subtitle={t('posts.subtitle')}
        actions={<Button variant="primary" onClick={openCreate} icon={<Plus size={15} />}>Новый пост</Button>}
      />

      {postsQuery.isLoading ? <Spinner /> : (postsQuery.data ?? []).length === 0 ? (
        <Card><Empty title="Постов пока нет" description="Создайте первый автопост с медиа, кнопками и расписанием." action={<Button variant="primary" onClick={openCreate}>Создать пост</Button>} icon={<CalendarClock size={20} />} /></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {postsQuery.data?.map((post) => (
            <Card key={post.id} title={post.title || 'Без названия'} subtitle={`${post.schedule_kind} · ${post.timezone}`} actions={<Badge tone={statusTone(post.status)}>{post.status}</Badge>}>
              <div className="pre line-clamp-3 min-h-[48px] text-[var(--muted)]" dangerouslySetInnerHTML={{ __html: formatTgHtml(post.content_html || '<i>пусто</i>') }} />
              <div className="mt-3 grid grid-cols-2 gap-2 text-[11px] text-[var(--muted)]">
                <div>Следующий: {fmtDate(post.next_run_at)}</div>
                <div>Чатов: {post.targets.length}</div>
                {post.last_error && <div className="col-span-2 text-[var(--danger)]">{post.last_error.slice(0, 120)}</div>}
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5 border-t border-[var(--border)] pt-3">
                <Button size="sm" onClick={() => openEdit(post)}>Изменить</Button>
                {post.status === 'paused' ? (
                  <Button size="sm" onClick={() => action.mutate({ id: post.id, kind: 'resume' })} icon={<Play size={12} />}>Продолжить</Button>
                ) : (
                  <Button size="sm" onClick={() => action.mutate({ id: post.id, kind: 'pause' })} icon={<Pause size={12} />}>Пауза</Button>
                )}
                <Button size="sm" onClick={() => action.mutate({ id: post.id, kind: 'deliver' })} icon={<Send size={12} />}>Отправить</Button>
                <Button
                  size="sm"
                  onClick={() => {
                    const target = post.targets[0]
                    if (!target) {
                      push('У поста нет целевого чата', 'error')
                      return
                    }
                    testPost.mutate({ id: post.id, chatId: target })
                  }}
                  loading={testPost.isPending}
                  icon={<FlaskConical size={12} />}
                >
                  Тест
                </Button>
                <Button size="sm" variant="danger" onClick={() => action.mutate({ id: post.id, kind: 'delete' })} icon={<Trash2 size={12} />} />
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={editing ? 'Редактирование поста' : 'Новый автопост'}
        width={860}
        footer={<><Button onClick={() => setOpen(false)}>Отмена</Button><Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>Сохранить</Button></>}
      >
        <div className="grid gap-4 lg:grid-cols-[1.2fr_0.8fr]">
          <div className="space-y-4">
            <Field label="Название"><Input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} /></Field>
            <Field label="HTML-текст" hint="Поддерживаются b/i/a/code/pre/blockquote/tg-spoiler">
              <Textarea rows={8} value={form.content_html} onChange={(event) => setForm({ ...form, content_html: event.target.value })} />
            </Field>
            <div className="rounded-xl border border-[color-mix(in_srgb,var(--accent)_25%,var(--border))] bg-[color-mix(in_srgb,var(--accent)_5%,transparent)] p-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="text-xs font-bold">AI-генерация поста</div>
                <Badge tone="accent">DeepSeek</Badge>
              </div>
              <Textarea rows={2} value={aiBrief} onChange={(event) => setAiBrief(event.target.value)} placeholder="О чём пост? Например: анонс субботнего созвона с новыми правилами" />
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Button size="sm" variant="primary" onClick={() => generatePost.mutate()} loading={generatePost.isPending} disabled={!chat || !aiBrief.trim()}>Сгенерировать 3 варианта</Button>
                {!chat && <span className="text-[10px] text-[var(--muted)]">Выберите чат</span>}
              </div>
              {aiVariants.length > 0 && (
                <div className="mt-3 space-y-2">
                  {aiVariants.map((variant, index) => {
                    const plain = variant.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 140)
                    return (
                      <button key={index} className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2 text-left text-[11px] leading-relaxed transition hover:border-[var(--accent)]" onClick={() => setForm({ ...form, content_html: variant })}>
                        <span className="font-semibold text-[var(--accent-2)]">Вариант {index + 1}: </span>
                        {plain}…
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <label className="btn btn-sm cursor-pointer">
                <ImagePlus size={14} /> Медиа
                <input
                  type="file"
                  className="hidden"
                  accept=".jpg,.jpeg,.png,.webp,.gif,.mp4,.mov,.pdf,.doc,.docx,.zip"
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    if (file) upload.mutate(file)
                  }}
                />
              </label>
              {upload.isPending && <span className="text-xs text-[var(--muted)]">Загрузка…</span>}
              {form.media.map((item: any, index: number) => (
                <span key={index} className="badge">
                  {item.type} #{index + 1}
                  <button onClick={() => setForm({ ...form, media: form.media.filter((_: any, i: number) => i !== index) })}>×</button>
                </span>
              ))}
            </div>
            <Field label="Кнопки">
              <div className="space-y-2">
                {form.buttons.map((button: any, index: number) => (
                  <div key={index} className="grid grid-cols-[1fr_1.5fr_auto] gap-2">
                    <Input value={button.label} placeholder="Подпись" onChange={(event) => {
                      const next = [...form.buttons]
                      next[index] = { ...button, label: event.target.value }
                      setForm({ ...form, buttons: next })
                    }} />
                    <Input value={button.url} placeholder="https://…" onChange={(event) => {
                      const next = [...form.buttons]
                      next[index] = { ...button, url: event.target.value }
                      setForm({ ...form, buttons: next })
                    }} />
                    <Button size="sm" variant="danger" onClick={() => setForm({ ...form, buttons: form.buttons.filter((_: any, i: number) => i !== index) })} icon={<Trash2 size={12} />} />
                  </div>
                ))}
                <Button size="sm" onClick={() => setForm({ ...form, buttons: [...form.buttons, { label: 'Открыть', url: 'https://' }] })}>+ Кнопка</Button>
              </div>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={form.disable_preview} onChange={(event) => setForm({ ...form, disable_preview: event.target.checked })} /> Без превью ссылок</label>
              <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={form.silent} onChange={(event) => setForm({ ...form, silent: event.target.checked })} /> Без звука</label>
            </div>
          </div>

          <div className="space-y-4">
            <Card title="Расписание" padded>
              <div className="space-y-3">
                <Field label="Тип">
                  <Select
                    value={form.schedule_kind}
                    onChange={(event) => {
                      const kind = event.target.value
                      setForm((current: any) => ({
                        ...current,
                        schedule_kind: kind,
                        run_dates:
                          kind === 'dates' && !(current.run_dates || []).length
                            ? [localDateTimeNow()]
                            : current.run_dates,
                      }))
                    }}
                  >
                    <option value="once">Один раз</option>
                    <option value="daily">Ежедневно</option>
                    <option value="weekly">Еженедельно</option>
                    <option value="monthly">Ежемесячно</option>
                    <option value="dates">Выбранные даты</option>
                    <option value="interval">Интервал</option>
                    <option value="cron">Cron</option>
                  </Select>
                </Field>

                {(form.schedule_kind === 'once' ||
                  form.schedule_kind === 'daily' ||
                  form.schedule_kind === 'weekly' ||
                  form.schedule_kind === 'monthly') && (
                  <Field
                    label="Дата и время первого запуска"
                    hint={
                      form.schedule_kind === 'daily'
                        ? 'Далее каждый день в это же время'
                        : form.schedule_kind === 'weekly'
                          ? 'День недели берётся из выбранной даты'
                          : form.schedule_kind === 'monthly'
                            ? 'День месяца берётся из выбранной даты'
                            : undefined
                    }
                  >
                    <Input
                      type="datetime-local"
                      value={form.run_at}
                      onChange={(event) => setForm({ ...form, run_at: event.target.value })}
                    />
                  </Field>
                )}

                {form.schedule_kind === 'dates' && (
                  <Field label="Даты публикации" hint="Можно выбрать несколько дат; время задаётся у каждой даты">
                    <div className="space-y-2">
                      {(form.run_dates || []).map((value: string, index: number) => {
                        const parts = splitLocalDateTime(value)
                        return (
                          <div key={index} className="grid grid-cols-[1fr_1fr_auto] gap-2">
                            <Input
                              type="date"
                              value={parts.date}
                              onChange={(event) => {
                                const next = [...form.run_dates]
                                next[index] = joinLocalDateTime(event.target.value, parts.time)
                                setForm({ ...form, run_dates: next })
                              }}
                            />
                            <Input
                              type="time"
                              value={parts.time}
                              onChange={(event) => {
                                const next = [...form.run_dates]
                                next[index] = joinLocalDateTime(parts.date, event.target.value)
                                setForm({ ...form, run_dates: next })
                              }}
                            />
                            <Button
                              size="sm"
                              variant="danger"
                              onClick={() =>
                                setForm({
                                  ...form,
                                  run_dates: form.run_dates.filter((_: string, i: number) => i !== index),
                                })
                              }
                              icon={<Trash2 size={12} />}
                            />
                          </div>
                        )
                      })}
                      <Button
                        size="sm"
                        onClick={() => setForm({ ...form, run_dates: [...(form.run_dates || []), localDateTimeNow()] })}
                        icon={<Plus size={13} />}
                      >
                        Добавить дату
                      </Button>
                    </div>
                  </Field>
                )}

                {form.schedule_kind === 'interval' && (
                  <Field label="Интервал, сек">
                    <Input
                      type="number"
                      min={60}
                      value={form.interval_seconds}
                      onChange={(event) => setForm({ ...form, interval_seconds: Number(event.target.value) })}
                    />
                  </Field>
                )}
                {form.schedule_kind === 'cron' && (
                  <Field label="Cron (5 полей)" hint="Например: 0 10 * * * — каждый день в 10:00">
                    <Input value={form.cron_expr} onChange={(event) => setForm({ ...form, cron_expr: event.target.value })} />
                  </Field>
                )}
                <Field label="Часовой пояс">
                  <Input value={form.timezone} onChange={(event) => setForm({ ...form, timezone: event.target.value })} />
                </Field>
              </div>
            </Card>

            <Card title="Чаты" padded>
              <div className="space-y-1">
                {chats.map((item) => (
                  <label key={item.id} className="flex items-center gap-2 rounded-lg px-1 py-1.5 text-xs">
                    <input
                      type="checkbox"
                      checked={form.target_chat_ids.includes(item.id)}
                      onChange={(event) => {
                        const next = event.target.checked
                          ? [...form.target_chat_ids, item.id]
                          : form.target_chat_ids.filter((id: number) => id !== item.id)
                        setForm({ ...form, target_chat_ids: next })
                      }}
                    />
                    {item.title}
                  </label>
                ))}
              </div>
            </Card>

            <Card title="Предпросмотр" padded>
              <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                <div className="text-sm leading-relaxed [&_a]:text-[var(--accent-2)] [&_a]:underline" dangerouslySetInnerHTML={{ __html: formatTgHtml(form.content_html || '<i>Текст поста…</i>') }} />
                {form.buttons.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{form.buttons.map((button: any, index: number) => <span key={index} className="rounded-lg border border-[var(--border)] px-2 py-1 text-[10px] text-[var(--accent-2)]">{button.label}</span>)}</div>}
              </div>
            </Card>
          </div>
        </div>
      </Modal>
    </div>
  )
}
