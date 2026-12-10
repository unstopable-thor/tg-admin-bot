import { useMemo, useState } from 'react'
import type { ActivityPoint, HeatPoint } from './types'
import { fmtNumber } from './lib'

export function ActivityChart({ data, height = 190 }: { data: ActivityPoint[]; height?: number }) {
  const [hover, setHover] = useState<number | null>(null)
  const width = 760
  const pad = 8
  const max = Math.max(1, ...data.map((point) => point.messages))
  const step = data.length > 1 ? (width - pad * 2) / (data.length - 1) : 0
  const points = data.map((point, index) => {
    const x = pad + index * step
    const y = height - 30 - (point.messages / max) * (height - 45)
    return { x, y, ...point }
  })
  const line = points.map((point, index) => `${index === 0 ? 'M' : 'L'} ${point.x} ${point.y}`).join(' ')
  const area = `${line} L ${points[points.length - 1]?.x ?? pad} ${height - 30} L ${points[0]?.x ?? pad} ${height - 30} Z`
  const active = hover !== null ? points[hover] : null

  return (
    <div className="w-full">
      <div className="mb-2 flex items-baseline justify-between">
        <div className="text-xs text-[var(--muted)]">Сообщения по дням</div>
        <div className="text-xs text-[var(--muted)]">макс. {fmtNumber(max)}</div>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" style={{ height }} role="img">
        <defs>
          <linearGradient id="activityFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.42" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map((ratio) => (
          <line
            key={ratio}
            x1={pad}
            x2={width - pad}
            y1={height - 30 - ratio * (height - 45)}
            y2={height - 30 - ratio * (height - 45)}
            stroke="var(--border)"
            strokeDasharray="3 5"
          />
        ))}
        {points.length > 1 && <path d={area} fill="url(#activityFill)" />}
        {points.length > 1 && <path d={line} fill="none" stroke="var(--accent-2)" strokeWidth="2.2" />}
        {points.map((point, index) => (
          <g key={point.date}>
            <rect
              x={point.x - Math.max(3, step / 2)}
              y={0}
              width={Math.max(6, step)}
              height={height}
              fill="transparent"
              onMouseEnter={() => setHover(index)}
              onMouseLeave={() => setHover(null)}
            />
            {hover === index && (
              <circle cx={point.x} cy={point.y} r="4" fill="var(--accent-2)" stroke="var(--panel-solid)" strokeWidth="2" />
            )}
          </g>
        ))}
        <line x1={pad} x2={width - pad} y1={height - 30} y2={height - 30} stroke="var(--border)" />
      </svg>
      <div className="flex justify-between text-[10px] text-[var(--muted)]">
        <span>{data[0]?.date.slice(5)}</span>
        <span>{active ? `${active.date}: ${fmtNumber(active.messages)}` : 'наведите на график'}</span>
        <span>{data[data.length - 1]?.date.slice(5)}</span>
      </div>
    </div>
  )
}

export function Heatmap({ data }: { data: HeatPoint[] }) {
  const map = useMemo(() => {
    const result = new Map<string, number>()
    for (const point of data) result.set(`${point.weekday}-${point.hour}`, point.messages)
    return result
  }, [data])
  const max = Math.max(1, ...data.map((point) => point.messages))
  const days = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
  return (
    <div className="overflow-auto">
      <div className="min-w-[620px]">
        <div className="mb-1 flex gap-1 pl-8">
          {Array.from({ length: 24 }).map((_, hour) => (
            <div key={hour} className="w-[18px] text-center text-[9px] text-[var(--muted)]">
              {hour % 3 === 0 ? hour : ''}
            </div>
          ))}
        </div>
        {days.map((day, weekday) => (
          <div key={day} className="mb-1 flex items-center gap-1">
            <div className="w-7 text-[10px] text-[var(--muted)]">{day}</div>
            {Array.from({ length: 24 }).map((_, hour) => {
              const value = map.get(`${weekday}-${hour}`) ?? 0
              const alpha = value === 0 ? 0.05 : 0.16 + (value / max) * 0.84
              return (
                <div
                  key={hour}
                  title={`${day}, ${hour}:00 — ${value}`}
                  className="h-[18px] w-[18px] rounded-[4px] border border-[var(--border)]"
                  style={{ background: `color-mix(in srgb, var(--accent) ${Math.round(alpha * 100)}%, transparent)` }}
                />
              )
            })}
          </div>
        ))}
      </div>
    </div>
  )
}

export function MiniBars({ data }: { data: ActivityPoint[] }) {
  const max = Math.max(1, ...data.map((point) => point.messages))
  return (
    <div className="flex h-10 items-end gap-1">
      {data.slice(-14).map((point) => (
        <div
          key={point.date}
          className="flex-1 rounded-t-[3px] bg-[var(--accent)]"
          style={{ height: `${Math.max(8, (point.messages / max) * 100)}%`, opacity: 0.7 }}
          title={`${point.date}: ${point.messages}`}
        />
      ))}
    </div>
  )
}
