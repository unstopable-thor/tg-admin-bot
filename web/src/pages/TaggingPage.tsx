import { useState } from 'react'
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { Dice5, Megaphone, RefreshCw, Tag, Users } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtNumber, statusTone } from '../lib'
import type { Job } from '../types'
import { Badge, Button, Card, Empty, Field, PageHeader, ProgressBar, Select, Spinner, Textarea, useToast } from '../ui'

const audiences = [
  { id: 'all', label: 'Все', icon: Users },
  { id: 'active', label: 'Активные', icon: Users },
  { id: 'inactive', label: 'Неактивные', icon: Users },
  { id: 'selected', label: 'Выбранные', icon: Tag },
]

export function TaggingPage() {
  const { t } = useI18n()
  const { chat, chatId } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [audience, setAudience] = useState('active')
  const [text, setText] = useState('')
  const [drawCount, setDrawCount] = useState(1)
  const [drawAudience, setDrawAudience] = useState('active')

  const countQueries = useQueries({
    queries: audiences.map((item) => ({
      queryKey: ['audience-count', chatId, item.id],
      queryFn: () => api.get<{ count: number }>(`/chats/${chatId}/audience-count?audience=${item.id}`),
      enabled: Boolean(chatId),
    })),
  })
  const activeCount = countQueries[audiences.findIndex((item) => item.id === audience)]?.data?.count ?? 0
  const selectionQuery = useQuery({
    queryKey: ['selection', chatId],
    queryFn: () => api.get<{ count: number; items: any[] }>(`/chats/${chatId}/selection`),
    enabled: Boolean(chatId),
  })
  const historyQuery = useQuery({
    queryKey: ['tag-runs', chatId],
    queryFn: () => api.get<Job[]>(`/chats/${chatId}/tag-runs`),
    enabled: Boolean(chatId),
    refetchInterval: (query) =>
      (query.state.data ?? []).some((job) => ['queued', 'running', 'retry'].includes(job.status)) ? 2500 : false,
  })

  const runTag = useMutation({
    mutationFn: () =>
      api.post<{ job_id: number; recipients: number }>(`/chats/${chatId}/tag-runs`, {
        audience,
        text,
        user_ids: [],
      }),
    onSuccess: (data) => {
      push(`Запущено: ${data.recipients} участников`, 'success')
      setText('')
      queryClient.invalidateQueries({ queryKey: ['tag-runs', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка запуска', 'error'),
  })

  const randomize = useMutation({
    mutationFn: () =>
      api.post<any>(`/chats/${chatId}/randomize`, {
        audience: drawAudience,
        count: drawCount,
        exclude_admins: true,
      }),
    onError: (error: any) => push(error?.message || 'Нет кандидатов', 'error'),
  })

  if (!chatId) return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />

  return (
    <div>
      <PageHeader
        title={t('tagging.title')}
        subtitle={`${chat?.title ?? ''} · тег-рассылки и розыгрыши`}
        actions={<Button size="sm" onClick={() => queryClient.invalidateQueries({ queryKey: ['tag-runs', chatId] })} icon={<RefreshCw size={14} />}>Обновить</Button>}
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {audiences.map((item, index) => {
          const count = item.id === 'selected' ? selectionQuery.data?.count ?? 0 : countQueries[index]?.data?.count ?? 0
          return (
            <button
              key={item.id}
              onClick={() => setAudience(item.id)}
              className={`card card-pad text-left transition hover:-translate-y-0.5 ${audience === item.id ? 'border-[color-mix(in_srgb,var(--accent)_55%,var(--border))]' : ''}`}
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-[var(--muted)]">{item.label}</span>
                <item.icon size={16} className="text-[var(--accent-2)]" />
              </div>
              <div className="stat-value mt-1">{fmtNumber(count)}</div>
              <div className="text-[10px] text-[var(--muted)]">кандидатов</div>
            </button>
          )
        })}
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.4fr_0.9fr]">
        <div className="space-y-5">
          <Card title="Тег-рассылка" subtitle="Упоминания батчами с защитой от флуда" actions={<Badge tone="accent"><Megaphone size={11} /> {fmtNumber(activeCount)}</Badge>}>
            <div className="space-y-4">
              <Field label="Аудитория">
                <Select value={audience} onChange={(event) => setAudience(event.target.value)}>
                  {audiences.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </Select>
              </Field>
              <Field label="Текст перед упоминаниями" hint="Можно оставить пустым — будут только упоминания">
                <Textarea value={text} onChange={(event) => setText(event.target.value)} rows={4} placeholder="📣 Внимание, важное объявление!" />
              </Field>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="primary" onClick={() => runTag.mutate()} loading={runTag.isPending} icon={<Megaphone size={15} />}>Запустить</Button>
                <span className="text-xs text-[var(--muted)]">
                  {audience === 'selected' ? 'Используется список выбранных участников' : 'Аудитория считается из базы активности'}
                </span>
              </div>
            </div>
          </Card>

          <Card title="История запусков" subtitle="Статусы и прогресс">
            {historyQuery.isLoading ? <Spinner /> : (historyQuery.data ?? []).length === 0 ? (
              <Empty title="Пока нет запусков" description="Запустите первую тег-рассылку." icon={<Tag size={20} />} />
            ) : (
              <div className="space-y-2">
                {historyQuery.data?.map((job) => (
                  <div key={job.id} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <div className="text-xs font-semibold">Задача #{job.id}</div>
                      <Badge tone={statusTone(job.status)}>{job.status}</Badge>
                    </div>
                    <ProgressBar value={job.progress} total={job.total} />
                    <div className="mt-1 flex justify-between text-[10px] text-[var(--muted)]">
                      <span>{job.progress} / {job.total}</span>
                      <span>{job.error || new Date(job.created_at).toLocaleString('ru-RU')}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-5">
          <Card title="Рандомайзер" subtitle="Честный выбор участников">
            <div className="space-y-4">
              <Field label="Аудитория">
                <Select value={drawAudience} onChange={(event) => setDrawAudience(event.target.value)}>
                  {audiences.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </Select>
              </Field>
              <Field label="Победителей">
                <Select value={drawCount} onChange={(event) => setDrawCount(Number(event.target.value))}>
                  {[1, 2, 3, 5, 10].map((value) => <option key={value} value={value}>{value}</option>)}
                </Select>
              </Field>
              <Button className="w-full" variant="primary" onClick={() => randomize.mutate()} loading={randomize.isPending} icon={<Dice5 size={16} />}>Разыграть</Button>
              {randomize.data && (
                <div className="rounded-xl border border-[color-mix(in_srgb,var(--success)_30%,var(--border))] bg-[color-mix(in_srgb,var(--success)_8%,transparent)] p-3">
                  <div className="mb-1 text-xs font-bold text-[var(--success)]">Победители</div>
                  {randomize.data.winners.map((winner: any, index: number) => (
                    <div key={winner.tg_id} className="text-sm">{index + 1}. {winner.display_name}</div>
                  ))}
                  <div className="mt-2 text-[10px] text-[var(--muted)]">Кандидатов: {randomize.data.candidates}</div>
                </div>
              )}
            </div>
          </Card>

          <Card title="Выбранные" subtitle="Список для тегалки" actions={<Badge>{fmtNumber(selectionQuery.data?.count ?? 0)}</Badge>}>
            {(selectionQuery.data?.items ?? []).length === 0 ? (
              <div className="text-xs leading-relaxed text-[var(--muted)]">
                Отметьте участников в разделе «Участники» или командой /select в чате.
              </div>
            ) : (
              <div className="max-h-64 space-y-1 overflow-auto">
                {selectionQuery.data?.items.map((item: any) => (
                  <div key={item.id} className="flex items-center justify-between rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs">
                    <span>{item.display_name}</span>
                    <span className="text-[var(--muted)]">{item.username ? `@${item.username}` : item.tg_id}</span>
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
