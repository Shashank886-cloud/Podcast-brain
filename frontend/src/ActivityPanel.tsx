import { clsx } from 'clsx'
import { useEffect, useRef } from 'react'
import { useActivity, type R } from './api'

// A plain-language "terminal": what Podcast Brain is doing on this episode, newest at the bottom,
// with a progress bar for whatever is happening now.
function hhmm(at?: string) {
  const m = /T(\d{2}):(\d{2})/.exec(at || '')
  return m ? `${m[1]}:${m[2]}` : ''
}

export default function ActivityPanel({ ep }: { ep: string }) {
  const a = useActivity(ep)
  const box = useRef<HTMLOListElement>(null)
  const lines = (a.data?.lines as R[] | undefined) ?? []
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight }, [lines.length])
  if (!a.data) return null
  const now = a.data.now as R | null
  const ep_ = a.data.episode as R
  const pct = now?.percent as number | undefined
  return (
    <section className="pb-rise overflow-hidden rounded-2xl border border-line bg-[#14121c] text-[#e8e6f0] shadow-[0_1px_2px_rgba(0,0,0,.08)]" data-testid="activity">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-5 py-3">
        <h2 className="font-display text-[17px] font-bold">What Podcast Brain is doing</h2>
        <span className="text-[13px] text-white/60">Episode: {ep_.done} of {ep_.total} steps done{ep_.next ? ` · next: ${ep_.next}` : ''}</span>
      </div>
      <div className="px-5 py-4">
        {now ? (
          <div aria-live="polite">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-[15.5px] font-semibold">{now.title}</p>
              {pct !== undefined && <span className="text-[13.5px] font-semibold text-white/70">{pct}% · {now.done} of {now.total} {now.unit}</span>}
            </div>
            <div className="mt-2 h-3 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-label={now.title}
              aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
              <div className={clsx('h-full rounded-full transition-[width] duration-700', now.paused ? 'bg-wait' : 'bg-go',
                pct === undefined && !now.paused && 'w-1/3 animate-pulse motion-reduce:animate-none')}
                style={pct !== undefined ? { width: `${Math.max(2, pct)}%` } : undefined} />
            </div>
            {now.detail && <p className="mt-2 text-[13.5px] text-white/70">{now.detail}</p>}
          </div>
        ) : (
          <p className="text-[14.5px] text-white/70">Nothing is running right now.</p>
        )}
      </div>
      <ol ref={box} className="max-h-64 overflow-y-auto border-t border-white/10 bg-black/25 px-5 py-3 font-mono text-[13px] leading-relaxed" aria-label="Activity log">
        {lines.length === 0 && <li className="text-white/50">No activity yet.</li>}
        {lines.map((l, n) => (
          <li key={n} className="flex gap-3">
            <span className="shrink-0 text-white/40">{hhmm(l.at)}</span>
            <span className={clsx(l.tone === 'done' && 'text-[#7ee2a8]', l.tone === 'warn' && 'text-[#f5c26b]')}>{l.text}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}
