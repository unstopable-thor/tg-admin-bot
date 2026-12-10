import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowRight, Bot, CheckCircle2, Copy, Plus, RefreshCw, Users } from 'lucide-react'
import { useChat } from '../chat'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { fmtDate, fmtNumber } from '../lib'
import { Badge, Button, Card, Empty, Modal, PageHeader, useToast } from '../ui'

export function ChatsPage() {
  const { t } = useI18n()
  const { chats, loading, refresh } = useChat()
  const { flags } = useAuth()
  const { push } = useToast()
  const [help, setHelp] = useState(false)
  const botUsername = flags?.bot_username || ''

  const copy = async (value: string) => {
    await navigator.clipboard.writeText(value)
    push('Скопировано', 'success')
  }

  return (
    <div>
      <PageHeader
        title={t('chats.title')}
        subtitle={t('chats.subtitle')}
        actions={
          <>
            <Button onClick={() => setHelp(true)} icon={<Plus size={15} />}>Добавить бота в чат</Button>
            <Button onClick={refresh} icon={<RefreshCw size={15} />} aria-label="Refresh" />
          </>
        }
      />

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((item) => <div key={item} className="skeleton h-44" />)}
        </div>
      ) : chats.length === 0 ? (
        <Card>
          <Empty
            title="Пока нет подключённых чатов"
            description="Добавьте бота в группу или канал и назначьте его администратором. Он появится здесь автоматически."
            icon={<Bot size={20} />}
            action={<Button variant="primary" onClick={() => setHelp(true)}>Как подключить</Button>}
          />
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {chats.map((chat) => (
            <Link key={chat.id} to={`/chats/${chat.id}`} className="card card-pad group transition hover:-translate-y-0.5 hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]">
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex h-11 w-11 flex-none items-center justify-center rounded-xl bg-gradient-to-br from-[color-mix(in_srgb,var(--accent)_22%,transparent)] to-[color-mix(in_srgb,var(--accent-2)_18%,transparent)] text-lg font-bold">
                    {chat.title.slice(0, 1).toUpperCase()}
                  </div>
                  <div className="min-w-0">
                    <div className="truncate text-sm font-bold">{chat.title}</div>
                    <div className="text-[11px] text-[var(--muted)]">
                      @{chat.username || 'private'} · {chat.type}
                    </div>
                  </div>
                </div>
                {chat.bot_is_admin ? (
                  <Badge tone="success"><CheckCircle2 size={11} /> admin</Badge>
                ) : (
                  <Badge tone="warning"><AlertTriangle size={11} /> rights</Badge>
                )}
              </div>

              <div className="mt-4 grid grid-cols-3 gap-2">
                <MiniStat label="Участники" value={fmtNumber(chat.counts.members)} />
                <MiniStat label="Сегодня" value={fmtNumber(chat.counts.messages_today)} />
                <MiniStat label="Активные" value={fmtNumber(chat.counts.active_today)} />
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 text-[11px] text-[var(--muted)]">
                <span className="inline-flex items-center gap-1"><Users size={12} /> {fmtNumber(chat.counts.active)} активных за 7 дн.</span>
                <span className="inline-flex items-center gap-1 font-semibold text-[var(--accent-2)]">Настроить <ArrowRight size={12} /></span>
              </div>
            </Link>
          ))}
        </div>
      )}

      <Modal open={help} onClose={() => setHelp(false)} title="Как подключить бота" width={640}
        footer={<Button variant="primary" onClick={() => setHelp(false)}>Понятно</Button>}>
        <ol className="space-y-3 text-sm leading-relaxed">
          <li className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
            <b>1. Откройте бота</b> в Telegram и нажмите «Добавить в группу» в меню бота (или добавьте вручную).
          </li>
          <li className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
            <b>2. Выдайте права администратора:</b> удаление сообщений, ограничение участников, приглашения, публикация сообщений.
          </li>
          <li className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
            <b>3. Отключите privacy mode</b> в @BotFather: <code>/setprivacy</code> → выберите бота → Disable. Иначе бот не видит обычные сообщения и не сможет считать активность.
          </li>
          <li className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
            <b>4. Обновите список</b> на этой странице или напишите в чат — бот зарегистрирует его автоматически.
          </li>
        </ol>
        {botUsername && (
          <div className="mt-4 flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
            <code className="flex-1 text-xs">@{botUsername}</code>
            <Button size="sm" onClick={() => copy(`@${botUsername}`)} icon={<Copy size={13} />}>Копировать</Button>
          </div>
        )}
        <div className="mt-4 rounded-xl border border-[color-mix(in_srgb,var(--warning)_30%,var(--border))] bg-[color-mix(in_srgb,var(--warning)_8%,transparent)] p-3 text-xs leading-relaxed text-[var(--warning)]">
          Для автопостов в канале бот должен быть администратором с правом публикации. Для инвайтов и полного списка участников нужен userbot.
        </div>
      </Modal>
    </div>
  )
}

function MiniStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-2 py-1.5 text-center">
      <div className="text-sm font-bold">{value}</div>
      <div className="text-[9px] uppercase tracking-wide text-[var(--muted)]">{label}</div>
    </div>
  )
}
