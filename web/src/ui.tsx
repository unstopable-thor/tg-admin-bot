import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'
import { AlertTriangle, Check, Info, Loader2, X } from 'lucide-react'
import { cx } from './lib'

/* ------------------------------- Buttons ------------------------------- */

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'sm' | 'md'
  loading?: boolean
  icon?: ReactNode
}

export function Button({
  children,
  variant = 'secondary',
  size = 'md',
  loading,
  icon,
  className,
  disabled,
  ...props
}: ButtonProps) {
  return (
    <button
      className={cx(
        'btn',
        variant === 'primary' && 'btn-primary',
        variant === 'danger' && 'btn-danger',
        variant === 'ghost' && 'btn-ghost',
        size === 'sm' && 'btn-sm',
        className,
      )}
      disabled={disabled || loading}
      {...props}
    >
      {loading ? <Loader2 size={15} className="animate-spin" /> : icon}
      {children}
    </button>
  )
}

export function IconButton({
  children,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { children: ReactNode }) {
  return (
    <button className={cx('icon-btn', className)} {...props}>
      {children}
    </button>
  )
}

/* -------------------------------- Cards -------------------------------- */

export function Card({
  children,
  title,
  subtitle,
  actions,
  className,
  padded = true,
}: {
  children: ReactNode
  title?: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  className?: string
  padded?: boolean
}) {
  return (
    <section className={cx('card fade-in', className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border)] px-5 py-4">
          <div>
            {title && <h2 className="text-[15px] font-bold tracking-tight">{title}</h2>}
            {subtitle && <p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={padded ? 'p-5' : ''}>{children}</div>
    </section>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="page-title">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm leading-relaxed text-[var(--muted)]">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function StatCard({
  label,
  value,
  hint,
  icon,
  tone = 'default',
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon?: ReactNode
  tone?: 'default' | 'accent' | 'success' | 'warning' | 'danger'
}) {
  const color = {
    default: 'var(--text)',
    accent: 'var(--accent-2)',
    success: 'var(--success)',
    warning: 'var(--warning)',
    danger: 'var(--danger)',
  }[tone]
  return (
    <div className="card card-pad fade-in">
      <div className="flex items-start justify-between gap-3">
        <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--muted)]">{label}</span>
        {icon && <span style={{ color }}>{icon}</span>}
      </div>
      <div className="stat-value mt-2" style={{ color }}>
        {value}
      </div>
      {hint && <div className="mt-1 text-xs text-[var(--muted)]">{hint}</div>}
    </div>
  )
}

/* -------------------------------- Inputs ------------------------------- */

export function Field({
  label,
  hint,
  error,
  children,
  className,
}: {
  label?: ReactNode
  hint?: ReactNode
  error?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <div className={className}>
      {label && <label className="label">{label}</label>}
      {children}
      {error ? (
        <p className="mt-1 text-xs text-[var(--danger)]">{error}</p>
      ) : hint ? (
        <p className="hint">{hint}</p>
      ) : null}
    </div>
  )
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx('input', props.className)} />
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cx('textarea', props.className)} />
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cx('select', props.className)} />
}

export function Switch({
  checked,
  onChange,
  disabled,
  label,
  hint,
}: {
  checked: boolean
  onChange: (value: boolean) => void
  disabled?: boolean
  label?: ReactNode
  hint?: ReactNode
}) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div>
        {label && <div className="text-sm font-semibold">{label}</div>}
        {hint && <div className="mt-0.5 text-xs leading-relaxed text-[var(--muted)]">{hint}</div>}
      </div>
      <button
        type="button"
        className={cx('switch', checked && 'on')}
        onClick={() => onChange(!checked)}
        disabled={disabled}
        aria-pressed={checked}
      />
    </div>
  )
}

/* -------------------------------- Badges ------------------------------- */

export function Badge({
  children,
  tone = 'default',
  className,
}: {
  children: ReactNode
  tone?: 'default' | 'success' | 'warning' | 'danger' | 'accent'
  className?: string
}) {
  return (
    <span
      className={cx(
        'badge',
        tone === 'success' && 'badge-success',
        tone === 'warning' && 'badge-warning',
        tone === 'danger' && 'badge-danger',
        tone === 'accent' && 'badge-accent',
        className,
      )}
    >
      {children}
    </span>
  )
}

/* -------------------------------- Modal -------------------------------- */

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  width = 720,
}: {
  open: boolean
  onClose: () => void
  title?: ReactNode
  children: ReactNode
  footer?: ReactNode
  width?: number
}) {
  if (!open) return null
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div className="modal fade-in" style={{ maxWidth: width }} onMouseDown={(event) => event.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-[var(--border)] px-5 py-4">
          <h3 className="text-[15px] font-bold">{title}</h3>
          <IconButton onClick={onClose} aria-label="Close">
            <X size={17} />
          </IconButton>
        </div>
        <div className="p-5">{children}</div>
        {footer && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border)] px-5 py-4">
            {footer}
          </div>
        )}
      </div>
    </div>
  )
}

/* --------------------------------- Tabs -------------------------------- */

export function Tabs({
  items,
  value,
  onChange,
}: {
  items: { id: string; label: string }[]
  value: string
  onChange: (id: string) => void
}) {
  return (
    <div className="flex flex-wrap gap-1 rounded-xl border border-[var(--border)] bg-[color-mix(in_srgb,var(--panel-2)_70%,transparent)] p-1">
      {items.map((item) => (
        <button
          key={item.id}
          className={cx('tab', value === item.id && 'active')}
          onClick={() => onChange(item.id)}
        >
          {item.label}
        </button>
      ))}
    </div>
  )
}

/* -------------------------------- States ------------------------------- */

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-[var(--muted)]">
      <Loader2 size={17} className="animate-spin" />
      {label ?? 'Загрузка…'}
    </div>
  )
}

export function Empty({
  title,
  description,
  action,
  icon,
}: {
  title: ReactNode
  description?: ReactNode
  action?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      <div className="mb-1 flex h-12 w-12 items-center justify-center rounded-2xl border border-[var(--border)] bg-[var(--panel-2)] text-[var(--muted)]">
        {icon ?? <Info size={20} />}
      </div>
      <div className="text-sm font-semibold">{title}</div>
      {description && <div className="max-w-md text-xs leading-relaxed text-[var(--muted)]">{description}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function ProgressBar({ value, total }: { value: number; total: number }) {
  const percent = total > 0 ? Math.min(100, Math.round((value / total) * 100)) : 0
  return (
    <div className="progress">
      <div style={{ width: `${percent}%` }} />
    </div>
  )
}

/* -------------------------------- Toasts ------------------------------- */

type ToastTone = 'success' | 'error' | 'info'
type ToastItem = { id: number; message: string; tone: ToastTone }

const ToastContext = createContext<{ push: (message: string, tone?: ToastTone) => void } | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])

  const push = useCallback((message: string, tone: ToastTone = 'info') => {
    const id = Date.now() + Math.random()
    setItems((current) => [...current, { id, message, tone }])
    window.setTimeout(() => {
      setItems((current) => current.filter((item) => item.id !== id))
    }, 4200)
  }, [])

  const value = useMemo(() => ({ push }), [push])
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast">
        {items.map((item) => (
          <div key={item.id} className="toast-item flex items-start gap-2">
            <span
              className="mt-0.5"
              style={{
                color:
                  item.tone === 'success'
                    ? 'var(--success)'
                    : item.tone === 'error'
                      ? 'var(--danger)'
                      : 'var(--accent-2)',
              }}
            >
              {item.tone === 'success' ? <Check size={15} /> : item.tone === 'error' ? <AlertTriangle size={15} /> : <Info size={15} />}
            </span>
            <span className="leading-relaxed">{item.message}</span>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const context = useContext(ToastContext)
  if (!context) throw new Error('useToast must be used inside ToastProvider')
  return context
}
