import clsx, { type ClassValue } from 'clsx'

export function cx(...values: ClassValue[]) {
  return clsx(values)
}

export function fmtNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat('ru-RU').format(value)
}

export function fmtDate(value: string | null | undefined, withTime = true): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('ru-RU', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}),
  }).format(date)
}

export function fmtRelative(value: string | null | undefined): string {
  if (!value) return 'никогда'
  const date = new Date(value)
  const diff = Date.now() - date.getTime()
  if (Number.isNaN(diff)) return '—'
  if (diff < 60_000) return 'только что'
  const minutes = Math.floor(diff / 60_000)
  if (minutes < 60) return `${minutes} мин назад`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} ч назад`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days} дн назад`
  return fmtDate(value, false)
}

export function fmtDuration(seconds: number | null | undefined): string {
  if (!seconds || seconds <= 0) return 'навсегда'
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const parts = []
  if (days) parts.push(`${days} д`)
  if (hours) parts.push(`${hours} ч`)
  if (minutes) parts.push(`${minutes} мин`)
  return parts.join(' ') || `${seconds} с`
}

export function plural(value: number, one: string, few: string, many: string): string {
  const mod10 = value % 10
  const mod100 = value % 100
  if (mod10 === 1 && mod100 !== 11) return one
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few
  return many
}

export function statusTone(status: string): 'success' | 'warning' | 'danger' | 'accent' | 'default' {
  if (['sent', 'done', 'active', 'ready', 'connected', 'invited', 'already_member'].includes(status)) return 'success'
  if (['scheduled', 'queued', 'running', 'sending', 'retry', 'pending', 'indexing', 'paused', 'code_sent', 'password_required'].includes(status)) return 'warning'
  if (['failed', 'missed', 'error', 'banned', 'kicked', 'not_found', 'privacy'].includes(status)) return 'danger'
  if (['draft'].includes(status)) return 'default'
  return 'default'
}

export function isoToLocalInput(value: string | null | undefined, timezone: string): string {
  if (!value) return ''
  const date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`)
  if (Number.isNaN(date.getTime())) return ''
  try {
    const parts = new Intl.DateTimeFormat('sv-SE', {
      timeZone: timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(date)
    const map = Object.fromEntries(parts.map((part) => [part.type, part.value]))
    return `${map.year}-${map.month}-${map.day}T${map.hour}:${map.minute}`
  } catch {
    return value.slice(0, 16)
  }
}

export function formatTgHtml(html: string): string {
  return sanitizeHtml(html)
}

const ALLOWED = new Set(['A', 'B', 'STRONG', 'I', 'EM', 'U', 'INS', 'S', 'STRIKE', 'DEL', 'CODE', 'PRE', 'BLOCKQUOTE', 'TG-SPOILER', 'TG-EMOJI', 'SPAN', 'BR'])

export function sanitizeHtml(html: string): string {
  if (typeof window === 'undefined') return html
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html')
  const root = doc.body.firstElementChild
  if (!root) return ''
  const walk = (node: Element) => {
    for (const child of Array.from(node.children)) {
      if (!ALLOWED.has(child.tagName)) {
        child.replaceWith(...Array.from(child.childNodes))
        continue
      }
      for (const attr of Array.from(child.attributes)) {
        const name = attr.name.toLowerCase()
        const allowed =
          (child.tagName === 'A' && ['href', 'title'].includes(name)) ||
          (child.tagName === 'SPAN' && name === 'class') ||
          (child.tagName === 'TG-EMOJI' && name === 'emoji-id') ||
          (child.tagName === 'BLOCKQUOTE' && name === 'expandable')
        if (!allowed) child.removeAttribute(attr.name)
      }
      if (child.tagName === 'A') {
        const href = child.getAttribute('href') || ''
        if (!/^(https?:|tg:|mailto:)/i.test(href)) child.removeAttribute('href')
      }
      walk(child)
    }
  }
  walk(root)
  return root.innerHTML
}
