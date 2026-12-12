import type { StrategyInfo } from '../types'

const LABELS: Record<string, string> = {
  opening_range_breakout: 'Opening range breakout',
  two_candle_momentum: 'Two-candle momentum',
  gap_and_go: 'Gap and go',
}

export function strategyLabel(name: string) {
  return LABELS[name] ?? name
}

export function StrategyPicker({
  strategies,
  value,
  onChange,
}: {
  strategies: StrategyInfo[]
  value: string
  onChange: (name: string) => void
}) {
  const ordered = [...strategies].sort((a, b) => {
    if (a.name === 'two_candle_momentum') return -1
    if (b.name === 'two_candle_momentum') return 1
    return a.name.localeCompare(b.name)
  })

  return (
    <div className="strategy-picker">
      <span className="label">Selector</span>
      {ordered.length > 0 && (
        <p className="strategy-available">
          Available strategies: {ordered.map((s) => strategyLabel(s.name)).join(', ')}
        </p>
      )}
      <div className="strategy-choices" role="listbox" aria-label="Strategy">
        {ordered.map((s) => (
          <button
            key={s.name}
            type="button"
            role="option"
            aria-selected={s.name === value}
            className={s.name === value ? 'choice selected' : 'choice'}
            onClick={() => onChange(s.name)}
          >
            <strong>{strategyLabel(s.name)}</strong>
            <span>{s.name}</span>
          </button>
        ))}
      </div>
      {strategies.length > 0 && (
        <p className="hint">
          {strategies.length} strategies loaded
          {strategies.some((s) => s.name === 'two_candle_momentum')
            ? ', including Two-candle momentum'
            : ''}
        </p>
      )}
      {!strategies.length && <p className="hint">Loading strategies…</p>}
    </div>
  )
}
