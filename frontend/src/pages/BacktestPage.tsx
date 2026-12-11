import { useEffect, useState } from 'react'
import { fetchBacktestSources, fetchStrategies, runBacktest } from '../api'
import { EquityCurve } from '../components/EquityCurve'
import { StrategyParams } from '../components/StrategyParams'
import type { BacktestResult, BacktestSource, StrategyInfo } from '../types'

export function BacktestPage() {
  const [strategies, setStrategies] = useState<StrategyInfo[]>([])
  const [sources, setSources] = useState<BacktestSource[]>([])
  const [dataSource, setDataSource] = useState<'local' | 'fixture' | 'angelone'>('local')
  const [strategy, setStrategy] = useState('opening_range_breakout')
  const [paramsText, setParamsText] = useState(
    JSON.stringify(
      {
        range_start: '09:15',
        range_end: '09:16',
        trigger_minute: '09:17',
        volume_lookback_days: 5,
        volume_mult: 1.0,
        allow_long: true,
        allow_short: true,
      },
      null,
      2,
    ),
  )
  const [start, setStart] = useState('2026-05-14')
  const [end, setEnd] = useState('2026-11-13')
  const [exitMode, setExitMode] = useState<'time' | 'target_stop'>('time')
  const [holdMinutes, setHoldMinutes] = useState(60)
  const [targetPct, setTargetPct] = useState(1)
  const [stopPct, setStopPct] = useState(0.5)
  const [result, setResult] = useState<BacktestResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    fetchStrategies()
      .then((list) => {
        setStrategies(list)
        const current = list.find((s) => s.name === 'opening_range_breakout') || list[0]
        if (current) {
          setStrategy(current.name)
          setParamsText((prev) =>
            prev.includes('volume_lookback_days')
              ? JSON.stringify(current.defaults, null, 2)
              : prev,
          )
        }
      })
      .catch((e: Error) => setError(e.message))
    fetchBacktestSources()
      .then((payload) => {
        setSources(payload.sources)
        const local = payload.sources.find((s) => s.id === 'local')
        if (local?.available) {
          setDataSource('local')
          if (local.coverage?.start && local.coverage?.end) {
            setEnd(local.coverage.end)
          }
        } else {
          setDataSource('fixture')
          setStart('2024-06-03')
          setEnd('2024-06-05')
          setParamsText('{"volume_lookback_days": 1, "volume_mult": 0.5}')
        }
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const onRun = async () => {
    setBusy(true)
    setError('')
    try {
      const params = JSON.parse(paramsText) as Record<string, unknown>
      const res = await runBacktest({
        strategy,
        params,
        start_date: start,
        end_date: end,
        exit_mode: exitMode,
        hold_minutes: holdMinutes,
        target_pct: targetPct,
        stop_pct: stopPct,
        data_source: dataSource,
      })
      setResult(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const shown = result?.trades.slice(0, 500) ?? []
  const net = (cost: number) =>
    result ? result.trades.reduce((sum, t) => sum + t.pnl_pct - cost, 0) : 0
  const longs = result?.trades.filter((t) => t.side === 'LONG') ?? []
  const shorts = result?.trades.filter((t) => t.side === 'SHORT') ?? []
  const sidePnl = (rows: { pnl_pct: number }[]) => rows.reduce((sum, t) => sum + t.pnl_pct, 0)

  return (
    <div className="page">
      <header className="hero compact">
        <p className="brand">NSE Screener</p>
        <h1>Backtest</h1>
        <p className="lede">
          Same Strategy class over historical 1-min candles. Local history is the seeded NSE minute set.
        </p>
      </header>

      <div className="layout">
        <div className="panel">
          <h2>Parameters</h2>
          <label>
            Data source
            <select
              value={dataSource}
              onChange={(e) => setDataSource(e.target.value as 'local' | 'fixture' | 'angelone')}
            >
              {(sources.length
                ? sources
                : [
                    { id: 'local' as const, label: 'Local 1-min history', available: true },
                    { id: 'fixture' as const, label: 'Sample fixture', available: true },
                    { id: 'angelone' as const, label: 'Angel One historical', available: false },
                  ]
              ).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                  {s.available ? '' : ' (unavailable)'}
                </option>
              ))}
            </select>
          </label>
          <label>
            Strategy
            <select
              value={strategy}
              onChange={(e) => {
                const next = e.target.value
                setStrategy(next)
                const found = strategies.find((s) => s.name === next)
                if (found) setParamsText(JSON.stringify(found.defaults, null, 2))
              }}
            >
              {strategies.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Start
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          </label>
          <label>
            End
            <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          </label>
          <label>
            Exit mode
            <select
              value={exitMode}
              onChange={(e) => setExitMode(e.target.value as 'time' | 'target_stop')}
            >
              <option value="time">Time</option>
              <option value="target_stop">Target / stop</option>
            </select>
          </label>
          {exitMode === 'time' ? (
            <label>
              Hold minutes
              <input
                type="number"
                value={holdMinutes}
                onChange={(e) => setHoldMinutes(Number(e.target.value))}
              />
            </label>
          ) : (
            <>
              <label>
                Target %
                <input
                  type="number"
                  step="0.1"
                  value={targetPct}
                  onChange={(e) => setTargetPct(Number(e.target.value))}
                />
              </label>
              <label>
                Stop %
                <input
                  type="number"
                  step="0.1"
                  value={stopPct}
                  onChange={(e) => setStopPct(Number(e.target.value))}
                />
              </label>
            </>
          )}
          <StrategyParams
            strategy={strategy}
            strategies={strategies}
            paramsText={paramsText}
            onChange={setParamsText}
          />
          <label>
            Strategy params
            <textarea rows={8} value={paramsText} onChange={(e) => setParamsText(e.target.value)} />
          </label>
          <button type="button" disabled={busy} onClick={onRun}>
            {busy ? 'Running…' : 'Run backtest'}
          </button>
          {error && <p className="error">{error}</p>}
        </div>

        <section className="panel grow">
          <h2>Results</h2>
          {!result && <div className="empty">Run a backtest to see trades and equity.</div>}
          {result && (
            <>
              <div className="stats">
                <div>
                  <span className="label">Trades</span>
                  <strong>{result.trade_count}</strong>
                </div>
                <div>
                  <span className="label">Hit rate</span>
                  <strong>{(result.hit_rate * 100).toFixed(1)}%</strong>
                </div>
                <div>
                  <span className="label">Total PnL</span>
                  <strong>{result.total_pnl_pct.toFixed(2)}%</strong>
                </div>
                <div>
                  <span className="label">Avg PnL</span>
                  <strong>{(result.avg_pnl_pct ?? 0).toFixed(3)}%</strong>
                </div>
                <div>
                  <span className="label">Profit factor</span>
                  <strong>{result.profit_factor == null ? '—' : result.profit_factor.toFixed(2)}</strong>
                </div>
                <div>
                  <span className="label">Max drawdown</span>
                  <strong>{(result.max_drawdown_pct ?? 0).toFixed(2)}%</strong>
                </div>
                <div>
                  <span className="label">Strategy</span>
                  <strong className="strategy-name">{result.strategy}</strong>
                </div>
                <div>
                  <span className="label">Long / short</span>
                  <strong>
                    {longs.length} / {shorts.length}
                  </strong>
                </div>
                <div>
                  <span className="label">Long PnL</span>
                  <strong>{sidePnl(longs).toFixed(2)}%</strong>
                </div>
                <div>
                  <span className="label">Short PnL</span>
                  <strong>{sidePnl(shorts).toFixed(2)}%</strong>
                </div>
                <div>
                  <span className="label">Net 0.05%</span>
                  <strong>{net(0.05).toFixed(2)}%</strong>
                </div>
                <div>
                  <span className="label">Net 0.10%</span>
                  <strong>{net(0.1).toFixed(2)}%</strong>
                </div>
              </div>
              <EquityCurve points={result.equity_curve} />
              {result.trade_count > shown.length && (
                <p className="hint">Showing the first {shown.length} of {result.trade_count} trades.</p>
              )}
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th>Entry time</th>
                      <th>Entry</th>
                      <th>Exit</th>
                      <th>PnL %</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((t, i) => (
                      <tr key={`${t.symbol}-${t.entry_time}-${i}`}>
                        <td className="mono">{t.symbol}</td>
                        <td>
                          <span className={`side ${t.side.toLowerCase()}`}>{t.side}</span>
                        </td>
                        <td>
                          {new Date(t.entry_time).toLocaleString('en-IN', {
                            timeZone: 'Asia/Kolkata',
                            hour12: false,
                          })}
                        </td>
                        <td>{t.entry_price.toFixed(2)}</td>
                        <td>{t.exit_price.toFixed(2)}</td>
                        <td className={t.pnl_pct >= 0 ? 'up' : 'down'}>{t.pnl_pct.toFixed(2)}</td>
                        <td>{t.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  )
}
