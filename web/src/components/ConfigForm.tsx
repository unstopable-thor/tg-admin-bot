import type { ReactNode } from 'react'
import { Button, Card, Field, Input, Select, Switch, Textarea } from '../ui'

export type FieldDef = {
  key: string
  label: string
  type: 'bool' | 'int' | 'float' | 'text' | 'select' | 'list'
  hint?: string
  min?: number
  max?: number
  options?: { value: string; label: string }[]
  suffix?: string
}

export function ConfigFields({
  fields,
  values,
  onChange,
}: {
  fields: FieldDef[]
  values: Record<string, any>
  onChange: (key: string, value: any) => void
}) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {fields.map((field) => {
        const value = values?.[field.key]
        if (field.type === 'bool') {
          return (
            <div key={field.key} className="rounded-xl border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2.5 md:col-span-1">
              <Switch
                checked={Boolean(value)}
                onChange={(next) => onChange(field.key, next)}
                label={field.label}
                hint={field.hint}
              />
            </div>
          )
        }
        return (
          <Field key={field.key} label={field.label} hint={field.hint} className={field.type === 'text' || field.type === 'list' ? 'md:col-span-2' : ''}>
            {field.type === 'select' ? (
              <Select value={String(value ?? '')} onChange={(event) => onChange(field.key, event.target.value)}>
                {(field.options ?? []).map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </Select>
            ) : field.type === 'text' ? (
              <Textarea value={String(value ?? '')} onChange={(event) => onChange(field.key, event.target.value)} />
            ) : field.type === 'list' ? (
              <Textarea
                value={Array.isArray(value) ? value.join('\n') : String(value ?? '')}
                onChange={(event) => onChange(field.key, event.target.value.split('\n').map((item) => item.trim()).filter(Boolean))}
                placeholder="По одному значению на строку"
              />
            ) : (
              <Input
                type="number"
                min={field.min}
                max={field.max}
                step={field.type === 'float' ? 0.05 : 1}
                value={Number(value ?? 0)}
                onChange={(event) => onChange(field.key, field.type === 'float' ? Number(event.target.value) : Number.parseInt(event.target.value || '0', 10))}
              />
            )}
          </Field>
        )
      })}
    </div>
  )
}

export function ConfigCard({
  title,
  subtitle,
  fields,
  values,
  onChange,
  onSave,
  saving,
  actions,
}: {
  title: ReactNode
  subtitle?: ReactNode
  fields: FieldDef[]
  values: Record<string, any>
  onChange: (key: string, value: any) => void
  onSave: () => void
  saving?: boolean
  actions?: ReactNode
}) {
  return (
    <Card title={title} subtitle={subtitle} actions={<>{actions}<Button size="sm" variant="primary" onClick={onSave} loading={saving}>Сохранить</Button></>}>
      <ConfigFields fields={fields} values={values} onChange={onChange} />
    </Card>
  )
}
