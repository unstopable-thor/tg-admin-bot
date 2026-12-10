import { describe, expect, it } from 'vitest'
import { fmtDuration, fmtNumber, isoToLocalInput, sanitizeHtml, statusTone } from './lib'

describe('isoToLocalInput', () => {
  it('converts naive UTC to the post timezone', () => {
    expect(isoToLocalInput('2026-01-01T07:00:00', 'Europe/Moscow')).toBe('2026-01-01T10:00')
  })

  it('returns empty for invalid values', () => {
    expect(isoToLocalInput(null, 'Europe/Moscow')).toBe('')
    expect(isoToLocalInput('not-a-date', 'Europe/Moscow')).toBe('')
  })
})

describe('sanitizeHtml', () => {
  it('keeps telegram tags and removes scripts', () => {
    const html = sanitizeHtml('<b>Bold</b><script>alert(1)</script><tg-spoiler>secret</tg-spoiler>')
    expect(html).toContain('<b>Bold</b>')
    expect(html).toContain('tg-spoiler')
    expect(html).not.toContain('script')
  })

  it('removes dangerous protocols', () => {
    const html = sanitizeHtml('<a href="javascript:alert(1)">x</a>')
    expect(html).toBe('<a>x</a>')
  })
})

describe('formatters', () => {
  it('formats duration', () => {
    expect(fmtDuration(3661)).toBe('1 ч 1 мин')
    expect(fmtDuration(0)).toBe('навсегда')
  })

  it('formats numbers', () => {
    expect(fmtNumber(1500)).toMatch(/1\s?500/)
  })

  it('maps statuses to tones', () => {
    expect(statusTone('sent')).toBe('success')
    expect(statusTone('scheduled')).toBe('warning')
    expect(statusTone('failed')).toBe('danger')
  })
})
