import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert, FlaskConical, Hand, Play, XCircle } from 'lucide-react'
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
  const p = pl.data as R | undefined
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Run</span>} title="Run"
        sub="What the engine would do next, and what waits for you. A dry run builds the exact package an agent would get, on a throwaway copy, with no Claude usage." />
      {pl.isLoading && <Loading />}
      {pl.error && <ErrorBox error={pl.error} what="the next step" />}
      {p && (
        <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,0.8fr)] gap-6">
          <div>
            <H2>Next step</H2>
            {p.next ? (
              <Card>
                <div className="text-[12px] font-semibold uppercase tracking-wider text-accent-strong">{p.next.component}</div>
                <div className="mt-1 font-display text-[18px] font-bold">{p.next.title}</div>
                <div className="mt-1 text-[13px] text-muted">Why now: {p.next.reason}</div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <button onClick={() => runDry()} disabled={busy} className="inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-white disabled:opacity-40">
                    <FlaskConical size={16} aria-hidden /> {busy ? 'Building the package…' : 'Dry run'}
                  </button>
                  <button disabled title="Waits for your OK on the usage estimate" className="inline-flex items-center gap-2 rounded-lg border border-line px-4 py-2 text-[13.5px] font-semibold text-muted opacity-60">
                    <Play size={16} aria-hidden /> Run with Claude
                  </button>
                </div>
                <p className="mt-2 text-[12px] text-muted">Running with Claude unlocks after you approve the usage estimate.</p>
              </Card>
            ) : <Empty title="Nothing for the engine to do right now." next={p.gates.length ? 'See what waits for you on the right.' : undefined} />}
            {err && <div role="alert" className="mt-3 flex gap-2 rounded-lg bg-bad-bg px-3 py-2 text-[13px] text-bad-fg"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />{err}</div>}
            {dry && <div className="mt-4"><DryRunReport r={dry} /></div>}
            {p.steps.length > 1 && (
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
