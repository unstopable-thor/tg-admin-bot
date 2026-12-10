import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, ScrollText } from 'lucide-react'
import { api } from '../api'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate } from '../lib'
import { Badge, Button, Card, Empty, Input, PageHeader, Spinner } from '../ui'

export function LogsPage() {
  const { t } = useI18n()
  const { chats, chatId } = useChat()
  const [action, setAction] = useState('')
  const [limit, setLimit] = useState(200)

  const auditQuery = useQuery({
    queryKey: ['audit', chatId, action, limit],
    queryFn: () => api.get<any[]>(`/system/audit?limit=${limit}&chat_id=${chatId ?? ''}${action ? `&action=${encodeURIComponent(action)}` : ''}`),
  })

  return (
    <div>
      <PageHeader
        title={t('logs.title')}
        subtitle={t('logs.subtitle')}
        actions={<Button size="sm" onClick={() => auditQuery.refetch()} icon={<RefreshCw size={14} />}>Обновить</Button>}
      />

      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-[1fr_180px_auto]">
          <Input placeholder="Фильтр по action, например post.create" value={action} onChange={(event) => setAction(event.target.value)} />
          <select className="select" value={limit} onChange={(event) => setLimit(Number(event.target.value))}>
            <option value={100}>100 записей</option>
            <option value={200}>200 записей</option>
            <option value={500}>500 записей</option>
          </select>
          <div className="flex items-center text-xs text-[var(--muted)]">
            {chatId ? `Чат: ${chats.find((chat) => chat.id === chatId)?.title}` : 'Все чаты'}
          </div>
        </div>
      </Card>

      {auditQuery.isLoading ? <Spinner /> : (auditQuery.data ?? []).length === 0 ? (
        <Card><Empty title="Записей нет" description="Действия появятся здесь после модерации или изменения настроек." icon={<ScrollText size={20} />} /></Card>
      ) : (
        <Card padded={false}>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Время</th><th>Действие</th><th>Актор</th><th>Объект</th><th>Данные</th></tr></thead>
              <tbody>
                {auditQuery.data?.map((row) => (
                  <tr key={row.id}>
                    <td className="whitespace-nowrap text-[11px] text-[var(--muted)]">{fmtDate(row.created_at)}</td>
                    <td><Badge tone="accent">{row.action}</Badge></td>
                    <td className="text-[11px]">{row.actor_type}{row.actor_id ? ` #${row.actor_id}` : ''}</td>
                    <td className="text-[11px] text-[var(--muted)]">{row.entity_type ? `${row.entity_type} #${row.entity_id}` : '—'}</td>
                    <td className="max-w-[420px] truncate text-[11px] text-[var(--muted)]">{JSON.stringify(row.payload)}</td>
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
