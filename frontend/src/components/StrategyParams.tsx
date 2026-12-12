import type { StrategyInfo } from '../types'

type ParamValue = string | number | boolean

function parseParams(text: string): Record<string, unknown> {
  try {
    const value = JSON.parse(text) as unknown
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      return value as Record<string, unknown>
    }
  } catch {
    /* keep the JSON editor as the source of truth while it is invalid */
  }
  return {}
}

function fieldValue(params: Record<string, unknown>, key: string, fallback: unknown): ParamValue {
  const value = params[key] ?? fallback
  if (typeof value === 'boolean' || typeof value === 'number' || typeof value === 'string') {
    return value
  }
  return String(value ?? '')
}

export function StrategyParams({
  strategy,
  strategies,
  paramsText,
  onChange,
}: {
  strategy: string
  strategies: StrategyInfo[]
  paramsText: string
  onChange: (next: string) => void
}) {
  const defaults = strategies.find((s) => s.name === strategy)?.defaults ?? {}
  const params = { ...defaults, ...parseParams(paramsText) }
  const keys = Object.keys(defaults)

  const setField = (key: string, value: ParamValue) => {
    const next = { ...params, [key]: value }
    onChange(JSON.stringify(next, null, 2))
  }

  if (!keys.length) return null

  return (
    <div className="param-fields">
      {keys.map((key) => {
        const sample = defaults[key]
        const value = fieldValue(params, key, sample)
        if (typeof sample === 'boolean') {
          return (
            <label key={key} className="check">
              <input
                type="checkbox"
                checked={Boolean(value)}
                onChange={(e) => setField(key, e.target.checked)}
              />
              {key}
            </label>
          )
        }
        if (key === 'entry_mode') {
          return (
            <label key={key}>
              {key}
              <select value={String(value)} onChange={(e) => setField(key, e.target.value)}>
                <option value="next_open">next_open</option>
                <option value="next_close">next_close</option>
                <option value="signal_close">signal_close</option>
              </select>
            </label>
          )
        }
        if (typeof sample === 'number') {
          return (
            <label key={key}>
              {key}
              <input
                type="number"
                step="any"
                value={Number(value)}
                onChange={(e) => setField(key, Number(e.target.value))}
              />
            </label>
          )
        }
        return (
          <label key={key}>
            {key}
            <input type="text" value={String(value)} onChange={(e) => setField(key, e.target.value)} />
          </label>
        )
      })}
    </div>
  )
}
