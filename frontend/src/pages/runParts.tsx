import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Clapperboard, Pause, Play, Send, TerminalSquare } from 'lucide-react'
import { post, type R } from '../api'
import { Card, Collapse } from '../ui'

const fmtTok = (n: number) => (n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n))
const fmtTime = (t?: string) => (t ? t.replace('T', ' ').slice(0, 16) : '')
const btn = 'inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40'

function elapsed(s: number) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  return h ? `${h} h ${m} min` : `${m} min`
}

/** Start and pause the engine for this episode. It runs only the kinds of step switched on in Settings. */
export function AutoPanel({ ep }: { ep: string }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['auto', ep], queryFn: () => fetch(`/api/episodes/${ep}/engine/auto`).then((r) => r.json()),
    refetchInterval: (x) => ((x.state.data as R | undefined)?.on ? 3000 : false) })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [, tick] = useState(0)
  const s = q.data as R | undefined
  useEffect(() => { if (!s?.on) return; const t = setInterval(() => tick((n) => n + 1), 30000); return () => clearInterval(t) }, [s?.on])
  useEffect(() => { qc.invalidateQueries({ queryKey: ['engine-runs', ep] }); qc.invalidateQueries({ queryKey: ['engine-plan', ep] }) }, [s?.status_text, ep, qc])
  const go = async (what: 'start' | 'pause') => {
    setBusy(true); setErr(null)
    try { await post(`/api/episodes/${ep}/engine/auto/${what}`) } catch (x) { setErr((x as Error).message) } finally { setBusy(false); q.refetch() }
  }
  if (!s) return null
  const cap = s.token_cap as number
  return (
    <Card aria-label="Auto-run" className="mb-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 font-display text-[16px] font-bold">
            <span className={`inline-block h-2.5 w-2.5 rounded-full ${s.on ? 'animate-pulse bg-ok-fg' : 'bg-line'}`} aria-hidden />
            Auto-run is {s.on ? 'on' : 'off'}
          </div>
          <p className="mt-0.5 text-[12.5px] text-muted">
            {s.on ? `Running for ${elapsed(s.elapsed_seconds || 0)}. ` : ''}It runs only the kinds of step you switched on in <Link to="/settings" className="text-accent-strong underline">Settings</Link>, and always stops at your decisions.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right text-[12px] text-muted"><div className="font-display text-[15px] font-bold text-ink">{fmtTok(s.tokens_used || 0)}</div>tokens this episode{cap ? ` of ${fmtTok(cap)} cap` : ''}</div>
          {s.on
            ? <button onClick={() => go('pause')} disabled={busy} className="inline-flex items-center gap-2 rounded-lg border border-accent-strong px-4 py-2 text-[13.5px] font-semibold text-accent-strong"><Pause size={16} aria-hidden /> Pause</button>
            : <button onClick={() => go('start')} disabled={busy} className={btn}><Play size={16} aria-hidden /> Start auto-run</button>}
        </div>
      </div>
      {s.status_text && <p role="status" className="mt-3 text-[13.5px]">{s.status_text}</p>}
      {s.waiting_for_you && <div className="mt-2 flex gap-2 rounded-lg bg-warn-bg px-3 py-2 text-[13px] text-warn-fg"><AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden /><span><b>Waiting for you:</b> {s.waiting_for_you}</span></div>}
      {err && <p role="alert" className="mt-2 text-[13px] text-bad-fg">{err}</p>}
      {s.log?.length > 0 && <div className="mt-2"><Collapse summary={`What auto-run did (${s.log.length})`}>
        <ul className="max-h-64 space-y-1 overflow-y-auto text-[12.5px]">{[...s.log].reverse().map((l: R, i: number) => <li key={i}><span className="font-mono text-muted">{fmtTime(l.at)}</span> {l.text}</li>)}</ul>
      </Collapse></div>}
    </Card>
  )
}

/** Between the two production passes: read the script, run it, watch the output, send the evidence. */
export function ProductionPanel({ r, onChanged }: { r: R; onChanged: () => void }) {
  const p = r.production as R | undefined
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [viewing, setViewing] = useState('')
  const [read, setRead] = useState(false)
  if (!p) return null
  const act = async (url: string, body?: unknown) => {
    setBusy(true); setErr(null)
    try { await post(url, body) } catch (x) { setErr((x as Error).message) } finally { setBusy(false); onChanged() }
  }
  const ev = p.evidence as R | undefined
  return (
    <div className="mt-4 space-y-3 rounded-xl border border-line bg-canvas p-4 text-[13.5px]" aria-label="Production">
      <div className="flex items-center gap-2 font-semibold"><TerminalSquare size={16} aria-hidden /> Production script for {p.production_task_id}</div>
      {r.status === 'awaiting_execution' && (
        <>
          <p className="text-muted">Pass 1 wrote the commands. Nothing runs until you press the button. It runs with bash in <span className="font-mono text-[12px]">{p.work}</span> and writes to <span className="font-mono text-[12px]">{p.output}</span>.</p>
          <p>Programs it calls: {(p.commands as string[]).map((c) => <code key={c} className="mr-1 rounded bg-surface-2 px-1">{c}</code>)}{!p.ffmpeg && <span className="text-bad-fg"> · FFmpeg is not installed on this computer, so the script will fail.</span>}</p>
          {p.problems.length > 0 && <div role="alert" className="rounded-lg bg-bad-bg p-3 text-bad-fg"><b>The console won't run this script:</b><ul className="mt-1 list-disc pl-5">{p.problems.map((x: string) => <li key={x}>{x}</li>)}</ul>Send the component a correction instead.</div>}
          <Collapse summary="Read the execution script" defaultOpen><pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 font-mono text-[12px]">{p.scripts.execution}</pre></Collapse>
          {p.scripts.validation && <Collapse summary="Read the validation script"><pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 font-mono text-[12px]">{p.scripts.validation}</pre></Collapse>}
          {p.scripts.subtitles && <Collapse summary="Read the subtitle file"><pre className="deva max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-[12px]">{p.scripts.subtitles}</pre></Collapse>}
          <label className="flex gap-2"><input type="checkbox" checked={read} onChange={() => setRead(!read)} /> I have read the script and want the console to run it on this computer.</label>
          <button className={btn} disabled={busy || !read || p.problems.length > 0} onClick={() => act(`/api/runs/${r.run_id}/production/execute`)}><Play size={16} aria-hidden /> Run the script</button>
        </>
      )}
      {r.status === 'executing' && <p role="status">The script is running. This page updates by itself.</p>}
      {r.status === 'awaiting_viewing' && ev && (
        <>
          <p>Execution script exit code <b>{ev.exit_code}</b>{ev.validation_exit_code !== null ? <>, validation script exit code <b>{ev.validation_exit_code}</b></> : null}. A successful command is not a valid output (Doc 16 §12.2): watch it.</p>
          <ul className="space-y-1">{(ev.outputs as R[]).map((o) => (
            <li key={o.file} className="flex flex-wrap items-center gap-2"><Clapperboard size={15} aria-hidden /><span className="font-mono text-[12px]">{o.file}</span><span className="text-muted">· decode check: {o.decode_check}</span>
              <Link className="text-accent-strong underline" to={`/ep/${r.episode_id}/media?play=${encodeURIComponent(o.file)}`}>Watch</Link></li>
          ))}</ul>
          {ev.outputs.length === 0 && <p className="text-bad-fg">No output media file was made. Send the evidence anyway: pass 2 records the failure.</p>}
          {ev.frame_grabs.length > 0 && <p className="text-muted">{ev.frame_grabs.length} frame grab(s) in the work folder.</p>}
          <label className="block"><span className="mb-1 block font-semibold">Viewing checklist (what you watched, and what you saw at each cut boundary)</span>
            <textarea rows={4} value={viewing} onChange={(e) => setViewing(e.target.value)} className="w-full rounded-lg border border-line bg-surface px-3 py-2"
              placeholder="For example: Watched the whole output. CUT_0001 starts after the 95% sentence; no part of it is heard. Subtitles match the speech." /></label>
          <button className={btn} disabled={busy || viewing.trim().length < 10} onClick={() => act(`/api/runs/${r.run_id}/production/evidence`, { viewing_checklist: viewing })}><Send size={16} aria-hidden /> Send the evidence for pass 2</button>
        </>
      )}
      {err && <p role="alert" className="text-bad-fg">{err}</p>}
    </div>
  )
}
