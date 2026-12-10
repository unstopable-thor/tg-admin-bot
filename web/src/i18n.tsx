import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type Lang = 'ru' | 'en'

const dictionaries: Record<Lang, Record<string, string>> = {
  ru: {
    'nav.dashboard': 'Дашборд',
    'nav.chats': 'Чаты',
    'nav.members': 'Участники',
    'nav.tagging': 'Тегалка',
    'nav.posts': 'Автопосты',
    'nav.digests': 'AI-дайджесты',
    'nav.ai': 'AI-центр',
    'nav.gamification': 'Геймификация',
    'nav.analytics': 'Аналитика',
    'nav.invites': 'Инвайты',
    'nav.logs': 'Журнал',
    'nav.system': 'Система',
    'common.save': 'Сохранить',
    'common.saved': 'Сохранено',
    'common.cancel': 'Отмена',
    'common.delete': 'Удалить',
    'common.edit': 'Редактировать',
    'common.create': 'Создать',
    'common.loading': 'Загрузка…',
    'common.error': 'Ошибка',
    'common.retry': 'Повторить',
    'common.search': 'Поиск',
    'common.all': 'Все',
    'common.active': 'Активные',
    'common.inactive': 'Неактивные',
    'common.selected': 'Выбранные',
    'common.enabled': 'Включено',
    'common.disabled': 'Выключено',
    'common.noData': 'Нет данных',
    'common.confirm': 'Подтвердить',
    'common.close': 'Закрыть',
    'common.actions': 'Действия',
    'common.status': 'Статус',
    'common.name': 'Название',
    'common.time': 'Время',
    'common.date': 'Дата',
    'common.points': 'Очки',
    'common.rank': 'Ранг',
    'common.members': 'Участники',
    'common.messages': 'Сообщения',
    'common.today': 'Сегодня',
    'common.week': 'Неделя',
    'common.month': 'Месяц',
    'common.add': 'Добавить',
    'common.remove': 'Удалить',
    'common.apply': 'Применить',
    'common.test': 'Проверить',
    'common.run': 'Запустить',
    'common.refresh': 'Обновить',
    'common.preview': 'Предпросмотр',
    'common.settings': 'Настройки',
    'common.general': 'Общее',
    'common.moderation': 'Модерация',
    'common.welcome': 'Приветствие',
    'common.selectChat': 'Выберите чат',
    'common.selectChatHint': 'Добавьте бота в чат и назначьте администратором.',
    'common.logout': 'Выйти',
    'common.language': 'Язык',
    'common.theme': 'Тема',
    'common.owner': 'Владелец',
    'common.admin': 'Администратор',
    'common.viewer': 'Наблюдатель',
    'common.on': 'Вкл',
    'common.off': 'Выкл',
    'common.forever': 'навсегда',
    'common.minutes': 'минут',
    'common.unknown': 'Неизвестно',
    'login.title': 'Вход в панель',
    'login.subtitle': 'Управление Telegram-чатами: модерация, активность, AI и автопосты.',
    'login.password': 'Пароль',
    'login.login': 'Логин',
    'login.loginHint': 'Для владельца можно оставить пустым',
    'login.loginPlaceholder': 'Введите логин',
    'login.submit': 'Войти',
    'login.telegram': 'Войти через Telegram',
    'login.error': 'Не удалось войти',
    'dashboard.title': 'Дашборд',
    'dashboard.subtitle': 'Здоровье бота, активность и ближайшие публикации.',
    'chats.title': 'Чаты',
    'chats.subtitle': 'Подключённые группы и каналы.',
    'members.title': 'Участники',
    'members.subtitle': 'База участников, ранги, репутация и действия.',
    'tagging.title': 'Тегалка',
    'tagging.subtitle': 'Упоминания всех, активных, неактивных или выбранных.',
    'posts.title': 'Автопосты',
    'posts.subtitle': 'Публикации по расписанию с медиа и кнопками.',
    'ai.title': 'AI-центр',
    'ai.subtitle': 'Персоны, память, база знаний и расход токенов.',
    'gamification.title': 'Геймификация',
    'gamification.subtitle': 'Ранги, достижения, серии, сезоны и награды.',
    'analytics.title': 'Аналитика',
    'analytics.subtitle': 'Активность, топы и молчуны.',
    'invites.title': 'Инвайты',
    'invites.subtitle': 'Добавление участников по username через userbot.',
    'logs.title': 'Журнал',
    'logs.subtitle': 'Аудит действий и модерации.',
    'system.title': 'Система',
    'system.subtitle': 'Здоровье, userbot, доступы и резервные копии.',
  },
  en: {
    'nav.dashboard': 'Dashboard',
    'nav.chats': 'Chats',
    'nav.members': 'Members',
    'nav.tagging': 'Tagging',
    'nav.posts': 'Scheduled posts',
    'nav.digests': 'AI digests',
    'nav.ai': 'AI center',
    'nav.gamification': 'Gamification',
    'nav.analytics': 'Analytics',
    'nav.invites': 'Invites',
    'nav.logs': 'Audit log',
    'nav.system': 'System',
    'common.save': 'Save',
    'common.saved': 'Saved',
    'common.cancel': 'Cancel',
    'common.delete': 'Delete',
    'common.edit': 'Edit',
    'common.create': 'Create',
    'common.loading': 'Loading…',
    'common.error': 'Error',
    'common.retry': 'Retry',
    'common.search': 'Search',
    'common.all': 'All',
    'common.active': 'Active',
    'common.inactive': 'Inactive',
    'common.selected': 'Selected',
    'common.enabled': 'Enabled',
    'common.disabled': 'Disabled',
    'common.noData': 'No data',
    'common.confirm': 'Confirm',
    'common.close': 'Close',
    'common.actions': 'Actions',
    'common.status': 'Status',
    'common.name': 'Name',
    'common.time': 'Time',
    'common.date': 'Date',
    'common.points': 'Points',
    'common.rank': 'Rank',
    'common.members': 'Members',
    'common.messages': 'Messages',
    'common.today': 'Today',
    'common.week': 'Week',
    'common.month': 'Month',
    'common.add': 'Add',
    'common.remove': 'Remove',
    'common.apply': 'Apply',
    'common.test': 'Test',
    'common.run': 'Run',
    'common.refresh': 'Refresh',
    'common.preview': 'Preview',
    'common.settings': 'Settings',
    'common.general': 'General',
    'common.moderation': 'Moderation',
    'common.welcome': 'Welcome',
    'common.selectChat': 'Select a chat',
    'common.selectChatHint': 'Add the bot to a chat and grant admin rights.',
    'common.logout': 'Log out',
    'common.language': 'Language',
    'common.theme': 'Theme',
    'common.owner': 'Owner',
    'common.admin': 'Admin',
    'common.viewer': 'Viewer',
    'common.on': 'On',
    'common.off': 'Off',
    'common.forever': 'forever',
    'common.minutes': 'minutes',
    'common.unknown': 'Unknown',
    'login.title': 'Sign in',
    'login.subtitle': 'Telegram chat management: moderation, activity, AI and scheduled posts.',
    'login.password': 'Password',
    'login.login': 'Login',
    'login.loginHint': 'Owner can leave this blank',
    'login.loginPlaceholder': 'Enter login',
    'login.submit': 'Sign in',
    'login.telegram': 'Sign in with Telegram',
    'login.error': 'Sign in failed',
    'dashboard.title': 'Dashboard',
    'dashboard.subtitle': 'Bot health, activity and upcoming posts.',
    'chats.title': 'Chats',
    'chats.subtitle': 'Connected groups and channels.',
    'members.title': 'Members',
    'members.subtitle': 'Member base, ranks, reputation and actions.',
    'tagging.title': 'Tagging',
    'tagging.subtitle': 'Mention all, active, inactive or selected members.',
    'posts.title': 'Scheduled posts',
    'posts.subtitle': 'Scheduled publications with media and buttons.',
    'ai.title': 'AI center',
    'ai.subtitle': 'Personas, memory, knowledge base and token usage.',
    'gamification.title': 'Gamification',
    'gamification.subtitle': 'Ranks, achievements, streaks, seasons and rewards.',
    'analytics.title': 'Analytics',
    'analytics.subtitle': 'Activity, leaderboards and inactive members.',
    'invites.title': 'Invites',
    'invites.subtitle': 'Add members by username via userbot.',
    'logs.title': 'Audit log',
    'logs.subtitle': 'Audit of actions and moderation.',
    'system.title': 'System',
    'system.subtitle': 'Health, userbot, access and backups.',
  },
}

interface I18nContextValue {
  lang: Lang
  setLang: (lang: Lang) => void
  t: (key: string, vars?: Record<string, string | number>) => string
}

const I18nContext = createContext<I18nContextValue | null>(null)

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => {
    const saved = localStorage.getItem('tgab-lang')
    return saved === 'en' ? 'en' : 'ru'
  })

  useEffect(() => {
    document.documentElement.lang = lang
    localStorage.setItem('tgab-lang', lang)
  }, [lang])

  const setLang = useCallback((value: Lang) => setLangState(value), [])

  const t = useCallback(
    (key: string, vars?: Record<string, string | number>) => {
      let value = dictionaries[lang][key] ?? dictionaries.ru[key] ?? key
      if (vars) {
        for (const [name, replacement] of Object.entries(vars)) {
          value = value.replaceAll(`{${name}}`, String(replacement))
        }
      }
      return value
    },
    [lang],
  )

  const value = useMemo(() => ({ lang, setLang, t }), [lang, setLang, t])
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n() {
  const context = useContext(I18nContext)
  if (!context) throw new Error('useI18n must be used inside I18nProvider')
  return context
}
