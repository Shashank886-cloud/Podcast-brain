import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, RefreshCw, Upload } from 'lucide-react'
import { type R } from './api'

/** The production task a finished reel file belongs to: "Final Deliverables/PRD_0034/REL_0004.mp4" -> PRD_0034. */
export const pidOf = (file: string) => (file.match(/Final Deliverables\/(PRD_\d+)\//) || [])[1]

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

const useBroll = (ep: string, pid?: string) => useQuery({
  queryKey: ['broll', ep, pid], enabled: !!pid, retry: false,
  queryFn: async () => { const r = await fetch(`/api/episodes/${ep}/broll/${pid}`); return r.ok ? r.json() : null },
  refetchInterval: (q) => ((q.state.data as R | null)?.status?.state === 'working' ? 4000 : false),
})

async function send(url: string, body?: File) {
  const r = await fetch(url, { method: 'POST', body })
  if (!r.ok) throw new Error((await r.json()).detail || 'That did not work.')
}

/** One moment's "drop a clip here" box: click to pick a file, or drop one on it. */
function DropClip({ ep, pid, n, label, onDone }: { ep: string; pid: string; n: number; label: string; onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const [err, setErr] = useState('')
  const go = async (f?: File) => {
    if (!f) return
    setBusy(true); setErr('')
    try { await send(`/api/episodes/${ep}/broll/${pid}/${n}?name=${encodeURIComponent(f.name)}`, f); onDone() }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <span className="inline-flex flex-col gap-1">
      <label onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); go(e.dataTransfer.files?.[0]) }}
        className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl border-2 border-dashed px-4 py-2.5 text-[13.5px] font-semibold ${over ? 'border-accent bg-accent/10' : 'border-line bg-surface'}`}>
        {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Upload size={16} aria-hidden />}
        {busy ? 'Adding…' : label}
        <input type="file" accept="video/*,image/*,.mp4,.mov,.jpg,.jpeg,.png" className="sr-only" disabled={busy}
          aria-label={`${label} for moment ${n}`} onChange={(e) => go(e.target.files?.[0])} />
      </label>
      {err && <span role="alert" className="text-[13px] text-bad-fg">{err}</span>}
    </span>
  )
}

/** On the to-do: the moments that need footage only the show has. */
export function AddRealFootage({ ep, pid, moments }: { ep: string; pid: string; moments: R[] }) {
  const qc = useQueryClient()
  return (
    <ul className="mt-1 w-full space-y-3">
      {moments.map((m) => (
        <li key={m.n} className="flex flex-wrap items-center gap-3 rounded-xl bg-canvas p-3">
          {m.thumb && <img src={`/api/episodes/${ep}/broll/${pid}/${m.n}/thumb`} alt="" className="h-14 w-24 rounded-md object-cover" />}
          <span className="min-w-0 flex-[999_1_240px] text-[13.5px]">
            <span className="font-semibold">{m.need}</span>
            <span className="block text-[12.5px] text-muted">At {clock(m.from_s)} in the cut, while they say “{m.words}”.{m.status === 'stand-in' ? ' A free photo stands in for now.' : ''}</span>
          </span>
          <DropClip ep={ep} pid={pid} n={m.n} label="Drop a clip here" onDone={() => qc.invalidateQueries()} />
        </li>
      ))}
    </ul>
  )
}

const STATUS: Record<string, string> = {
  found: 'Stock clip', made: 'Made with AI (paid)', supplied: 'Your clip', 'stand-in': 'Stand-in photo, waiting for your clip', waiting: 'Waiting for your clip', none: 'Nothing found yet',
}

/** In reel review: every b-roll moment, with Swap and Use my own clip. */
export function BrollList({ ep, file }: { ep: string; file: string }) {
  const pid = pidOf(file)
  const qc = useQueryClient()
  const q = useBroll(ep, pid)
  const [err, setErr] = useState('')
  const d = q.data as R | null | undefined
  if (!pid || !d || !(d.moments as R[]).length) return null
  const working = d.status?.state === 'working'
  const swap = async (n: number) => {
    setErr('')
    try { await send(`/api/episodes/${ep}/broll/${pid}/${n}/swap`); qc.invalidateQueries({ queryKey: ['broll', ep, pid] }) }
    catch (e) { setErr((e as Error).message) }
  }
  return (
    <section aria-label="B-roll" className="max-w-[640px] space-y-2 rounded-2xl border border-line bg-surface p-4 text-ink">
      <h3 className="text-[15px] font-semibold">B-roll in this reel</h3>
      {working
        ? <p role="status" className="flex items-center gap-2 text-[13px] text-muted"><Loader2 size={14} className="animate-spin" aria-hidden />Remaking the reel with your change. The video above updates in a few minutes.</p>
        : <p className="text-[13px] text-muted">Swap a picture you don't like, or use your own clip. The reel is remade by itself; nothing is cut again.</p>}
      {d.status?.state === 'failed' && <p role="alert" className="text-[13px] text-bad-fg">The last remake didn't work: {d.status.why}</p>}
      <ul className="divide-y divide-line">
        {(d.moments as R[]).map((m) => (
          <li key={m.n} className="flex flex-wrap items-center gap-3 py-2.5">
            {m.thumb ? <img src={`/api/episodes/${ep}/broll/${pid}/${m.n}/thumb?v=${encodeURIComponent(m.credit?.title || '')}`} alt="" className="h-14 w-24 rounded-md object-cover" />
              : <span className="flex h-14 w-24 items-center justify-center rounded-md bg-canvas text-[11px] text-muted">no picture</span>}
            <span className="min-w-0 flex-[1_1_220px] text-[13px]">
              <span className="font-semibold">{clock(m.from_s)} · “{m.words}”</span>
              <span className="block text-[12.5px] text-muted">{STATUS[m.status] ?? m.status}{m.from ? ` · ${m.from}` : ''}{m.kind === 'real' ? ` · needs: ${m.need}` : m.search ? ` · ${m.status === 'made' ? 'asked for' : 'searched for'} “${m.search}”` : ''}</span>
              {m.credit?.license && <span className="block text-[12px] text-muted">{m.credit.title && m.status !== 'made' ? `${m.credit.title}, ` : ''}{m.credit.author} ({m.credit.license})</span>}
            </span>
            <span className="ml-auto flex flex-wrap items-center gap-2">
            {m.swaps > 0 && <button disabled={working} onClick={() => swap(m.n)} className="inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1.5 text-[13px] font-semibold ring-1 ring-line disabled:opacity-50"><RefreshCw size={14} aria-hidden />Swap</button>}
            <DropClip ep={ep} pid={pid} n={m.n} label="Use my own clip" onDone={() => qc.invalidateQueries({ queryKey: ['broll', ep, pid] })} />
            </span>
          </li>
        ))}
      </ul>
      {err && <p role="alert" className="text-[13px] text-bad-fg">{err}</p>}
      {d.credits && <details className="text-[12.5px]"><summary className="cursor-pointer text-muted">Credits to paste in the post caption</summary>
        <pre className="mt-1 whitespace-pre-wrap rounded-lg bg-canvas p-2 font-sans">{d.credits}</pre></details>}
    </section>
  )
}
