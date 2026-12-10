import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Ban, Download, Search, ShieldCheck, Tag, UserMinus, UserPlus, VolumeX } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtNumber, fmtRelative, statusTone } from '../lib'
import type { Member, Rank } from '../types'
import { Badge, Button, Card, Empty, Input, PageHeader, Select, Spinner, useToast } from '../ui'

export function MembersPage() {
  const { t } = useI18n()
  const { chat, chatId } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [activity, setActivity] = useState('')
  const [rankId, setRankId] = useState('')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [bulkAction, setBulkAction] = useState('warn')
  const [reason, setReason] = useState('')
  const [minutes, setMinutes] = useState(60)

  const ranksQuery = useQuery({
    queryKey: ['ranks', chatId],
    queryFn: () => api.get<Rank[]>(`/chats/${chatId}/ranks`),
    enabled: Boolean(chatId),
  })

  const params = useMemo(
    () => api.query({ q, activity, rank_id: rankId, page, limit: 50 }),
    [q, activity, rankId, page],
  )

  const membersQuery = useQuery({
    queryKey: ['members', chatId, q, activity, rankId, page],
    queryFn: () => api.get<{ items: Member[]; total: number; page: number; limit: number }>(`/chats/${chatId}/members${params}`),
    enabled: Boolean(chatId),
  })

  const patchMember = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, any> }) => api.patch(`/members/${id}`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['members', chatId] })
      push('Сохранено', 'success')
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const bulk = useMutation({
    mutationFn: () =>
      api.post(`/chats/${chatId}/members/bulk`, {
        action: bulkAction,
        user_ids: Array.from(selected),
        reason,
        minutes,
      }),
    onSuccess: (data: any) => {
      push(`Выполнено: ${data.done}${data.errors?.length ? `, ошибок: ${data.errors.length}` : ''}`, 'success')
      setSelected(new Set())
      queryClient.invalidateQueries({ queryKey: ['members', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const saveSelection = useMutation({
    mutationFn: () =>
      api.put(`/chats/${chatId}/selection`, {
        user_ids: (membersQuery.data?.items ?? [])
          .filter((member) => selected.has(member.id))
          .map((member) => member.user_id),
      }),
    onSuccess: () => {
      push(`Выбрано ${selected.size} участников для тегалки`, 'success')
      navigate('/tagging')
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const toggle = (id: number) => {
    setSelected((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  if (!chatId) {
    return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />
  }

  const items = membersQuery.data?.items ?? []
  const total = membersQuery.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / 50))

  return (
    <div>
      <PageHeader
        title={t('members.title')}
        subtitle={`${chat?.title ?? ''} · ${fmtNumber(total)} в базе`}
        actions={
          <>
            <a className="btn btn-sm" href={`/api/v1/chats/${chatId}/members/export`}><Download size={14} /> CSV</a>
            <Button size="sm" onClick={() => queryClient.invalidateQueries({ queryKey: ['members', chatId] })}>Обновить</Button>
          </>
        }
      />

      <Card padded={false} className="mb-4">
        <div className="grid gap-3 p-4 md:grid-cols-[1.5fr_1fr_1fr_auto]">
          <div className="relative">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted)]" />
            <Input value={q} onChange={(event) => { setQ(event.target.value); setPage(1) }} placeholder="Поиск по имени или @username" className="pl-9" />
          </div>
          <Select value={activity} onChange={(event) => { setActivity(event.target.value); setPage(1) }}>
            <option value="">Все по активности</option>
            <option value="active">Активные</option>
            <option value="inactive">Неактивные</option>
          </Select>
          <Select value={rankId} onChange={(event) => { setRankId(event.target.value); setPage(1) }}>
            <option value="">Все ранги</option>
            {(ranksQuery.data ?? []).map((rank) => (
              <option key={rank.id} value={rank.id}>{rank.emoji} {rank.name}</option>
            ))}
          </Select>
          <Button onClick={() => { setQ(''); setActivity(''); setRankId(''); setPage(1) }}>Сброс</Button>
        </div>
      </Card>

      {selected.size > 0 && (
        <Card className="mb-4 border-[color-mix(in_srgb,var(--accent)_35%,var(--border))]">
          <div className="flex flex-wrap items-end gap-2">
            <div className="text-sm font-semibold">Выбрано {selected.size}</div>
            <Select value={bulkAction} onChange={(event) => setBulkAction(event.target.value)} className="max-w-[190px]">
              <option value="warn">Предупредить</option>
              <option value="mute">Мут</option>
              <option value="unmute">Снять мут</option>
              <option value="ban">Бан</option>
              <option value="unban">Разбан</option>
              <option value="whitelist">В whitelist</option>
              <option value="unwhitelist">Из whitelist</option>
            </Select>
            <Input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Причина" className="max-w-[240px]" />
            {bulkAction === 'mute' && (
              <Input type="number" min={1} value={minutes} onChange={(event) => setMinutes(Number(event.target.value))} className="max-w-[110px]" />
            )}
            <Button variant="primary" size="sm" onClick={() => bulk.mutate()} loading={bulk.isPending} icon={<ShieldCheck size={14} />}>Применить</Button>
            <Button size="sm" onClick={() => saveSelection.mutate()} loading={saveSelection.isPending} icon={<Tag size={14} />}>В тегалку</Button>
            <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Снять выбор</Button>
          </div>
        </Card>
      )}

      {membersQuery.isLoading ? (
        <Spinner />
      ) : items.length === 0 ? (
        <Card><Empty title="Участники не найдены" description="Измените фильтры или синхронизируйте список через userbot." icon={<UserPlus size={20} />} /></Card>
      ) : (
        <Card padded={false}>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th className="w-8"></th>
                  <th>Участник</th>
                  <th>Ранг</th>
                  <th>Очки</th>
                  <th>Репутация</th>
                  <th>Сообщения</th>
                  <th>Активность</th>
                  <th>Статус</th>
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                {items.map((member) => (
                  <tr key={member.id}>
                    <td>
                      <input type="checkbox" checked={selected.has(member.id)} onChange={() => toggle(member.id)} />
                    </td>
                    <td>
                      <div className="flex items-center gap-2">
                        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--panel-2)] text-xs font-bold">
                          {member.display_name.slice(0, 1).toUpperCase()}
                        </div>
                        <div>
                          <div className="font-semibold">{member.display_name}</div>
                          <div className="text-[10px] text-[var(--muted)]">{member.username ? `@${member.username}` : member.tg_id}</div>
                        </div>
                        {member.is_whitelisted && <Badge tone="accent"><ShieldCheck size={10} /></Badge>}
                      </div>
                    </td>
                    <td>
                      <Select
                        value={member.rank_id ?? ''}
                        onChange={(event) => patchMember.mutate({ id: member.id, body: { rank_id: event.target.value ? Number(event.target.value) : null, manual_rank: true } })}
                        className="py-1.5 text-xs"
                      >
                        <option value="">—</option>
                        {(ranksQuery.data ?? []).map((rank) => (
                          <option key={rank.id} value={rank.id}>{rank.emoji} {rank.name}</option>
                        ))}
                      </Select>
                    </td>
                    <td className="font-semibold">{fmtNumber(member.points)}</td>
                    <td>{fmtNumber(member.reputation)}</td>
                    <td>{fmtNumber(member.messages_count)}</td>
                    <td className="text-[11px] text-[var(--muted)]">{fmtRelative(member.last_activity_at)}</td>
                    <td>
                      <Badge tone={statusTone(member.status)}>{member.status}</Badge>
                    </td>
                    <td>
                      <div className="flex items-center gap-1">
                        <button
                          className="icon-btn h-8 w-8"
                          title="Whitelist"
                          onClick={() => patchMember.mutate({ id: member.id, body: { is_whitelisted: !member.is_whitelisted } })}
                        >
                          <ShieldCheck size={13} />
                        </button>
                        <button
                          className="icon-btn h-8 w-8"
                          title="Мут"
                          onClick={() => {
                            setSelected(new Set([member.id]))
                            setBulkAction('mute')
                          }}
                        >
                          <VolumeX size={13} />
                        </button>
                        <button
                          className="icon-btn h-8 w-8"
                          title="Бан"
                          onClick={() => {
                            setSelected(new Set([member.id]))
                            setBulkAction('ban')
                          }}
                        >
                          <Ban size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] px-4 py-3 text-xs text-[var(--muted)]">
            <span>Страница {page} из {pages} · всего {total}</span>
            <div className="flex gap-2">
              <Button size="sm" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Назад</Button>
              <Button size="sm" disabled={page >= pages} onClick={() => setPage((value) => Math.min(pages, value + 1))}>Вперёд</Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
