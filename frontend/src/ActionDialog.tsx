import { clsx } from 'clsx'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert, X } from 'lucide-react'
import type { R } from './api'
import { IdChip, Status, Verbatim } from './ui'
import { plainError, useExpert } from './mode'

async function postJson(url: string, body: unknown) {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || `${res.status} ${res.statusText}`)
  return data
}

function show(v: unknown) {
  if (v == null) return 'none'
  return typeof v === 'string' ? v : JSON.stringify(v, null, 2)
}

function Counts({ before, after }: { before: R; after: R }) {
  const rows: [string, string][] = [['errors', 'Cross-record errors'], ['base_errors', 'Base schema errors'], ['prototype_errors', 'Prototype errors'], ['warnings', 'Warnings'], ['unresolved', 'Unresolved']]
  return (
    <table className="text-[13px]">
      <tbody>{rows.map(([k, label]) => (
        <tr key={k}><td className="pr-4 text-muted">{label}</td><td className="font-mono">{before[k]}</td><td className="px-2 text-muted">→</td>
          <td className={clsx('font-mono font-semibold', after[k] > before[k] && (k.includes('error') ? 'text-bad-fg' : 'text-warn-fg'), after[k] < before[k] && 'text-ok-fg')}>{after[k]}</td></tr>
      ))}</tbody>
    </table>
  )
}

/**
 * Preview → Confirm → Run → Report. The form is supplied by the caller; this dialog
 * never sends anything that writes until the editor presses the confirm button.
 */
export function ActionDialog({ ep, action, title, open, onClose, children, params, valid = true }: {
  ep: string; action: string; title: string; open: boolean; onClose: () => void; children: ReactNode; params: R; valid?: boolean
}) {
  const qc = useQueryClient()
  const expert = useExpert()
  const [stage, setStage] = useState<'form' | 'preview' | 'running' | 'report'>('form')
  const [preview, setPreview] = useState<R | null>(null)
  const [report, setReport] = useState<R | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) { setStage('form'); setPreview(null); setReport(null); setError(null); d.showModal() }
    if (!open && d.open) d.close()
  }, [open])

  async function doPreview() {
    setBusy(true); setError(null)
    try { setPreview(await postJson(`/api/episodes/${ep}/actions/${action}/preview`, params)); setStage('preview') } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function doConfirm() {
    setStage('running'); setError(null)
    try {
      const r = await postJson(`/api/episodes/${ep}/actions/confirm`, { preview_id: preview!.preview_id })
      setReport(r); setStage('report')
      await qc.invalidateQueries()
    } catch (e) { setError((e as Error).message); setStage('preview') }
  }

  return (
    <dialog ref={ref} onClose={onClose} className="m-auto w-[min(860px,92vw)] rounded-2xl border border-line bg-surface p-0 text-ink backdrop:bg-black/40">
      <div className="flex items-center justify-between border-b border-line px-6 py-4">
        <div>
          <div className="font-display text-[18px] font-bold">{title}</div>
          <ol className="mt-1 flex gap-3 text-[12px]">
            {['1 Choose', '2 Preview', '3 Confirm and run', '4 Report'].map((s, i) => {
              const at = { form: 0, preview: 1, running: 2, report: 3 }[stage]
              return <li key={s} className={clsx(i === at ? 'font-semibold text-accent-strong' : i < at ? 'text-ok-fg' : 'text-muted')}>{s}</li>
            })}
          </ol>
        </div>
        <button onClick={onClose} aria-label="Close" className="rounded-md p-1 text-muted hover:bg-surface-2"><X size={18} /></button>
      </div>
      <div className="max-h-[70vh] overflow-y-auto px-6 py-5">
        {error && <div role="alert" className="mb-4 rounded-xl bg-bad-bg px-4 py-3 text-[13.5px] text-bad-fg">{plainError(error, expert)}</div>}
        {stage === 'form' && children}
        {(stage === 'preview' || stage === 'running') && preview && <PreviewView p={preview} />}
        {stage === 'report' && report && <ReportView r={report} />}
      </div>
      <div className="flex items-center justify-end gap-2 border-t border-line px-6 py-3">
        {stage === 'form' && <>
          <button onClick={onClose} className="rounded-lg px-3.5 py-2 text-[13.5px] font-medium text-muted hover:bg-surface-2">Cancel</button>
          <button onClick={doPreview} disabled={!valid || busy} className="rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-50">{busy ? 'Building preview…' : 'Preview the change'}</button>
        </>}
        {stage === 'preview' && preview && <>
          <span className="mr-auto text-[12.5px] text-muted">Nothing has been written yet.</span>
          <button onClick={() => setStage('form')} className="rounded-lg px-3.5 py-2 text-[13.5px] font-medium text-muted hover:bg-surface-2">Back</button>
          <button onClick={doConfirm} disabled={!preview.can_confirm} className="rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-50">
            Confirm and store EID v{String(preview.new_eid_version).padStart(4, '0')}
          </button>
        </>}
        {stage === 'running' && <span className="text-[13.5px] text-muted" role="status">Running the write sequence…</span>}
        {stage === 'report' && <button onClick={onClose} className="rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent">Done</button>}
      </div>
    </dialog>
  )
}

function PreviewView({ p }: { p: R }) {
  const v = p.validation
  return (
    <div className="space-y-5 text-[13.5px]">
      <div className="rounded-xl bg-accent-soft px-4 py-3"><div className="font-semibold">{p.summary}</div>
        <div className="mt-1 text-[12.5px] text-muted">Stored as EID v{String(p.new_eid_version).padStart(4, '0')} at {p.timestamp_preview} (Asia/Kolkata clock; the final time is read again when you confirm).</div></div>
      {p.merge && (
        <section aria-label="Proposal check">
          <h3 className="mb-2 font-semibold">Proposal check (validate_eid.py --proposal)</h3>
          <ul className="space-y-1">{Object.entries(p.merge.rules as Record<string, string>).map(([n, st]) => (
            <li key={n} className="flex items-center gap-2"><span className="w-16 text-muted">Rule {n}</span><Status value={st} />
              <span className="text-[12.5px] text-muted">{{ '22': 'no derived fields written by the agent', '28': 'no stale versions or ID collisions', '44': 'verification fields changed only by the Verification Function' }[n]}</span></li>
          ))}</ul>
          {p.merge.merge_output && <pre className="mt-2 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-2 text-[12px]">{p.merge.merge_output}</pre>}
        </section>
      )}
      <section>
        <h3 className="mb-2 font-semibold">Records that change</h3>
        <div className="space-y-2">{(p.changes as R[]).map((c, i) => (
          <div key={i} className="rounded-xl border border-line p-3">
            <div className="flex items-center gap-2"><IdChip id={c.object_id} link={false} /><span className="font-mono text-[12px]">{c.field}</span>{c.object_version != null && !String(c.field).startsWith('(') && <span className="text-[12px] text-muted">v{c.object_version} (unchanged, G-24)</span>}</div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <pre className="deva overflow-auto whitespace-pre-wrap rounded-lg bg-bad-bg/60 p-2 text-[12px]">{show(c.before)}</pre>
              <pre className="deva overflow-auto whitespace-pre-wrap rounded-lg bg-ok-bg/60 p-2 text-[12px]">{show(c.after)}</pre>
            </div>
          </div>
        ))}</div>
        {p.derived_proposals?.length > 0 && <div className="mt-2 text-[12.5px] text-muted">The validator also recomputes {p.derived_proposals.length} derived field(s) ({[...new Set((p.derived_proposals as R[]).map((d) => `${d.object_id} ${d.field}`))].join(', ')}). They are accepted and logged in an activity entry, as was done for EP_0001.</div>}
      </section>
      <section>
        <h3 className="mb-2 font-semibold">IDs to reserve</h3>
        <ul className="space-y-1">{Object.entries(p.ids_to_reserve as Record<string, R>).map(([k, b]) => <li key={k}><span className="font-mono">{b.first}{b.count > 1 && `–${b.last}`}</span> <span className="text-muted">({b.count} {k === 'APR' ? 'approval' : 'activity entry'}{b.count > 1 ? (k === 'APR' ? 's' : ' IDs') : ''})</span></li>)}</ul>
      </section>
      <section>
        <h3 className="mb-2 font-semibold">Validation of the candidate (validate_eid.py --previous)</h3>
        <Counts before={v.before} after={v.counts} />
        {v.new_problems.length > 0 ? (
          <div className="mt-3 rounded-xl bg-bad-bg p-3 text-bad-fg"><div className="font-semibold">{p.blocked_reason}</div>
            <ul className="mt-1 list-disc pl-5">{(v.new_problems as R[]).map((e, i) => <li key={i}>{e.layer} rule {String(e.rule)} on {e.object}: {e.message}</li>)}</ul></div>
        ) : <div className="mt-2 flex items-center gap-1.5 text-ok-fg"><CheckCircle2 size={15} aria-hidden /> No new errors. Existing known errors stay as they were.</div>}
      </section>
      {p.decisions?.length > 0 && <section><h3 className="mb-1 font-semibold">Decision log row</h3>{(p.decisions as R[]).map((d, i) => <div key={i} className="text-muted"><Verbatim text={d.decision} /></div>)}</section>}
    </div>
  )
}

function ReportView({ r }: { r: R }) {
  return (
    <div className="space-y-4 text-[13.5px]">
      <div className={clsx('flex items-center gap-2 rounded-xl px-4 py-3 font-semibold', r.ok ? 'bg-ok-bg text-ok-fg' : 'bg-bad-bg text-bad-fg')}>
        {r.ok ? <CheckCircle2 size={18} aria-hidden /> : <CircleAlert size={18} aria-hidden />}{r.message}
      </div>
      {r.problems && <ul className="list-disc pl-5 text-bad-fg">{(r.problems as R[]).map((e, i) => <li key={i}>{e.layer} rule {String(e.rule)} on {e.object}: {e.message}</li>)}</ul>}
      <ol className="space-y-2">{(r.steps as R[]).map((s, i) => (
        <li key={i} className="rounded-xl border border-line p-3">
          <div className="flex items-center gap-2"><Status value={s.ok === false ? 'FAIL' : 'PASS'} label={s.ok === false ? 'failed' : 'done'} /><span className="font-semibold">{s.step}</span></div>
          {s.output && <pre className="mt-1.5 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-2 font-mono text-[11.5px]">{s.output}</pre>}
        </li>
      ))}</ol>
    </div>
  )
}
