import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, RefreshCw, UserPlus } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate, statusTone } from '../lib'
import { Badge, Button, Card, Empty, Field, PageHeader, Spinner, Textarea, useToast } from '../ui'

export function InvitesPage() {
  const { t } = useI18n()
  const { chat, chatId } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [raw, setRaw] = useState('')
  const [jobId, setJobId] = useState<number | null>(null)

  const userbot = useQuery({ queryKey: ['userbot'], queryFn: () => api.get<any>('/userbot/status') })
  const jobs = useQuery({
    queryKey: ['invite-jobs', chatId],
    queryFn: () => api.get<any[]>(`/chats/${chatId}/invite-jobs`),
    enabled: Boolean(chatId),
    refetchInterval: (query) => (query.state.data ?? []).some((job) => ['queued', 'running', 'retry'].includes(job.status)) ? 2500 : false,
  })
  const job = useQuery({
    queryKey: ['invite-job', jobId],
    queryFn: () => api.get<any>(`/invite-jobs/${jobId}`),
    enabled: Boolean(jobId),
    refetchInterval: (query) => (query.state.data?.status && ['queued', 'running', 'retry'].includes(query.state.data.status)) ? 2500 : false,
  })

  const create = useMutation({
    mutationFn: () => api.post<any>(`/chats/${chatId}/invite-jobs`, { usernames: raw.split(/[\s,;]+/).filter(Boolean) }),
    onSuccess: (data) => {
      push(`Задача #${data.job_id}: ${data.count} ников`, 'success')
      setJobId(data.job_id)
      setRaw('')
      queryClient.invalidateQueries({ queryKey: ['invite-jobs', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const retry = useMutation({
    mutationFn: (id: number) => api.post(`/invite-jobs/${id}/retry`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invite-jobs', chatId] })
      if (jobId) queryClient.invalidateQueries({ queryKey: ['invite-job', jobId] })
      push('Повтор запущен', 'success')
    },
  })

  if (!chatId) return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />

  const ready = userbot.data?.available
  return (
    <div>
      <PageHeader
        title={t('invites.title')}
        subtitle={`${chat?.title ?? ''} · добавление по @username`}
        actions={<Badge tone={ready ? 'success' : 'warning'}><UserPlus size={11} /> userbot {ready ? 'online' : 'offline'}</Badge>}
      />

      {!userbot.data?.telethon_installed && (
        <Card className="mb-4 border-[color-mix(in_srgb,var(--danger)_35%,var(--border))]">
          <div className="text-sm text-[var(--danger)]">Telethon не установлен. Установите зависимости и перезапустите.</div>
        </Card>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <Card title="Новый список" subtitle="@username, t.me-ссылки или ID — по одному в строке">
          <Field label="Ники">
            <Textarea rows={8} value={raw} onChange={(event) => setRaw(event.target.value)} placeholder={'@username1\nusername2\nhttps://t.me/username3'} />
          </Field>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button variant="primary" onClick={() => create.mutate()} loading={create.isPending} disabled={!ready || !raw.trim()} icon={<UserPlus size={15} />}>Запустить инвайты</Button>
            <span className="text-xs text-[var(--muted)]">Лимит: {userbot.data?.status === 'connected' ? 'аккаунт подключён' : 'подключите userbot в разделе «Система»'}</span>
          </div>
          <div className="mt-4 flex items-start gap-2 rounded-xl border border-[color-mix(in_srgb,var(--warning)_30%,var(--border))] bg-[color-mix(in_srgb,var(--warning)_8%,transparent)] p-3 text-[11px] leading-relaxed text-[var(--warning)]">
            <AlertTriangle size={15} className="mt-0.5 flex-none" />
            Telegram ограничивает массовые приглашения. Используйте отдельный аккаунт, соблюдайте лимиты и учитывайте риск ограничений.
          </div>
        </Card>

        <Card title="История задач" subtitle="Последние запуски">
          {jobs.isLoading ? <Spinner /> : (jobs.data ?? []).length === 0 ? <Empty title="Запусков не было" /> : (
            <div className="space-y-2">
              {jobs.data?.map((item) => (
                <button key={item.id} className="w-full rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-2.5 text-left" onClick={() => setJobId(item.id)}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold">#{item.id} · {item.total} ников</span>
                    <Badge tone={statusTone(item.status)}>{item.status}</Badge>
                  </div>
                  <div className="mt-1 text-[10px] text-[var(--muted)]">{fmtDate(item.created_at)} · {item.progress}/{item.total}</div>
                </button>
              ))}
            </div>
          )}
        </Card>
      </div>

      {job.data && (
        <Card className="mt-5" title={`Задача #${job.data.id}`} subtitle={job.data.error || 'Статусы по никам'} actions={<Button size="sm" onClick={() => retry.mutate(job.data.id)} icon={<RefreshCw size={13} />}>Повторить ошибки</Button>}>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Username</th><th>ID</th><th>Статус</th><th>Ошибка</th></tr></thead>
              <tbody>
                {job.data.targets.map((target: any) => (
                  <tr key={target.id}>
                    <td>@{target.username}</td>
                    <td>{target.tg_user_id ?? '—'}</td>
                    <td><Badge tone={statusTone(target.status)}>{target.status}</Badge></td>
                    <td className="text-[11px] text-[var(--muted)]">{target.error || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  )
}
