import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { put, usePieces, type R } from './api'

// How much Claude makes for one episode. Fewer ideas and pieces means fewer Claude messages,
// so the episode finishes sooner and the Claude plan's usage limit is reached less often.
const ROWS: { key: string; label: string; hint: string }[] = [
  { key: 'ideas', label: 'Post ideas to find', hint: 'Claude looks for this many, the strongest ones.' },
  { key: 'REEL', label: 'Reels', hint: '' },
  { key: 'CAROUSEL', label: 'Carousels', hint: '' },
  { key: 'COMPILATION', label: 'Compilations', hint: '' },
  { key: 'QUOTE', label: 'Quote cards', hint: '' },
]

export default function HowMuchToMake({ ep }: { ep: string }) {
  const qc = useQueryClient()
  const pieces = usePieces(ep)
  const [vals, setVals] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (pieces.data) setVals(Object.fromEntries(Object.entries(pieces.data.limits as R).map(([k, v]) => [k, v ? String(v) : ''])))
  }, [pieces.data])
  if (!pieces.data) return null
  const max = pieces.data.max as number
  const save = async () => {
    setBusy(true); setMsg(null)
    try {
      const limits = Object.fromEntries(ROWS.map((r) => [r.key, Number(vals[r.key] || 0)]))
      await put(`/api/episodes/${ep}/pieces`, { limits })
      await qc.invalidateQueries({ queryKey: ['pieces', ep] })
      setMsg({ ok: true, text: 'Saved. Claude will follow these from its next step.' })
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) })
    } finally { setBusy(false) }
  }
  return (
    <details className="pb-rise rounded-2xl border border-line bg-surface px-5 py-4" data-testid="how-much">
      <summary className="cursor-pointer font-display text-[17px] font-bold">How much to make</summary>
      <p className="mt-2 text-[14px] leading-relaxed text-muted">
        Fewer ideas and pieces means Claude finishes sooner and pauses at your plan's limit less often. Leave a box empty for no limit.
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {ROWS.map((r) => (
          <label key={r.key} className="flex items-center justify-between gap-3 rounded-xl bg-surface-2 px-3.5 py-2.5 ring-1 ring-line">
            <span><span className="text-[14.5px] font-semibold">{r.label}</span>{r.hint && <span className="block text-[12.5px] text-muted">{r.hint}</span>}</span>
            <input type="number" min={0} max={max} inputMode="numeric" placeholder="No limit" aria-label={r.label}
              value={vals[r.key] ?? ''} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value })}
              className="min-h-11 w-24 rounded-lg border border-line bg-surface px-2 text-right text-[15px]" />
          </label>
        ))}
      </div>
      <p className="mt-2 text-[13px] text-muted">Post ideas count when Claude looks for them. The other numbers are checked when you pick ideas to make.</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" onClick={save} disabled={busy} className="pb-press min-h-11 rounded-xl bg-accent-strong px-4 text-[14px] font-semibold text-on-accent disabled:opacity-60">
          {busy ? 'Saving…' : 'Save'}
        </button>
        {msg && <span role="status" className={msg.ok ? 'text-[14px] font-semibold text-ok-fg' : 'text-[14px] font-semibold text-bad-fg'}>{msg.text}</span>}
      </div>
    </details>
  )
}
