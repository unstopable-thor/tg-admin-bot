export type Role = 'owner' | 'admin' | 'viewer'

export interface User {
  id: number
  tg_id: number | null
  login?: string | null
  username: string | null
  display_name: string
  role: Role
}

export interface Flags {
  password_login: boolean
  telegram_login: boolean
  bot_username: string
}

export interface ChatCounts {
  members: number
  active: number
  messages_today: number
  active_today: number
  selected: number
  scheduled_posts: number
}

export interface Chat {
  id: number
  tg_id: number
  type: string
  title: string
  username: string | null
  is_active: boolean
  member_count: number
  bot_is_admin: boolean
  bot_rights: Record<string, boolean>
  last_synced_at: string | null
  created_at: string
  locale?: string
  timezone?: string
  counts: ChatCounts
  settings?: ChatSettings
}

export interface ChatSettings {
  chat_id: number
  locale: string
  timezone: string
  settings_version: number
  welcome_enabled: boolean
  welcome_text: string
  welcome_buttons: { label: string; url: string }[]
  welcome_media_type: string | null
  welcome_media_file_id: string | null
  welcome_auto_delete_seconds: number
  social_links: SocialLink[]
  stopwords: string[]
  service_cleanup: Record<string, any>
  restrictions: Record<string, any>
  captcha: Record<string, any>
  antiflood: Record<string, any>
  link_policy: Record<string, any>
  inactivity: Record<string, any>
  tagging: Record<string, any>
  ai: Record<string, any>
  gamification: Record<string, any>
}

export interface SocialLink {
  platform: string
  label: string
  url: string
  icon: string
  sort_order: number
  enabled: boolean
  clicks: number
}

export interface Member {
  id: number
  user_id: number
  tg_id: number
  username: string | null
  display_name: string
  status: string
  rank_id: number | null
  rank: string | null
  points: number
  reputation: number
  messages_count: number
  warnings_count: number
  custom_title: string | null
  last_activity_at: string | null
  joined_at: string | null
  is_whitelisted: boolean
  is_trusted: boolean
  manual_rank: boolean
}

export interface ActivityPoint {
  date: string
  messages: number
}

export interface HeatPoint {
  weekday: number
  hour: number
  messages: number
}

export interface Post {
  id: number
  title: string
  content_html: string
  media: any[]
  buttons: any[]
  disable_preview: boolean
  silent: boolean
  schedule_kind: 'once' | 'daily' | 'weekly' | 'monthly' | 'dates' | 'interval' | 'cron'
  run_at: string | null
  run_dates: string[]
  interval_seconds: number | null
  cron_expr: string | null
  timezone: string
  next_run_at: string | null
  status: string
  catch_up_minutes: number
  last_error: string | null
  is_active: boolean
  targets: number[]
  created_at: string
  updated_at: string
  deliveries?: any[]
}

export interface Rank {
  id: number
  name: string
  emoji: string
  min_points: number
  sort_order: number
  permissions: Record<string, boolean>
  members?: number
}

export interface Job {
  id: number
  status: string
  progress: number
  total: number
  error: string | null
  payload?: Record<string, any>
  created_at: string
}

export interface DigestSettings {
  cities: string[]
  feeds: string[]
  max_items: number
  custom_prompt: string
  include_sources: boolean
}

export interface AiDigest {
  id: number
  kind: 'weather' | 'traffic' | 'holidays' | 'moto_news' | 'world_news'
  title: string
  enabled: boolean
  time_local: string
  timezone: string
  target_chat_id: number | null
  settings: DigestSettings
  next_run_at: string | null
  last_run_at: string | null
  last_status: string
  last_error: string | null
  last_content: string | null
  last_message_id: number | null
}

export interface Persona {  id: number
  name: string
  system_prompt: string
  style: string
  language: string
  temperature: number
  max_tokens: number
  triggers: Record<string, any>
  is_default: boolean
  is_active: boolean
}
