import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert, FlaskConical, Hand, Loader2, PauseCircle, Play, RotateCcw, XCircle } from 'lucide-react'
import { post, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, IdChip, Loading, PageHeader } from '../ui'
import { ActionDialog } from '../ActionDialog'
import { ApprovalAction, QuotePickAction, StatusWriteAction, TranscriptAcceptAction } from '../actionForms'
import { AutoPanel, ProductionPanel } from './runParts'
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

const OPEN = ['starting', 'running', 'paused_limit', 'interrupted', 'failed_turn', 'needs_you', 'no_json', 'replied', 'awaiting_execution', 'executing', 'awaiting_viewing']
const BUSY = ['starting', 'running', 'executing']
const STATUS: Record<string, { label: string; tone: 'run' | 'ok' | 'warn' | 'bad' }> = {
  starting: { label: 'Getting ready', tone: 'run' },
  running: { label: 'Running', tone: 'run' },
  paused_limit: { label: 'Paused: plan limit reached', tone: 'warn' },
  interrupted: { label: 'Stopped when the console closed', tone: 'warn' },
  failed_turn: { label: 'Stopped: Claude reported a problem', tone: 'bad' },
  needs_you: { label: 'Needs you', tone: 'warn' },
  no_json: { label: 'Reply is missing its JSON', tone: 'warn' },
  replied: { label: 'Replies received, ready to merge', tone: 'ok' },
  merged: { label: 'Merged', tone: 'ok' },
  failed: { label: "Didn't start", tone: 'bad' },
  awaiting_execution: { label: 'Script waits for you', tone: 'warn' },
  executing: { label: 'Running the script', tone: 'run' },
  awaiting_viewing: { label: 'Watch the output', tone: 'warn' },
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

function MergeAction({ ep, run, onOpen, onClose }: { ep: string; run: R; onOpen: () => void; onClose: () => void }) {
  const [open, setOpen] = useState(false)
  const info = useQuery({ queryKey: ['merge-info', run.run_id], enabled: open,
    queryFn: () => fetch(`/api/episodes/${ep}/engine/runs/${run.run_id}/merge-info`).then(async (r) => { const d = await r.json(); if (!r.ok) throw new Error(d.detail); return d }) })
  const [reject, setReject] = useState<Record<string, string>>({})
  const [apply, setApply] = useState<string[] | null>(null)
  const [conv, setConv] = useState<'G24' | 'OTHER' | ''>('')
  const d = info.data as R | undefined
  const applyNow = apply ?? (d ? (d.requests as R[]).filter((x) => x.can_apply).map((x) => x.key) : [])
  const needsConv = d && !d.convention
  const valid = !!d && !d.conflicts.length && !Object.keys(d.unknown).length && Object.values(reject).every((v) => v.trim()) && (!needsConv || conv === 'G24')
  return (
    <>
      {run.status === 'replied' && <button onClick={() => { setReject({}); setApply(null); setConv(''); setOpen(true); onOpen() }} className="mt-4 inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent">
        Review and merge…
      </button>}
      <ActionDialog ep={ep} action="merge_task" title={`Merge ${run.task_id} into the dossier`} open={open} onClose={() => { setOpen(false); onClose() }} valid={valid}
        params={{ run_id: run.run_id, reject, apply_requests: applyNow, ...(needsConv && conv === 'G24' ? { convention: 'G24' } : {}) }}>
        {info.isLoading && <Loading />}
        {info.error && <ErrorBox error={info.error} what="the task's replies" />}
        {d && (
          <div className="space-y-5 text-[13.5px]">
            <p className="text-muted">{d.component} returned {d.files.length} reply file(s) with {d.records.length} record(s). Untick a record to reject it; a reason is required and is logged. Nothing is written until you confirm the preview.</p>
            {d.conflicts.length > 0 && <div role="alert" className="rounded-xl bg-bad-bg p-3 text-bad-fg"><div className="font-semibold">Two replies disagree, so this can't be merged yet.</div><ul className="mt-1 list-disc pl-5">{d.conflicts.map((c: string) => <li key={c}>{c}</li>)}</ul></div>}
            {Object.keys(d.unknown).length > 0 && <div role="alert" className="rounded-xl bg-warn-bg p-3 text-warn-fg">The replies hold parts the console can't merge yet: {Object.entries(d.unknown).map(([k, n]) => `${k} (${n})`).join(', ')}.</div>}
            {needsConv && (
              <fieldset className="rounded-xl border border-accent p-4" aria-label="Versioning convention">
                <legend className="px-1 font-semibold">First, choose a versioning convention for {ep}</legend>
                <p className="mb-2 text-[13px] text-muted">This is asked once per episode, before its first status change, and your answer goes into its decision log.</p>
                <label className="flex gap-2"><input type="radio" checked={conv === 'G24'} onChange={() => setConv('G24')} />
                  <span><b>Same as EP_0001 (G-24).</b> Only content changes raise a record's version number. Status changes, links and derived fields don't. This kept QC scoring valid in EP_0001.</span></label>
                <label className="mt-2 flex gap-2"><input type="radio" checked={conv === 'OTHER'} onChange={() => setConv('OTHER')} />
                  <span><b>Something else.</b> Tell Claude which convention you want. Merging waits until then.</span></label>
              </fieldset>
            )}
            <section>
              <h3 className="mb-2 font-semibold">Records</h3>
              <div className="max-h-[38vh] space-y-1 overflow-y-auto">{(d.records as R[]).map((x) => {
                const rej = x.object_id in reject
                return (
                  <div key={x.object_id} className="rounded-lg border border-line px-3 py-2">
                    <label className="flex items-center gap-2"><input type="checkbox" checked={!rej} onChange={() => setReject((r) => { const n = { ...r }; if (rej) delete n[x.object_id]; else n[x.object_id] = ''; return n })} />
                      <IdChip id={x.object_id} link={false} /><span className="text-[12.5px] text-muted">{String(x.object_type).toLowerCase().replace(/_/g, ' ')}{x.action ? ` · ${x.action === 'NEW' ? 'new' : 'update'}` : ''} · from {x.from}{x.revised_from ? ` (Claude's final version; replaces the one in ${x.revised_from})` : ''}</span></label>
                    {rej && <input aria-label={`Reason for rejecting ${x.object_id}`} value={reject[x.object_id]} onChange={(e) => setReject((r) => ({ ...r, [x.object_id]: e.target.value }))}
                      placeholder="Why this record is rejected (required)" className="mt-2 w-full rounded-md border border-line bg-surface px-2 py-1.5 text-[13px]" />}
                  </div>
                )
              })}</div>
            </section>
            {d.requests.length > 0 && (
              <section>
                <h3 className="mb-2 font-semibold">Requests in the replies</h3>
                {(d.requests as R[]).map((q) => (
                  <label key={q.key} className="flex gap-2 py-1">
                    <input type="checkbox" disabled={!q.can_apply} checked={applyNow.includes(q.key)} onChange={() => setApply(applyNow.includes(q.key) ? applyNow.filter((k) => k !== q.key) : [...applyNow, q.key])} />
                    <span>{q.label} <span className="text-muted">({q.items} item{q.items === 1 ? '' : 's'})</span></span>
                  </label>
                ))}
              </section>
            )}
          </div>
        )}
      </ActionDialog>
    </>
  )
}

function RunCard({ r, onResume, onCorrect, onChanged, busy, onMerging }: { r: R; onResume: () => void; onCorrect: () => void; onChanged: () => void; busy: boolean; onMerging: (id: string | null) => void }) {
  const st = STATUS[r.status] ?? { label: r.status, tone: 'warn' as const }
  const canResume = ['paused_limit', 'interrupted', 'failed_turn'].includes(r.status)
  return (
    <Card aria-label="Current task">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[12px] font-semibold uppercase tracking-wider text-accent-strong">{r.component}</div>
          <div className="mt-1 font-display text-[18px] font-bold">{r.step?.title} {r.task_id && <Link to={`/ep/${r.episode_id}/tasks/${r.task_id}`} title="Open the task's details"><IdChip id={r.task_id} link={false} /></Link>}</div>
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
      {(r.status === 'replied' || r.status === 'merged') && <MergeAction ep={r.episode_id} run={r} onOpen={() => onMerging(r.run_id)} onClose={() => onMerging(null)} />}
      <ProductionPanel r={r} onChanged={onChanged} />
      {r.status === 'no_json' && !r.corrections && (
        <button onClick={onCorrect} disabled={busy} className="mt-4 inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40">
          Send the correction message
        </button>
      )}
      {r.defect_id && <p className="mt-2 text-[13px]">Logged as <b>{r.defect_id}</b> in the <Link className="text-accent-strong underline" to={`/ep/${r.episode_id}/logs`}>defect log</Link>.</p>}
      {canResume && (
        <button onClick={onResume} disabled={busy} className="mt-4 inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40">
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
    refetchInterval: (q) => ((q.state.data as R[] | undefined)?.some((r) => BUSY.includes(r.status)) ? 1500 : false),
  })
  const cl = useQuery({ queryKey: ['engine-claude'], queryFn: () => fetch('/api/engine/claude').then((r) => r.json()) })
  const [confirming, setConfirming] = useState(false)
  const refresh = () => { qc.invalidateQueries({ queryKey: ['engine-runs', ep] }); qc.invalidateQueries({ queryKey: ['engine-plan', ep] }) }
  const act = async (url: string, body?: unknown) => {
    setBusy(true); setErr(null)
    try { await post<R>(url, body) ; setConfirming(false); setDry(null) } catch (x) { setErr((x as Error).message) } finally { setBusy(false); refresh() }
  }
  const all = (runs.data as R[] | undefined) ?? []
  const [merging, setMerging] = useState<string | null>(null)
  const open = all.find((r) => r.run_id === merging) ?? all.find((r) => OPEN.includes(r.status))
  const earlier = all.filter((r) => r !== open)
  const claude = cl.data as R | undefined
  const p = pl.data as R | undefined
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Run</span>} title="Run"
        sub="What the engine would do next, and what waits for you. A dry run builds the exact package an agent would get, on a throwaway copy, with no Claude usage. Run with Claude uses your Claude plan." />
      {pl.isLoading && <Loading />}
      {pl.error && <ErrorBox error={pl.error} what="the next step" />}
      {p && <AutoPanel ep={ep} />}
      {p && (
        <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,0.8fr)] gap-6">
          <div>
            {open && (<><H2>Current task</H2><RunCard r={open} busy={busy} onMerging={setMerging} onResume={() => act(`/api/runs/${open.run_id}/resume`)} onCorrect={() => act(`/api/runs/${open.run_id}/correct`)} onChanged={refresh} /></>)}
            {!open && <H2>Next step</H2>}
            {open ? null : p.next ? (
              <Card>
                <div className="text-[12px] font-semibold uppercase tracking-wider text-accent-strong">{p.next.component}</div>
                <div className="mt-1 font-display text-[18px] font-bold">{p.next.title}</div>
                <div className="mt-1 text-[13px] text-muted">Why now: {p.next.reason}</div>
                {!p.next.needs_agent ? <StatusWriteAction ep={ep} title={p.next.title} /> : <>
                <div className="mt-4 flex flex-wrap gap-2">
                  <button onClick={() => runDry()} disabled={busy} className="inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40">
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
                      <button onClick={() => act(`/api/episodes/${ep}/engine/run`, { step: p.next })} disabled={busy} className="rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40">{busy ? 'Starting…' : 'Start the run'}</button>
                      <button onClick={() => setConfirming(false)} className="rounded-lg border border-line px-4 py-2 text-[13.5px]">Cancel</button>
                    </div>
                  </div>
                )}
                </>}
              </Card>
            ) : <Empty title="Nothing for the engine to do right now." next={p.gates.length ? 'See what waits for you on the right.' : undefined} />}
            {err && <div role="alert" className="mt-3 flex gap-2 rounded-lg bg-bad-bg px-3 py-2 text-[13px] text-bad-fg"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />{err}</div>}
            {dry && <div className="mt-4"><DryRunReport r={dry} /></div>}
            {earlier.length > 0 && (
              <>
                <H2>Earlier runs</H2>
                <div className="space-y-2">{earlier.map((r) => (
                  <Card key={r.run_id} className="p-4 text-[13px]">
                    <div className="font-semibold">{r.component} {r.task_id && <Link to={`/ep/${ep}/tasks/${r.task_id}`}><IdChip id={r.task_id} link={false} /></Link>} · {STATUS[r.status]?.label ?? r.status}</div>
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
                  {g.kind === 'TRANSCRIPT_ACCEPTANCE' && <TranscriptAcceptAction ep={ep} />}
                  {g.kind === 'QUOTE_PICK' && i === p.gates.findIndex((x: R) => x.kind === 'QUOTE_PICK') && <QuotePickAction ep={ep} onDone={refresh} />}
                  {g.kind === 'APPROVAL' && g.targets?.object_id && <div className="mt-3"><ApprovalAction ep={ep} objectId={g.targets.object_id} type={g.targets.approval_type} label={g.targets.approval_type === 'PRODUCTION' ? 'Approve for production…' : 'Accept…'} /></div>}
                  {g.targets?.media && <Link to={`/ep/${ep}/media`} className="mt-3 inline-block text-[13px] font-semibold text-accent-strong underline">Upload the media</Link>}
                </Card>
              ))}</div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
