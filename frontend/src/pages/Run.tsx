import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert, FlaskConical, Hand, Loader2, PauseCircle, Play, RotateCcw, XCircle } from 'lucide-react'
import { post, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, IdChip, Loading, PageHeader } from '../ui'
import { fmtBytes } from './Sources'

const fmtTok = (n: number) => (n >= 1000 ? `${Math.round(n / 1000)}k` : String(n))

function DryRunReport({ r }: { r: R }) {
  if (r.operator_only || !r.files) return <Card><p className="text-[14px]">{r.message}</p></Card>
  const u = r.usage_estimate
  return (
    <div className="space-y-4" aria-label="Dry run result">
      <Card>
        <div className="flex items-center gap-2 font-display text-[16px] font-bold">
          {r.ok ? <CheckCircle2 size={18} className="text-ok-fg" aria-hidden /> : <XCircle size={18} className="text-bad-fg" aria-hidden />}
          {r.ok ? 'The package is ready' : 'The package has problems'}
        </div>
        <p className="mt-1 text-[13px] text-muted">{r.message} On the copy it was {r.component} task <IdChip id={r.task_id_on_copy} link={false} />; a real run reserves its own IDs.</p>
        <ul className="mt-3 space-y-1.5 text-[13.5px]">
          {r.checks.map((c: R) => (
            <li key={c.check} className="flex gap-2">
              {c.ok ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-ok-fg" aria-label="passed" /> : <XCircle size={16} className="mt-0.5 shrink-0 text-bad-fg" aria-label="failed" />}
              <span><b>{c.check}.</b> <span className="text-muted">{c.detail}</span></span>
            </li>
          ))}
        </ul>
      </Card>
      <Card>
        <div className="mb-2 font-semibold">What the agent gets</div>
        <table className="w-full text-[13px]">
          <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted"><th className="py-1.5">File</th><th>Purpose</th><th className="text-right">Size</th><th className="text-right">About</th></tr></thead>
          <tbody>{r.files.map((f: R) => (
            <tr key={f.name} className="border-b border-line last:border-0"><td className="py-1.5 font-mono text-[12px]">{f.name}</td><td className="text-muted">{f.purpose}</td><td className="text-right">{fmtBytes(f.bytes)}</td><td className="text-right">{fmtTok(f.tokens)} tokens</td></tr>
          ))}</tbody>
        </table>
        <div className="mt-3 text-[13px]">
          <div><b>Conversation:</b> {u.turns} message{u.turns > 1 ? 's' : ''} from the console{r.web_search ? ', with web search on' : ''}.</div>
          {r.turns.length > 0 && <ol className="mt-1 list-decimal pl-5 text-muted">{['The task starter and package', ...r.turns].map((t: string, i: number) => <li key={i}>{t}</li>)}</ol>}
          <div className="mt-2"><b>Reserved on the copy:</b> {Object.entries(r.reservations).map(([p, v]) => `${p} ${v}`).join(' · ')}</div>
        </div>
      </Card>
      <Card>
        <div className="mb-1 font-semibold">Rough size of this task</div>
        <p className="text-[13px] text-muted">{u.note}</p>
        <div className="mt-2 grid grid-cols-3 gap-3 text-[13px]">
          <div className="rounded-lg bg-surface-2 p-3"><div className="font-mono text-[18px] font-semibold">{fmtTok(u.always_sent)}</div>always sent (instructions, prompt, starter)</div>
          <div className="rounded-lg bg-surface-2 p-3"><div className="font-mono text-[18px] font-semibold">{fmtTok(u.package_files_if_all_read)}</div>package files, if all were read</div>
          <div className="rounded-lg bg-surface-2 p-3"><div className="font-mono text-[18px] font-semibold">{fmtTok(u.project_knowledge_if_all_read)}</div>Project Knowledge, if all were read</div>
        </div>
      </Card>
      <Card>
        <Collapse summary="Show the filled task starter">
          <pre className="deva max-h-[520px] overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-[12px]">{r.starter}</pre>
        </Collapse>
        <div className="mt-2"><Collapse summary="Show the toolkit steps run on the copy">
          <div className="space-y-2">{r.steps.map((s: R, i: number) => (
            <div key={i} className="text-[12px]"><div className="font-mono">{s.exit_code === 0 ? '✓' : '✗'} {s.command}</div><pre className="whitespace-pre-wrap text-muted">{s.output}</pre></div>
          ))}</div>
        </Collapse></div>
      </Card>
    </div>
  )
}

const OPEN = ['starting', 'running', 'paused_limit', 'interrupted', 'failed_turn', 'needs_you', 'no_json', 'replied']
const STATUS: Record<string, { label: string; tone: 'run' | 'ok' | 'warn' | 'bad' }> = {
  starting: { label: 'Getting ready', tone: 'run' },
  running: { label: 'Running', tone: 'run' },
  paused_limit: { label: 'Paused: plan limit reached', tone: 'warn' },
  interrupted: { label: 'Stopped when the console closed', tone: 'warn' },
  failed_turn: { label: 'Stopped: Claude reported a problem', tone: 'bad' },
  needs_you: { label: 'Needs you', tone: 'warn' },
  no_json: { label: 'Reply is missing its JSON', tone: 'warn' },
  replied: { label: 'Replies received, ready to merge', tone: 'ok' },
  failed: { label: "Didn't start", tone: 'bad' },
}
const TONE = { run: 'bg-accent-soft text-accent-strong', ok: 'bg-ok-bg text-ok-fg', warn: 'bg-warn-bg text-warn-fg', bad: 'bg-bad-bg text-bad-fg' }
const fmtTime = (t?: string) => (t ? t.replace('T', ' ').slice(0, 16) : '')

function Usage({ u }: { u: R }) {
  const read = u.input_tokens + u.cache_creation_input_tokens + u.cache_read_input_tokens
  return (
    <div className="mt-3 grid grid-cols-3 gap-2 text-[12.5px]">
      <div className="rounded-lg bg-canvas p-2"><div className="font-display text-[16px] font-bold">{fmtTok(read)}</div>tokens read{u.cache_read_input_tokens ? ` (${fmtTok(u.cache_read_input_tokens)} reused)` : ''}</div>
      <div className="rounded-lg bg-canvas p-2"><div className="font-display text-[16px] font-bold">{fmtTok(u.output_tokens)}</div>tokens written</div>
      <div className="rounded-lg bg-canvas p-2"><div className="font-display text-[16px] font-bold">{u.calls}</div>calls to Claude</div>
    </div>
  )
}

function RunCard({ r, onResume, busy }: { r: R; onResume: () => void; busy: boolean }) {
  const st = STATUS[r.status] ?? { label: r.status, tone: 'warn' as const }
  const canResume = ['paused_limit', 'interrupted', 'failed_turn'].includes(r.status)
  return (
    <Card aria-label="Current task">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[12px] font-semibold uppercase tracking-wider text-accent-strong">{r.component}</div>
          <div className="mt-1 font-display text-[18px] font-bold">{r.step?.title} {r.task_id && <IdChip id={r.task_id} />}</div>
        </div>
        <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-semibold ${TONE[st.tone]}`}>
          {st.tone === 'run' && <Loader2 size={13} className="animate-spin" aria-hidden />}
          {r.status === 'paused_limit' && <PauseCircle size={13} aria-hidden />}{st.label}
        </span>
      </div>
      <p role="status" className="mt-2 text-[13.5px]">{r.message}</p>
      {r.status === 'paused_limit' && r.reset_hint && <p className="mt-1 text-[13px] text-muted">Claude says the limit resets: {fmtTime(r.reset_hint)}</p>}
      {r.turns_total ? <p className="mt-1 text-[12.5px] text-muted">Messages answered: {r.turns_sent} of {r.turns_total}{r.batch_turns ? ` (Step 3 batch ${r.batch_turns + 1})` : ''} · started {fmtTime(r.started_at)}</p> : null}
      {r.usage?.calls > 0 && <Usage u={r.usage} />}
      {r.replies?.length > 0 && (
        <ul className="mt-3 space-y-1 text-[12.5px]">{r.replies.map((x: R) => (
          <li key={x.n} className="flex gap-2"><CheckCircle2 size={14} className="mt-0.5 text-ok-fg" aria-hidden />
            <span>Reply {x.n} stored as <span className="font-mono">reply_{String(x.n).padStart(2, '0')}.md</span> · {x.json_found ? 'JSON found' : 'no JSON block'}{x.stale ? ' · based on an older EID' : ''} · {fmtTime(x.at)}</span></li>
        ))}</ul>
      )}
      {canResume && (
        <button onClick={onResume} disabled={busy} className="mt-4 inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-white disabled:opacity-40">
          <RotateCcw size={16} aria-hidden /> Resume
        </button>
      )}
      {r.toolkit_steps && <div className="mt-3"><Collapse summary="Show the toolkit steps"><div className="space-y-2">{r.toolkit_steps.map((s: R, i: number) => (
        <div key={i} className="text-[12px]"><div className="font-mono">{s.exit_code === 0 ? '✓' : '✗'} {s.command}</div><pre className="whitespace-pre-wrap text-muted">{s.output}</pre></div>
      ))}</div></Collapse></div>}
    </Card>
  )
}

export default function Run() {
  const { ep = '' } = useParams()
  const pl = useQuery({ queryKey: ['engine-plan', ep], queryFn: () => fetch(`/api/episodes/${ep}/engine/plan`).then((r) => r.json()) })
  const [dry, setDry] = useState<R | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const runDry = async (step?: R) => {
    setBusy(true); setErr(null); setDry(null)
    try { setDry(await post<R>(`/api/episodes/${ep}/engine/dry-run`, step ? { step } : {})) } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  const qc = useQueryClient()
  const runs = useQuery({
    queryKey: ['engine-runs', ep], queryFn: () => fetch(`/api/episodes/${ep}/engine/runs`).then((r) => r.json()),
    refetchInterval: (q) => ((q.state.data as R[] | undefined)?.some((r) => r.status === 'running' || r.status === 'starting') ? 1500 : false),
  })
  const cl = useQuery({ queryKey: ['engine-claude'], queryFn: () => fetch('/api/engine/claude').then((r) => r.json()) })
  const [confirming, setConfirming] = useState(false)
  const refresh = () => { qc.invalidateQueries({ queryKey: ['engine-runs', ep] }); qc.invalidateQueries({ queryKey: ['engine-plan', ep] }) }
  const act = async (url: string, body?: unknown) => {
    setBusy(true); setErr(null)
    try { await post<R>(url, body) ; setConfirming(false); setDry(null) } catch (x) { setErr((x as Error).message) } finally { setBusy(false); refresh() }
  }
  const all = (runs.data as R[] | undefined) ?? []
  const open = all.find((r) => OPEN.includes(r.status))
  const earlier = all.filter((r) => r !== open)
  const claude = cl.data as R | undefined
  const p = pl.data as R | undefined
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Run</span>} title="Run"
        sub="What the engine would do next, and what waits for you. A dry run builds the exact package an agent would get, on a throwaway copy, with no Claude usage. Run with Claude uses your Claude plan." />
      {pl.isLoading && <Loading />}
      {pl.error && <ErrorBox error={pl.error} what="the next step" />}
      {p && (
        <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,0.8fr)] gap-6">
          <div>
            {open && (<><H2>Current task</H2><RunCard r={open} busy={busy} onResume={() => act(`/api/runs/${open.run_id}/resume`)} /></>)}
            {!open && <H2>Next step</H2>}
            {open ? null : p.next ? (
              <Card>
                <div className="text-[12px] font-semibold uppercase tracking-wider text-accent-strong">{p.next.component}</div>
                <div className="mt-1 font-display text-[18px] font-bold">{p.next.title}</div>
                <div className="mt-1 text-[13px] text-muted">Why now: {p.next.reason}</div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <button onClick={() => runDry()} disabled={busy} className="inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-white disabled:opacity-40">
                    <FlaskConical size={16} aria-hidden /> {busy ? 'Building the package…' : 'Dry run'}
                  </button>
                  <button onClick={() => setConfirming(true)} disabled={busy || !claude?.installed || confirming}
                    className="inline-flex items-center gap-2 rounded-lg border border-accent-strong px-4 py-2 text-[13.5px] font-semibold text-accent-strong disabled:border-line disabled:text-muted disabled:opacity-60">
                    <Play size={16} aria-hidden /> Run with Claude
                  </button>
                </div>
                {claude && !claude.installed && <p className="mt-2 text-[12.5px] text-muted">Claude Code isn't installed on this computer, so runs are off. Install it and sign in with your Claude account (see the README).</p>}
                {claude?.installed && !confirming && <p className="mt-2 text-[12px] text-muted">Uses your Claude plan through Claude Code{claude.version ? ` (${claude.version})` : ''}. One task at a time.</p>}
                {confirming && (
                  <div className="mt-4 rounded-lg border border-line bg-canvas p-4 text-[13.5px]" aria-label="Confirm run">
                    <p className="font-semibold">Run this task with Claude?</p>
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-[13px]">
                      <li>The console reserves a task ID and IDs in the real workspace, checkpoints it, and builds the package.</li>
                      <li>Claude reads the package in a read-only folder and replies. Each reply is stored in the task's IN folder.</li>
                      <li>This uses your Claude plan. If the plan limit is reached, the task pauses and you can resume after the reset.</li>
                      <li>Nothing is merged into the EID. Merging is a separate step you confirm.</li>
                    </ul>
                    <div className="mt-3 flex gap-2">
                      <button onClick={() => act(`/api/episodes/${ep}/engine/run`, { step: p.next })} disabled={busy} className="rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-white disabled:opacity-40">{busy ? 'Starting…' : 'Start the run'}</button>
                      <button onClick={() => setConfirming(false)} className="rounded-lg border border-line px-4 py-2 text-[13.5px]">Cancel</button>
                    </div>
                  </div>
                )}
              </Card>
            ) : <Empty title="Nothing for the engine to do right now." next={p.gates.length ? 'See what waits for you on the right.' : undefined} />}
            {err && <div role="alert" className="mt-3 flex gap-2 rounded-lg bg-bad-bg px-3 py-2 text-[13px] text-bad-fg"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />{err}</div>}
            {dry && <div className="mt-4"><DryRunReport r={dry} /></div>}
            {earlier.length > 0 && (
              <>
                <H2>Earlier runs</H2>
                <div className="space-y-2">{earlier.map((r) => (
                  <Card key={r.run_id} className="p-4 text-[13px]">
                    <div className="font-semibold">{r.component} {r.task_id && <IdChip id={r.task_id} />} · {STATUS[r.status]?.label ?? r.status}</div>
                    <div className="mt-1 text-muted">{r.message}</div>
                  </Card>
                ))}</div>
              </>
            )}
            {!open && p.steps.length > 1 && (
              <>
                <H2>Also ready</H2>
                <div className="space-y-2">{p.steps.slice(1).map((s: R, i: number) => (
                  <Card key={i} className="flex items-center justify-between gap-3 p-4">
                    <div><div className="text-[14px] font-semibold">{s.title}</div><div className="text-[12.5px] text-muted">{s.component} · {s.reason}</div></div>
                    {s.needs_agent && <button onClick={() => runDry(s)} disabled={busy} className="shrink-0 rounded-lg border border-line px-3 py-1.5 text-[12.5px] hover:border-accent">Dry run</button>}
                  </Card>
                ))}</div>
              </>
            )}
          </div>
          <div>
            <H2>Waiting on you</H2>
            {p.gates.length === 0 ? <Empty title="Nothing is waiting on you." /> : (
              <div className="space-y-2">{p.gates.map((g: R, i: number) => (
                <Card key={i} className="p-4">
                  <div className="flex gap-2 text-[14px] font-semibold"><Hand size={16} className="mt-0.5 shrink-0 text-warn-fg" aria-hidden />{g.title}</div>
                  <div className="mt-1 text-[12.5px] text-muted">{g.reason}</div>
                  <div className="mt-1 text-[12px] text-muted">Holds back: {g.blocks}</div>
                </Card>
              ))}</div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
