import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Check, Copy, Film, Scissors, Sparkles } from 'lucide-react'
import { get, post, type R } from '../api'
import { Card, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'

// Compilations across episodes (backend app/crossep.py). Shashank, 2026-12-11: once there are two or more episodes,
// Podcast Brain reads their transcripts, suggests ideas several guests speak to, and makes one 10 to 12 minute
// YouTube video per idea: Himeesh asks the question, then each guest answers.

const useCompilations = () => useQuery({
  queryKey: ['compilations'], queryFn: () => get<R>('/api/compilations'),
  refetchInterval: (q) => (q.state.data?.busy ? 3000 : false),
})

function clock(s: number) {
  s = Math.round(s)
  return s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
    : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

const range = (r: R) => `${clock(r.start_ms / 1000)} to ${clock(r.end_ms / 1000)}`

function useAct() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const run = async (url: string, body?: unknown) => {
    setBusy(true); setErr(null)
    try { await post(url, body); await qc.invalidateQueries({ queryKey: ['compilations'] }) } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return { busy, err, run }
}

function Working({ text }: { text: string }) {
  return (
    <div role="status" className="flex items-center gap-2 rounded-xl bg-info-bg px-3 py-2 text-[14px] text-info-fg">
      <span aria-hidden className="h-2.5 w-2.5 rounded-full bg-wait pb-pulse" />{text}
    </div>
  )
}

function Problem({ text }: { text?: string | null }) {
  return text ? <div role="alert" className="rounded-xl bg-bad-bg px-3 py-2 text-[14px] text-bad-fg">{text}</div> : null
}

function guestName(data: R, ep: string) {
  return (data.episodes as R[]).find((e) => e.episode_id === ep)?.guest || 'Guest'
}

function Idea({ s, scanId, data, disabled }: { s: R; scanId: string; data: R; disabled: boolean }) {
  const act = useAct()
  const [open, setOpen] = useState(false)
  const made = (data.compilations as R[]).some((c) => c.from_scan === scanId && c.suggestion?.n === s.n)
  return (
    <Card data-testid={`idea-${s.n}`}>
      <div className="flex items-start justify-between gap-6">
        <div className="min-w-0">
          <h3 className="font-display text-[18px] font-bold tracking-tight">{s.title}</h3>
          {s.question && <p className="mt-1 text-[14.5px]"><span className="font-semibold">The question: </span>{s.question}</p>}
          <p className="mt-1 text-[14px] text-muted">{s.why}</p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted">
            <span>With {(s.guests as string[]).join(' and ')}</span>
            {s.minutes ? <span>About {s.minutes} minutes of material</span> : null}
            <button className="font-semibold text-accent-strong hover:underline" onClick={() => setOpen(!open)}>{open ? 'Hide the moments' : 'Show the moments'}</button>
          </div>
        </div>
        <button disabled={disabled || act.busy || made} onClick={() => act.run('/api/compilations/pick', { scan_id: scanId, n: s.n })}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50">
          {made ? <><Check size={15} aria-hidden />Picked</> : <><Film size={15} aria-hidden />Make this compilation</>}
        </button>
      </div>
      {open && (
        <ul className="mt-3 space-y-1.5 border-t border-line pt-3 text-[13.5px]">
          <li><span className="font-semibold">Opening, {s.opening.speaker || 'Himeesh'} asks</span> ({guestName(data, s.opening.episode_id)}'s episode, {range(s.opening)}): {s.opening.says}</li>
          {(s.moments as R[]).map((m, i) => (
            <li key={i}><span className="font-semibold">{guestName(data, m.episode_id)}</span> ({range(m)}): {m.says}</li>
          ))}
        </ul>
      )}
      <div className="mt-2"><Problem text={act.err} /></div>
    </Card>
  )
}

function CopyTimestamps({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button onClick={async () => { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 2000) }}
      className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-[13px] font-semibold hover:border-accent">
      {done ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}{done ? 'Copied' : 'Copy for YouTube'}
    </button>
  )
}

function Compilation({ c, data }: { c: R; data: R }) {
  const act = useAct()
  const [asking, setAsking] = useState(false)
  const [words, setWords] = useState('')
  const p = c.plan as R | null
  const working = ['planning', 'cutting'].includes(c.status)
  const cuttable = (p?.episodes as string[] | undefined)?.map((ep) => (data.episodes as R[]).find((e) => e.episode_id === ep)).filter((e) => e && !e.can_cut) || []
  return (
    <Card data-testid={`compilation-${c.number}`}>
      <div className="text-[12.5px] font-semibold uppercase tracking-wider text-muted">Compilation {c.number}</div>
      <h3 className="mt-1 font-display text-[20px] font-bold tracking-tight">{p?.title || c.suggestion?.title}</h3>
      {p?.card && <div className="text-[13.5px] text-muted">Title card: “{p.card}”</div>}
      <div className="mt-3">
        {working ? <Working text={c.message} /> : ['plan_failed', 'cut_failed'].includes(c.status) ? <Problem text={c.message} /> : <div className="text-[14px] text-muted">{c.message}</div>}
      </div>

      {c.video && (
        <video controls preload="metadata" className="mt-4 w-full rounded-xl bg-black" src={`/api/compilations/file?path=${encodeURIComponent(c.video)}`} />
      )}

      {p && (
        <>
          {p.short_reason && <p className="mt-3 rounded-xl bg-warn-bg px-3 py-2 text-[13.5px] text-warn-fg">Shorter than 10 minutes: {p.short_reason}</p>}
          <div className="mt-4 text-[13px] font-semibold uppercase tracking-wider text-muted">What's in it · {clock(p.seconds)} long</div>
          <ol className="mt-2 space-y-1.5 text-[14px]">
            <li><span className="font-semibold">The question</span>: {p.opening.speaker} in {guestName(data, p.opening.episode_id)}'s episode, {range(p.opening)}</li>
            {(p.parts as R[]).map((x, i) => (
              <li key={i}><span className="font-semibold">{x.speaker || guestName(data, x.episode_id)}</span>: {x.chapter} <span className="text-muted">({range(x)} in {guestName(data, x.episode_id)}'s episode)</span></li>
            ))}
          </ol>
          <div className="mt-4 rounded-xl bg-surface-2 p-3">
            <div className="flex items-center justify-between gap-3">
              <div className="text-[13px] font-semibold">Timestamps for the YouTube description</div>
              <CopyTimestamps text={p.youtube} />
            </div>
            <pre className="mt-2 whitespace-pre-wrap font-mono text-[12.5px]">{p.youtube}</pre>
          </div>
        </>
      )}

      {!working && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {p && (
            <button disabled={act.busy || data.busy || cuttable.length > 0} onClick={() => act.run(`/api/compilations/${c.id}/cut`)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50">
              <Scissors size={15} aria-hidden />{c.video ? 'Cut it again' : 'Cut this video'}
            </button>
          )}
          {(p || c.status === 'plan_failed') && (
            <button disabled={act.busy || data.busy} onClick={() => setAsking(!asking)} className="rounded-lg border border-line px-3.5 py-2 text-[13.5px] font-semibold hover:border-accent disabled:opacity-50">Ask for changes</button>
          )}
        </div>
      )}
      {cuttable.length > 0 && !working && (
        <p className="mt-2 text-[13.5px] text-warn-fg">It can't be cut yet. {cuttable.map((e) => `${e!.guest || e!.episode_id}'s episode: ${e!.problem}`).join(' ')}</p>
      )}
      {asking && (
        <div className="mt-3">
          <label className="text-[13px] font-semibold" htmlFor={`ch-${c.id}`}>What should change? Claude plans the cut list again with your words.</label>
          <textarea id={`ch-${c.id}`} value={words} onChange={(e) => setWords(e.target.value)} rows={3}
            className="mt-1 w-full rounded-xl border border-line bg-canvas p-2 text-[14px]" placeholder="For example: start with Dean's story about his mother, and leave out the part about manifestation." />
          <button disabled={act.busy || !words.trim()} onClick={async () => { await act.run(`/api/compilations/${c.id}/changes`, { text: words }); setWords(''); setAsking(false) }}
            className="mt-2 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-50">Send to Claude</button>
        </div>
      )}
      {(c.changes as string[] | undefined)?.length ? (
        <div className="mt-3 text-[13px] text-muted">Changes you asked for: {(c.changes as string[]).map((x) => `“${x}”`).join(' · ')}</div>
      ) : null}
      <div className="mt-2"><Problem text={act.err} /></div>
    </Card>
  )
}

export default function Compilations() {
  const q = useCompilations()
  const act = useAct()
  if (q.isLoading) return <Loading what="Reading the episodes" />
  if (q.error) return <ErrorBox error={q.error} what="compilations" />
  const d = q.data as R
  const scan = d.latest_scan as R | null
  const eps = d.episodes as R[]
  return (
    <div>
      <PageHeader title="Compilations" sub={<>One video on one idea, with every guest's view. Podcast Brain reads all the episodes' transcripts and suggests ideas two or more guests talk about. Each compilation opens on Himeesh asking the question, then the guests answer. It is made for YouTube: about {d.min_minutes} to {d.max_minutes} minutes, wide, with a title card, the guests' names and soft music (no captions on screen).</>} />

      <ol className="mb-6 grid gap-3 md:grid-cols-3" aria-label="How it works" data-testid="how-it-works">
        {[
          ['Find ideas', 'Press Find ideas. Claude reads every episode and lists ideas that two or more guests talk about.'],
          ['Pick one', 'Press Make this compilation on the idea you like. Claude puts the moments in order. Read the list; ask for changes in your own words if you want.'],
          ['Cut it', 'Press Cut this video. The finished video appears here to watch, with the timestamps ready to copy into YouTube.'],
        ].map(([t, d], i) => (
          <li key={t} className="flex gap-3 rounded-2xl border border-line bg-surface p-4">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent-soft font-display text-[14px] font-bold text-accent-strong">{i + 1}</span>
            <div><div className="text-[14.5px] font-semibold">{t}</div><div className="mt-0.5 text-[13px] text-muted">{d}</div></div>
          </li>
        ))}
      </ol>

      <Card>
        <div className="flex items-start justify-between gap-6">
          <div>
            <h2 className="font-display text-[17px] font-bold">Find compilation ideas</h2>
            <p className="mt-1 text-[14px] text-muted">
              {d.ready ? `Claude reads the transcripts of ${eps.filter((e) => e.can_find).length} episodes and suggests ideas they share. It takes a few minutes and uses your Claude plan.`
                : 'This needs two or more episodes with a finished transcript.'}
            </p>
          </div>
          <button disabled={!d.ready || d.busy || act.busy} onClick={() => act.run('/api/compilations/find')} data-testid="find-ideas"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50">
            <Sparkles size={15} aria-hidden />Find ideas across episodes
          </button>
        </div>
        <ul className="mt-3 space-y-1 text-[13.5px]">
          {eps.map((e) => (
            <li key={e.episode_id} className="flex items-start gap-2">
              <span aria-hidden className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${!e.can_find ? 'bg-stop' : e.problem ? 'bg-wait' : 'bg-go'}`} />
              <span><span className="font-semibold">{e.guest ? `${e.guest}'s episode` : 'Episode with no guest name yet'}</span>{e.problem ? `: ${e.problem}` : ': ready'}</span>
            </li>
          ))}
        </ul>
        <div className="mt-3"><Problem text={act.err} /></div>
      </Card>

      {(d.compilations as R[]).length > 0 && <H2>Your compilations</H2>}
      <div className="grid gap-4">{(d.compilations as R[]).map((c) => <Compilation key={c.id} c={c} data={d} />)}</div>

      <H2>Ideas</H2>
      {!scan && <Empty title="No ideas yet." next="Press Find ideas across episodes." />}
      {scan && (
        <div className="space-y-3">
          {scan.status === 'finding' ? <Working text={scan.message} /> : scan.status === 'failed' ? <Problem text={scan.message} /> : <div className="text-[14px] text-muted">{scan.message}</div>}
          <div className="grid gap-4">{(scan.suggestions as R[]).map((s) => <Idea key={s.n} s={s} scanId={scan.id} data={d} disabled={d.busy} />)}</div>
        </div>
      )}
      <p className="mt-6 text-[12.5px] text-muted">Finished videos are saved in the workspace folder Podcast Brain / Cross-episode Compilations.</p>
    </div>
  )
}
