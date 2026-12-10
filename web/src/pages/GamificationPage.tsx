import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Award, Crown, Gift, RefreshCw, Save, Trash2, Trophy } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate, fmtNumber } from '../lib'
import { Badge, Button, Card, Empty, Field, Input, PageHeader, Spinner, Switch, useToast } from '../ui'

export function GamificationPage() {
  const { t } = useI18n()
  const { chat, chatId } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [config, setConfig] = useState<any>(null)
  const [ranks, setRanks] = useState<any[]>([])
  const [season, setSeason] = useState({ name: 'Сезон', starts_at: '', ends_at: '' })
  const [rewardForm, setRewardForm] = useState({ title: '', description: '', cost_points: 100, kind: 'title' })

  const gameQuery = useQuery({
    queryKey: ['gamification', chatId],
    queryFn: () => api.get<any>(`/chats/${chatId}/gamification`),
    enabled: Boolean(chatId),
  })
  const leaderboard = useQuery({
    queryKey: ['leaderboard', chatId],
    queryFn: () => api.get<any>(`/chats/${chatId}/leaderboard?period=all`),
    enabled: Boolean(chatId),
  })
  const redemptions = useQuery({
    queryKey: ['redemptions', chatId],
    queryFn: () => api.get<any[]>(`/chats/${chatId}/redemptions`),
    enabled: Boolean(chatId),
  })

  useEffect(() => {
    const payload = gameQuery.data as any
    if (payload?.config) setConfig(payload.config)
    if (payload?.ranks) setRanks(payload.ranks)
  }, [gameQuery.data])

  const saveConfig = useMutation({
    mutationFn: () => api.patch(`/chats/${chatId}/gamification`, config),
    onSuccess: () => {
      push('Настройки сохранены', 'success')
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const saveRank = useMutation({
    mutationFn: (rank: any) => api.patch(`/ranks/${rank.id}`, rank),
    onSuccess: () => {
      push('Ранг сохранён', 'success')
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const recalc = useMutation({
    mutationFn: () => api.post(`/chats/${chatId}/ranks/recalculate`),
    onSuccess: (data: any) => {
      push(`Пересчитано, изменено: ${data.changed}`, 'success')
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
  })
  const createSeason = useMutation({
    mutationFn: () => api.post(`/chats/${chatId}/seasons`, { ...season, rewards: {} }),
    onSuccess: () => {
      push('Сезон создан', 'success')
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const closeSeason = useMutation({
    mutationFn: (id: number) => api.post(`/seasons/${id}/close`),
    onSuccess: () => {
      push('Сезон закрыт', 'success')
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
  })
  const processRedemption = useMutation({
    mutationFn: ({ id, approved }: { id: number; approved: boolean }) => api.post(`/redemptions/${id}`, { approved }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['redemptions', chatId] })
      push('Заявка обработана', 'success')
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const createReward = useMutation({
    mutationFn: () =>
      api.post(`/chats/${chatId}/rewards`, {
        ...rewardForm,
        payload: { title: rewardForm.title },
        is_active: true,
      }),
    onSuccess: () => {
      push('Награда добавлена', 'success')
      setRewardForm({ title: '', description: '', cost_points: 100, kind: 'title' })
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const deleteReward = useMutation({
    mutationFn: (id: number) => api.del(`/rewards/${id}`),
    onSuccess: () => {
      push('Награда удалена', 'success')
      queryClient.invalidateQueries({ queryKey: ['gamification', chatId] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  if (!chatId) return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />
  if (gameQuery.isLoading || !config) return <Spinner />

  const data = gameQuery.data
  return (
    <div>
      <PageHeader
        title={t('gamification.title')}
        subtitle={`${chat?.title ?? ''} · очки, ранги и награды`}
        actions={
          <>
            <Button size="sm" onClick={() => recalc.mutate()} icon={<RefreshCw size={13} />}>Пересчитать</Button>
            <Button size="sm" variant="primary" onClick={() => saveConfig.mutate()} loading={saveConfig.isPending} icon={<Save size={13} />}>Сохранить</Button>
          </>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Рангов" value={ranks.length} icon={<Trophy size={16} />} />
        <Stat label="Достижений" value={data.achievements.length} icon={<Award size={16} />} />
        <Stat label="Наград" value={data.rewards.length} icon={<Gift size={16} />} />
        <Stat label="Сезонов" value={data.seasons.length} icon={<Crown size={16} />} />
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Параметры" subtitle="Очки и удержание">
          <div className="grid gap-3 sm:grid-cols-2">
            {[
              ['enabled', 'Включить геймификацию'],
              ['rank_up_announce', 'Анонс повышения'],
              ['reputation_enabled', 'Репутация'],
              ['streak_bonus', 'Бонус за серии'],
              ['shop_enabled', 'Магазин наград'],
            ].map(([key, label]) => (
              <div key={key} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
                <Switch checked={Boolean(config[key])} onChange={(value) => setConfig({ ...config, [key]: value })} label={label} />
              </div>
            ))}
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Field label="Очков за сообщение"><Input type="number" value={config.points_per_message} onChange={(event) => setConfig({ ...config, points_per_message: Number(event.target.value) })} /></Field>
            <Field label="Кулдаун, сек"><Input type="number" value={config.cooldown_seconds} onChange={(event) => setConfig({ ...config, cooldown_seconds: Number(event.target.value) })} /></Field>
            <Field label="Дневной кап"><Input type="number" value={config.daily_cap} onChange={(event) => setConfig({ ...config, daily_cap: Number(event.target.value) })} /></Field>
            <Field label="Лимит репутации/день"><Input type="number" value={config.rep_daily_limit} onChange={(event) => setConfig({ ...config, rep_daily_limit: Number(event.target.value) })} /></Field>
          </div>
        </Card>

        <Card title="Лидерборд" subtitle="По очкам за всё время">
          {leaderboard.isLoading ? <Spinner /> : (
            <div className="space-y-1.5">
              {(leaderboard.data?.items ?? []).slice(0, 12).map((item: any, index: number) => (
                <div key={item.tg_id} className="flex items-center justify-between rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs">
                  <span className="flex items-center gap-2"><span className="w-5 text-[var(--muted)]">{index + 1}</span>{item.display_name}</span>
                  <span className="font-semibold">{fmtNumber(item.score)}</span>
                </div>
              ))}
              {(leaderboard.data?.items ?? []).length === 0 && <Empty title="Пока пусто" />}
            </div>
          )}
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card title="Ранги" subtitle="Порог очков и права">
          <div className="space-y-2">
            {ranks.map((rank: any) => (
              <div key={rank.id} className="grid grid-cols-[60px_1fr_110px_90px] items-center gap-2 rounded-xl border border-[var(--border)] p-2">
                <Input value={rank.emoji} onChange={(event) => updateRank(setRanks, ranks, rank.id, { emoji: event.target.value })} />
                <Input value={rank.name} onChange={(event) => updateRank(setRanks, ranks, rank.id, { name: event.target.value })} />
                <Input type="number" value={rank.min_points} onChange={(event) => updateRank(setRanks, ranks, rank.id, { min_points: Number(event.target.value) })} />
                <Button size="sm" onClick={() => saveRank.mutate(rank)}>Сохранить</Button>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Сезоны" subtitle="Соревнование по очкам">
          <div className="space-y-2">
            {data.seasons.map((item: any) => (
              <div key={item.id} className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-2.5 text-xs">
                <div>
                  <div className="font-semibold">{item.name}</div>
                  <div className="text-[10px] text-[var(--muted)]">{fmtDate(item.starts_at, false)} — {fmtDate(item.ends_at, false)}</div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={item.status === 'active' ? 'success' : 'default'}>{item.status}</Badge>
                  {item.status === 'active' && <Button size="sm" onClick={() => closeSeason.mutate(item.id)}>Закрыть</Button>}
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            <Field label="Название"><Input value={season.name} onChange={(event) => setSeason({ ...season, name: event.target.value })} /></Field>
            <div />
            <Field label="Начало"><Input type="datetime-local" value={season.starts_at} onChange={(event) => setSeason({ ...season, starts_at: event.target.value })} /></Field>
            <Field label="Окончание"><Input type="datetime-local" value={season.ends_at} onChange={(event) => setSeason({ ...season, ends_at: event.target.value })} /></Field>
          </div>
          <Button className="mt-3" size="sm" onClick={() => createSeason.mutate()} loading={createSeason.isPending}>Создать сезон</Button>
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
        <Card title="Достижения" subtitle="Автоматическая выдача">
          <div className="grid gap-2 sm:grid-cols-2">
            {data.achievements.map((item: any) => (
              <div key={item.id} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-2.5">
                <div className="text-sm font-semibold">{item.icon} {item.name}</div>
                <div className="text-[10px] leading-relaxed text-[var(--muted)]">{item.description}</div>
                <div className="mt-1 text-[10px] text-[var(--accent-2)]">+{item.points_reward} очков</div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Заявки на награды" subtitle="Магазин">
          {redemptions.isLoading ? <Spinner /> : (redemptions.data ?? []).length === 0 ? <Empty title="Заявок нет" icon={<Gift size={20} />} /> : (
            <div className="space-y-2">
              {redemptions.data?.map((item) => (
                <div key={item.id} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-2.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{item.reward}</span>
                    <Badge tone={item.status === 'pending' ? 'warning' : item.status === 'fulfilled' ? 'success' : 'danger'}>{item.status}</Badge>
                  </div>
                  <div className="mt-1 text-[10px] text-[var(--muted)]">{item.user} · {item.points} очков</div>
                  {item.status === 'pending' && (
                    <div className="mt-2 flex gap-2">
                      <Button size="sm" variant="primary" onClick={() => processRedemption.mutate({ id: item.id, approved: true })}>Выдать</Button>
                      <Button size="sm" variant="danger" onClick={() => processRedemption.mutate({ id: item.id, approved: false })}>Отклонить</Button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card className="mt-5" title="Магазин наград" subtitle="Каталог для покупки за очки">
        <div className="grid gap-5 lg:grid-cols-[1fr_1fr]">
          <div className="space-y-2">
            {data.rewards.length === 0 && <Empty title="Каталог пуст" description="Добавьте первую награду справа." />}
            {data.rewards.map((item: any) => (
              <div key={item.id} className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                <div className="min-w-0">
                  <div className="text-sm font-semibold">{item.title}</div>
                  <div className="text-[10px] text-[var(--muted)]">{item.kind} · {item.cost_points} очков{item.stock != null ? ` · остаток ${item.stock}` : ''}</div>
                </div>
                <Button size="sm" variant="danger" onClick={() => deleteReward.mutate(item.id)} icon={<Trash2 size={12} />} />
              </div>
            ))}
          </div>
          <div className="rounded-xl border border-[var(--border)] p-3">
            <div className="mb-3 text-xs font-bold">Новая награда</div>
            <div className="grid gap-2 sm:grid-cols-2">
              <Input placeholder="Название" value={rewardForm.title} onChange={(event) => setRewardForm({ ...rewardForm, title: event.target.value })} />
              <Input type="number" min={1} value={rewardForm.cost_points} onChange={(event) => setRewardForm({ ...rewardForm, cost_points: Number(event.target.value) })} />
              <select className="select" value={rewardForm.kind} onChange={(event) => setRewardForm({ ...rewardForm, kind: event.target.value })}>
                <option value="title">Титул</option>
                <option value="rank">Ранг</option>
                <option value="persona">AI-персона</option>
                <option value="privilege">Привилегия</option>
              </select>
              <Input placeholder="Описание" value={rewardForm.description} onChange={(event) => setRewardForm({ ...rewardForm, description: event.target.value })} />
            </div>
            <Button className="mt-3" size="sm" variant="primary" onClick={() => createReward.mutate()} loading={createReward.isPending} disabled={!rewardForm.title.trim()}>Добавить награду</Button>
          </div>
        </div>
      </Card>
    </div>
  )
}

function updateRank(setRanks: (value: any[]) => void, ranks: any[], id: number, patch: Record<string, any>) {
  setRanks(ranks.map((item) => (item.id === id ? { ...item, ...patch } : item)))
}

function Stat({ label, value, icon }: { label: string; value: number; icon: any }) {
  return (
    <div className="card card-pad">
      <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-[var(--muted)]"><span>{label}</span><span className="text-[var(--accent-2)]">{icon}</span></div>
      <div className="stat-value mt-1">{value}</div>
    </div>
  )
}
