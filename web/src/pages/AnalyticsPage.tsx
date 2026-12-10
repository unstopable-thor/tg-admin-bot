import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, Download, Flame, UserMinus } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { ActivityChart, Heatmap } from '../charts'
import { fmtNumber, fmtRelative } from '../lib'
import { Badge, Button, Card, Empty, PageHeader, Select, Spinner } from '../ui'

export function AnalyticsPage() {
  const { t } = useI18n()
  const { chat, chatId } = useChat()
  const [days, setDays] = useState(30)
  const [period, setPeriod] = useState('week')

  const analytics = useQuery({
    queryKey: ['analytics', chatId, days],
    queryFn: () => api.get<any>(`/chats/${chatId}/analytics?days=${days}`),
    enabled: Boolean(chatId),
  })
  const top = useQuery({
    queryKey: ['top', chatId, period],
    queryFn: () => api.get<any>(`/chats/${chatId}/top?period=${period}&limit=20`),
    enabled: Boolean(chatId),
  })
  const inactive = useQuery({
    queryKey: ['inactive', chatId],
    queryFn: () => api.get<any>(`/chats/${chatId}/inactive`),
    enabled: Boolean(chatId),
  })

  if (!chatId) return <Empty title={t('common.selectChat')} description={t('common.selectChatHint')} />

  return (
    <div>
      <PageHeader
        title={t('analytics.title')}
        subtitle={`${chat?.title ?? ''} · активность и вовлечённость`}
        actions={
          <>
            <Select value={days} onChange={(event) => setDays(Number(event.target.value))} className="max-w-[130px]">
              <option value={7}>7 дней</option>
              <option value={30}>30 дней</option>
              <option value={90}>90 дней</option>
            </Select>
            <a className="btn btn-sm" href={`/api/v1/chats/${chatId}/members/export`}><Download size={13} /> CSV</a>
          </>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-3">
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">Сообщений</div><div className="stat-value">{fmtNumber(analytics.data?.totals?.messages ?? 0)}</div></div>
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">Активных</div><div className="stat-value">{fmtNumber(analytics.data?.totals?.active_users ?? 0)}</div></div>
        <div className="card card-pad"><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">Молчунов</div><div className="stat-value text-[var(--warning)]">{fmtNumber(inactive.data?.items?.length ?? 0)}</div></div>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Card title="Динамика" subtitle={`За ${days} дней`} actions={<BarChart3 size={16} className="text-[var(--muted)]" />}>
          {analytics.isLoading ? <Spinner /> : <ActivityChart data={analytics.data?.series ?? []} />}
        </Card>
        <Card title="Топ участников" subtitle="По выбранному периоду" actions={
          <Select value={period} onChange={(event) => setPeriod(event.target.value)} className="max-w-[130px] py-1.5 text-xs">
            <option value="day">День</option>
            <option value="week">Неделя</option>
            <option value="month">Месяц</option>
            <option value="all">Всё время</option>
          </Select>
        }>
          {top.isLoading ? <Spinner /> : (
            <div className="space-y-1.5">
              {(top.data?.items ?? []).map((item: any, index: number) => (
                <div key={item.tg_id} className="flex items-center justify-between rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs">
                  <span className="flex items-center gap-2"><span className={`w-5 font-bold ${index < 3 ? 'text-[var(--accent-2)]' : 'text-[var(--muted)]'}`}>{index + 1}</span>{item.display_name}</span>
                  <span className="font-semibold">{fmtNumber(item.score)}</span>
                </div>
              ))}
              {(top.data?.items ?? []).length === 0 && <Empty title="Нет данных" />}
            </div>
          )}
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
        <Card title="Тепловая карта" subtitle="День недели × час">
          {analytics.isLoading ? <Spinner /> : <Heatmap data={analytics.data?.heatmap ?? []} />}
        </Card>
        <Card title="Неактивные" subtitle={`Без активности > ${inactive.data?.config?.active_days ?? 7} дн.`} actions={<Badge tone="warning"><UserMinus size={11} /> {fmtNumber(inactive.data?.items?.length ?? 0)}</Badge>}>
          {inactive.isLoading ? <Spinner /> : (inactive.data?.items ?? []).length === 0 ? <Empty title="Молчунов нет" icon={<Flame size={20} />} /> : (
            <div className="max-h-[280px] space-y-1 overflow-auto">
              {inactive.data?.items.map((item: any) => (
                <div key={item.tg_id} className="flex items-center justify-between rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs">
                  <span>{item.display_name}</span>
                  <span className="text-[10px] text-[var(--muted)]">{fmtRelative(item.last_activity_at)}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
