import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Database, Download, KeyRound, LogIn, Pencil, Plus, RefreshCw, Save, ShieldCheck, Smartphone, Trash2 } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { useChat } from '../chat'
import { useI18n } from '../i18n'
import { fmtDate } from '../lib'
import { Badge, Button, Card, Empty, Field, Input, Modal, PageHeader, Select, Spinner, Textarea, useToast } from '../ui'

type UserForm = {
  id?: number
  login: string
  password: string
  tg_id: string
  display_name: string
  role: 'admin' | 'viewer'
  is_active: boolean
  chat_ids: number[]
}

const emptyUserForm: UserForm = {
  login: '',
  password: '',
  tg_id: '',
  display_name: '',
  role: 'admin',
  is_active: true,
  chat_ids: [],
}

export function SystemPage() {
  const { t } = useI18n()
  const { user } = useAuth()
  const { chats } = useChat()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const isOwner = user?.role === 'owner'
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [blacklist, setBlacklist] = useState('')
  const [userForm, setUserForm] = useState<UserForm | null>(null)
  const [qr, setQr] = useState<any>(null)

  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<any>('/system/health') })
  const userbot = useQuery({ queryKey: ['userbot'], queryFn: () => api.get<any>('/userbot/status') })
  const settingsQuery = useQuery({
    queryKey: ['app-settings'],
    queryFn: () => api.get<any>('/system/settings'),
    enabled: isOwner,
  })
  const usersQuery = useQuery({
    queryKey: ['web-users'],
    queryFn: () => api.get<any[]>('/system/web-users'),
    enabled: isOwner,
  })

  useEffect(() => {
    if (settingsQuery.data?.global_blacklist) setBlacklist(settingsQuery.data.global_blacklist.join('\n'))
  }, [settingsQuery.data])

  const startLogin = useMutation({
    mutationFn: () => api.post(`/userbot/login/start`, { phone }),
    onSuccess: () => {
      push('Код отправлен в Telegram', 'success')
      queryClient.invalidateQueries({ queryKey: ['userbot'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const startQr = useMutation({
    mutationFn: () => api.post<any>(`/userbot/qr/start`),
    onSuccess: (data: any) => {
      setQr(data)
      push('QR создан — отсканируйте в Telegram', 'success')
      queryClient.invalidateQueries({ queryKey: ['userbot-qr'] })
    },
    onError: (error: any) => push(error?.message || 'Не удалось создать QR', 'error'),
  })
  const qrStatus = useQuery({
    queryKey: ['userbot-qr'],
    queryFn: () => api.get<any>('/userbot/qr/status'),
    enabled: Boolean(qr) && !userbot.data?.available,
    refetchInterval: 2000,
  })

  useEffect(() => {
    if (qrStatus.data?.status === 'connected') {
      setQr(null)
      push('Userbot подключён', 'success')
      queryClient.invalidateQueries({ queryKey: ['userbot'] })
      queryClient.invalidateQueries({ queryKey: ['health'] })
    }
    if (qrStatus.data?.status === 'error') {
      setQr(null)
      push(qrStatus.data?.error || 'QR-вход не удался', 'error')
    }
  }, [qrStatus.data?.status, qrStatus.data?.error, push, queryClient, userbot.data?.available])
  const sendCode = useMutation({
    mutationFn: () => api.post(`/userbot/login/code`, { code }),
    onSuccess: (data: any) => {
      push(data.status === 'password_required' ? 'Введите пароль 2FA' : 'Аккаунт подключён', 'success')
      queryClient.invalidateQueries({ queryKey: ['userbot'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const sendPassword = useMutation({
    mutationFn: () => api.post(`/userbot/login/password`, { password }),
    onSuccess: () => {
      push('Аккаунт подключён', 'success')
      queryClient.invalidateQueries({ queryKey: ['userbot'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const logoutUserbot = useMutation({
    mutationFn: () => api.post(`/userbot/logout`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['userbot'] }),
  })
  const saveSettings = useMutation({
    mutationFn: () => api.patch(`/system/settings`, {
      global_blacklist: blacklist.split('\n').map((value) => Number(value.trim())).filter((value) => Number.isFinite(value) && value !== 0),
    }),
    onSuccess: () => {
      push('Настройки сохранены', 'success')
      queryClient.invalidateQueries({ queryKey: ['app-settings'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })
  const saveUser = useMutation({
    mutationFn: () => {
      if (!userForm) throw new Error('Форма не открыта')
      const payload: Record<string, any> = {
        login: userForm.login.trim() || null,
        tg_id: userForm.tg_id.trim() ? Number(userForm.tg_id) : null,
        display_name: userForm.display_name.trim() || 'Администратор',
        role: userForm.role,
        is_active: userForm.is_active,
        chat_ids: userForm.chat_ids,
      }
      if (userForm.password) payload.password = userForm.password
      return userForm.id
        ? api.patch(`/system/web-users/${userForm.id}`, payload)
        : api.post('/system/web-users', payload)
    },
    onSuccess: () => {
      push(userForm?.id ? 'Администратор обновлён' : 'Администратор создан', 'success')
      setUserForm(null)
      queryClient.invalidateQueries({ queryKey: ['web-users'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const toggleUser = useMutation({
    mutationFn: (item: any) =>
      api.patch(`/system/web-users/${item.id}`, { is_active: !item.is_active }),
    onSuccess: () => {
      push('Доступ обновлён', 'success')
      queryClient.invalidateQueries({ queryKey: ['web-users'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const deleteUser = useMutation({
    mutationFn: (id: number) => api.del(`/system/web-users/${id}`),
    onSuccess: () => {
      push('Администратор удалён', 'success')
      queryClient.invalidateQueries({ queryKey: ['web-users'] })
    },
    onError: (error: any) => push(error?.message || 'Ошибка', 'error'),
  })

  const openCreateUser = () => {
    setUserForm({ ...emptyUserForm, chat_ids: chats.map((chat) => chat.id) })
  }

  const openEditUser = (item: any) => {
    if (item.role === 'owner') return
    setUserForm({
      id: item.id,
      login: item.login || '',
      password: '',
      tg_id: item.tg_id ? String(item.tg_id) : '',
      display_name: item.display_name || '',
      role: item.role === 'viewer' ? 'viewer' : 'admin',
      is_active: item.is_active,
      chat_ids: item.chat_ids || [],
    })
  }



  return (
    <div>
      <PageHeader
        title={t('system.title')}
        subtitle={t('system.subtitle')}
        actions={<Button size="sm" onClick={() => { health.refetch(); userbot.refetch() }} icon={<RefreshCw size={14} />}>Обновить</Button>}
      />

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <div className="space-y-5">
          <Card title="Здоровье" subtitle="Сервисы и подключения">
            {health.isLoading ? <Spinner /> : health.data && (
              <div className="grid gap-2 sm:grid-cols-2">
                {[
                  ['Бот', health.data.bot.enabled, health.data.bot.username || 'токен не задан', <Bot size={15} />],
                  ['База данных', health.data.database, 'SQLite/PostgreSQL', <Database size={15} />],
                  ['Userbot', health.data.userbot.available, health.data.userbot.status, <Smartphone size={15} />],
                  ['AI', health.data.ai.available, health.data.ai.model, <KeyRound size={15} />],
                  ['RAG', health.data.rag.enabled, health.data.rag.enabled ? 'включён' : 'выключен', <ShieldCheck size={15} />],
                ].map(([label, ok, text, icon]: any) => (
                  <div key={String(label)} className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5">
                    <span style={{ color: ok ? 'var(--success)' : 'var(--warning)' }}>{icon}</span>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold">{label}</div>
                      <div className="truncate text-[10px] text-[var(--muted)]">{text}</div>
                    </div>
                    <Badge className="ml-auto" tone={ok ? 'success' : 'warning'}>{ok ? 'ok' : 'off'}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {isOwner && (
            <Card title="Userbot" subtitle="Telethon-аккаунт для синхронизации, инвайтов и DM">
              {userbot.data && (
                <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                  <Badge tone={userbot.data.available ? 'success' : 'warning'}>{userbot.data.status}</Badge>
                  <span className="text-[var(--muted)]">{userbot.data.phone || 'номер не сохранён'}</span>
                  {userbot.data.available && <Button size="sm" variant="danger" onClick={() => logoutUserbot.mutate()}>Выйти</Button>}
                </div>
              )}
              {!userbot.data?.available && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3">
                    <div className="mb-2 text-xs font-semibold">Быстрый вход по QR</div>
                    <Button size="sm" onClick={() => startQr.mutate()} loading={startQr.isPending} icon={<Smartphone size={13} />}>Войти по QR</Button>
                    {qr && (
                      <div className="mt-3 flex flex-col items-start gap-2">
                        {(qrStatus.data?.qr_png || qr.qr_png) && (
                          <img src={qrStatus.data?.qr_png || qr.qr_png} alt="Telegram QR" className="h-44 w-44 rounded-lg bg-white p-2" />
                        )}
                        <div className="text-[10px] leading-relaxed text-[var(--muted)]">
                          Telegram → Настройки → Устройства → Подключить устройство → отсканируйте QR. Код обновляется автоматически.
                        </div>
                        {qrStatus.data?.status && <Badge tone="warning">{qrStatus.data.status}</Badge>}
                      </div>
                    )}
                  </div>
                  <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                    <Input value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="+7…" />
                    <Button size="sm" onClick={() => startLogin.mutate()} loading={startLogin.isPending} disabled={!phone}>Код по SMS</Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                    <Input value={code} onChange={(event) => setCode(event.target.value)} placeholder="Код из Telegram" />
                    <Button size="sm" onClick={() => sendCode.mutate()} loading={sendCode.isPending} disabled={!code}>Войти</Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                    <Input type="password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Пароль 2FA (если включён)" />
                    <Button size="sm" onClick={() => sendPassword.mutate()} loading={sendPassword.isPending} disabled={!password} icon={<LogIn size={13} />}>Подтвердить</Button>
                  </div>
                  <div className="text-[10px] leading-relaxed text-[var(--muted)]">
                    Сессия хранится в зашифрованном виде. Используйте отдельный аккаунт и соблюдайте лимиты Telegram.
                  </div>
                </div>
              )}
            </Card>
          )}
        </div>

        <div className="space-y-5">
          {isOwner && (
            <Card title="Глобальные настройки" subtitle="Бан-лист и резервные копии" actions={<Button size="sm" variant="primary" onClick={() => saveSettings.mutate()} loading={saveSettings.isPending} icon={<Save size={13} />}>Сохранить</Button>}>
              <Field label="Глобальный бан-лист" hint="Telegram ID по одному на строку — применяется во всех чатах">
                <Textarea rows={6} value={blacklist} onChange={(event) => setBlacklist(event.target.value)} />
              </Field>
              <div className="mt-3 flex flex-wrap gap-2">
                <a className="btn btn-sm" href="/api/v1/system/backup"><Download size={13} /> Скачать бэкап</a>
              </div>
            </Card>
          )}

          {isOwner && (
            <Card
              title="Доступы в веб"
              subtitle="Владелец и администраторы панели"
              actions={<Button size="sm" variant="primary" onClick={openCreateUser} icon={<Plus size={13} />}>Добавить</Button>}
            >
              {usersQuery.isLoading ? <Spinner /> : (
                <div className="space-y-2">
                  {usersQuery.data?.map((item) => (
                    <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 text-xs">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 font-semibold">
                          {item.display_name}
                          {item.id === user?.id && <Badge tone="accent">вы</Badge>}
                        </div>
                        <div className="mt-0.5 text-[10px] text-[var(--muted)]">
                          {item.login ? `логин: ${item.login}` : 'вход по Telegram'} · {item.tg_id ? `TG ${item.tg_id}` : 'без TG'} · {item.role === 'owner' ? 'все чаты' : `чатов: ${item.chat_ids?.length ?? 0}`}
                        </div>
                        <div className="text-[10px] text-[var(--muted)]">последний вход: {fmtDate(item.last_login_at)}</div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={item.role === 'owner' ? 'accent' : 'default'}>{item.role}</Badge>
                        <Badge tone={item.is_active ? 'success' : 'danger'}>{item.is_active ? 'активен' : 'отключён'}</Badge>
                        {item.role !== 'owner' && (
                          <>
                            <Button size="sm" onClick={() => openEditUser(item)} icon={<Pencil size={12} />} />
                            <Button size="sm" onClick={() => toggleUser.mutate(item)}>{item.is_active ? 'Отключить' : 'Включить'}</Button>
                            {item.id !== user?.id && (
                              <Button size="sm" variant="danger" onClick={() => deleteUser.mutate(item.id)} icon={<Trash2 size={12} />} />
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
              <div className="mt-3 text-[10px] leading-relaxed text-[var(--muted)]">
                Администратор входит по своему логину и паролю. Для Telegram-входа укажите Telegram ID при создании.
              </div>
            </Card>
          )}

          {userForm && (
            <Modal
              open
              onClose={() => setUserForm(null)}
              title={userForm.id ? 'Изменить администратора' : 'Новый администратор'}
              width={620}
              footer={<><Button onClick={() => setUserForm(null)}>Отмена</Button><Button variant="primary" onClick={() => saveUser.mutate()} loading={saveUser.isPending}>Сохранить</Button></>}
            >
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Логин" hint="Латиница, без пробелов">
                    <Input value={userForm.login} onChange={(event) => setUserForm({ ...userForm, login: event.target.value })} placeholder="admin" autoComplete="off" />
                  </Field>
                  <Field label={userForm.id ? 'Новый пароль' : 'Пароль'} hint={userForm.id ? 'Оставьте пустым, чтобы не менять' : 'Минимум 8 символов'}>
                    <Input type="password" value={userForm.password} onChange={(event) => setUserForm({ ...userForm, password: event.target.value })} autoComplete="new-password" />
                  </Field>
                  <Field label="Имя">
                    <Input value={userForm.display_name} onChange={(event) => setUserForm({ ...userForm, display_name: event.target.value })} placeholder="Администратор" />
                  </Field>
                  <Field label="Telegram ID" hint="Необязательно">
                    <Input value={userForm.tg_id} onChange={(event) => setUserForm({ ...userForm, tg_id: event.target.value })} placeholder="123456789" inputMode="numeric" />
                  </Field>
                  <Field label="Роль">
                    <Select value={userForm.role} onChange={(event) => setUserForm({ ...userForm, role: event.target.value as 'admin' | 'viewer' })}>
                      <option value="admin">Администратор</option>
                      <option value="viewer">Наблюдатель</option>
                    </Select>
                  </Field>
                  <label className="flex items-end gap-2 pb-2 text-xs">
                    <input type="checkbox" checked={userForm.is_active} onChange={(event) => setUserForm({ ...userForm, is_active: event.target.checked })} />
                    Доступ активен
                  </label>
                </div>
                <Field label="Доступ к чатам" hint="Администратор увидит только отмеченные чаты">
                  <div className="grid gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--panel-2)] p-3 sm:grid-cols-2">
                    {chats.length === 0 && <span className="text-xs text-[var(--muted)]">Нет подключённых чатов</span>}
                    {chats.map((chat) => (
                      <label key={chat.id} className="flex items-center gap-2 text-xs">
                        <input
                          type="checkbox"
                          checked={userForm.chat_ids.includes(chat.id)}
                          onChange={(event) => setUserForm({
                            ...userForm,
                            chat_ids: event.target.checked
                              ? [...userForm.chat_ids, chat.id]
                              : userForm.chat_ids.filter((id) => id !== chat.id),
                          })}
                        />
                        {chat.title}
                      </label>
                    ))}
                  </div>
                </Field>
                <div className="text-[10px] leading-relaxed text-[var(--muted)]">
                  Если не указать логин и пароль, администратор сможет войти только через Telegram по указанному ID.
                </div>
              </div>
            </Modal>
          )}

          <Card title="Безопасность" subtitle="Что уже включено">
            <ul className="space-y-2 text-xs leading-relaxed text-[var(--muted)]">
              <li>✅ HttpOnly-сессии и CSRF-защита</li>
              <li>✅ Argon2id для резервного пароля</li>
              <li>✅ Проверка Telegram Login Widget по HMAC</li>
              <li>✅ Аудит действий и rate limit</li>
              <li>✅ Санитайз HTML в постах и приветствиях</li>
              <li>✅ Резервное копирование SQLite и медиа</li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  )
}
