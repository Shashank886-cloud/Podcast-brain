import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { CheckCircle2, CircleAlert, RefreshCw } from 'lucide-react'
import { post, useValidation, type R } from '../api'
import { Card, Collapse, ErrorBox, H2, IdChip, Loading, Markdown, PageHeader, Status } from '../ui'
import { plain } from '../labels'

function Table({ rows, kind }: { rows: R[]; kind: 'error' | 'warning' | 'unresolved' | 'schema' }) {
  if (!rows.length) return <div className="rounded-xl bg-surface-2 px-4 py-3 text-[13px] text-muted">None.</div>
  return (
    <Card className="p-0">
      <table className="w-full text-[13px]">
        <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
          <th className="px-3 py-2 font-semibold">Rule</th><th className="px-3 py-2 font-semibold">Object</th><th className="px-3 py-2 font-semibold">Message (exactly as the validator reports it)</th>
        </tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line align-top last:border-0">
              <td className="px-3 py-2 font-mono text-[12px]">{String(r.rule ?? r.path ?? '')}</td>
              <td className="px-3 py-2"><IdChip id={r.object ?? r.record ?? null} /></td>
              <td className="px-3 py-2">
                {r.message ?? JSON.stringify(r)}
                {kind === 'error' && r.accepted_known_error && (
                  <div className="mt-1.5 flex items-center gap-2"><Status value="WARNING" label="Accepted known error" title="You chose to keep the dossier with this error; see the defect row." /> <IdChip id={r.accepted_known_error} /></div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}

export default function Validation() {
  const { ep = '' } = useParams()
  const q = useValidation(ep)
  const qc = useQueryClient()
  const rerun = useMutation({
    mutationFn: () => post<R>(`/api/episodes/${ep}/validation/run`),
    onSuccess: (data) => qc.setQueryData(['validation', ep], data),
  })
  if (q.isLoading) return <Loading what="Running the validator" />
  if (q.error) return <ErrorBox error={q.error} what="the validation report" />
  const v = rerun.data || q.data!
  const c = v.counts
  const stored = v.stored
  const ruleRows = Object.entries(v.rule_status as Record<string, R>)
  return (
    <div>
      <PageHeader
        eyebrow={<span><span className="font-mono">{ep}</span> › Validation</span>}
        title="Validation"
        sub={<>validate_eid.py on <span className="font-mono">{v.eid_file}</span>{v.previous_file && <> with --previous <span className="font-mono">{v.previous_file}</span></>}. The check runs in a temporary folder and never changes your files.</>}
        right={
          <button onClick={() => rerun.mutate()} disabled={rerun.isPending} className="inline-flex items-center gap-2 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-60">
            <RefreshCw size={15} className={rerun.isPending ? 'animate-spin' : ''} aria-hidden /> {rerun.isPending ? 'Running…' : 'Re-run validation'}
          </button>
        }
      />
      {rerun.error && <div className="mb-4"><ErrorBox error={rerun.error} what="a fresh validator run" /></div>}
      {rerun.isSuccess && <div className="mb-4 rounded-xl bg-ok-bg px-4 py-2 text-[13px] text-ok-fg" role="status">Validator re-run finished (exit code {v.exit_code}).</div>}

      <div className="mb-3 grid grid-cols-6 gap-3">
        {[
          ['Base schema errors', c.base_errors, 'bad'], ['Prototype-layer errors', c.prototype_errors, 'bad'], ['Cross-record errors', c.errors, 'bad'],
          ['Warnings', c.warnings, 'warn'], ['Unresolved', c.unresolved, 'info'], ['Proposed derived fields', c.proposals, 'info'],
        ].map(([label, n, tone]) => (
          <Card key={label as string} className="p-4" data-testid={`count-${label}`}>
            <div className={`font-mono text-[26px] font-semibold ${n ? (tone === 'bad' ? 'text-bad-fg' : tone === 'warn' ? 'text-warn-fg' : 'text-info-fg') : 'text-muted'}`}>{n as number}</div>
            <div className="text-[12px] font-semibold text-muted">{label as string}</div>
          </Card>
        ))}
      </div>
      {stored ? (
        <div className={`mb-6 flex items-center gap-2 rounded-xl px-4 py-2 text-[13px] ${v.matches_stored ? 'bg-ok-bg text-ok-fg' : 'bg-bad-bg text-bad-fg'}`}>
          {v.matches_stored ? <CheckCircle2 size={16} aria-hidden /> : <CircleAlert size={16} aria-hidden />}
          {v.matches_stored ? <>Counts match the stored report <span className="font-mono">{stored.file}</span>.</> : <>Counts differ from the stored report <span className="font-mono">{stored.file}</span>: stored {JSON.stringify(stored.counts)}.</>}
        </div>
      ) : <div className="mb-6 rounded-xl bg-surface-2 px-4 py-2 text-[13px] text-muted">No stored validation report for this EID version.</div>}

      <H2>Cross-record errors</H2><Table rows={v.errors} kind="error" />
      <H2>Base schema errors</H2><Table rows={v.base_errors} kind="schema" />
      <H2>Prototype-layer errors</H2><Table rows={v.prototype_errors} kind="schema" />
      <H2>Warnings</H2><Table rows={v.warnings} kind="warning" />
      <H2>Unresolved dependencies</H2><Table rows={v.unresolved} kind="unresolved" />
      {v.notes?.length > 0 && <><H2>Validator notes</H2><Card><ul className="list-disc space-y-1 pl-5 text-[13px]">{v.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul></Card></>}

      <H2>Rules 1–51</H2>
      <Card className="p-0">
        <div className="grid grid-cols-3">
          {ruleRows.map(([rule, s]) => (
            <div key={rule} className="flex items-center gap-2 border-b border-r border-line px-3 py-1.5 text-[12.5px]">
              <span className="w-7 font-mono font-semibold">{rule}</span>
              <Status value={s.status} />
              <span className="text-muted">{plain(s.classification)} · {plain(s.mode)}{s.findings ? ` · ${s.findings} finding${s.findings > 1 ? 's' : ''}` : ''}</span>
            </div>
          ))}
        </div>
      </Card>

      <H2>Full report</H2>
      <Card><Collapse summary="Report from this run"><Markdown>{v.markdown}</Markdown></Collapse></Card>
      {stored && <Card className="mt-3"><Collapse summary={`Stored report (${stored.file})`}><Markdown>{stored.markdown}</Markdown></Collapse></Card>}
    </div>
  )
}
