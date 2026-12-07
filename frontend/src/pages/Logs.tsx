import { clsx } from 'clsx'
import { useEffect, useMemo, useState } from 'react'
import { useLocation, useParams, useSearchParams } from 'react-router-dom'
import { CheckCircle2, CircleAlert } from 'lucide-react'
import { useDecisionLog, useDefects, useEid, useWorkspaceHistory, type R } from '../api'
import { Card, Collapse, ErrorBox, IdChip, Loading, Markdown, PageHeader, Status, Tabs, Verbatim } from '../ui'
import { plain } from '../labels'

function dispositionStatus(d: string) {
  return (d || '').split(/[\s—-]/)[0].toUpperCase() || 'UNKNOWN'
}

function Defects({ ep }: { ep: string }) {
  const q = useDefects(ep)
  const loc = useLocation()
  const [status, setStatus] = useState('ALL')
  const [owner, setOwner] = useState('ALL')
  const rows = q.data || []
  useEffect(() => { if (loc.hash && rows.length) document.getElementById(loc.hash.slice(1))?.scrollIntoView({ block: 'center' }) }, [loc.hash, rows.length])
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} what="the defect log" />
  const statuses = [...new Set(rows.map((r) => dispositionStatus(r.disposition)))]
  const owners = [...new Set(rows.map((r) => r.owner))]
  const shown = rows.filter((r) => (status === 'ALL' || dispositionStatus(r.disposition) === status) && (owner === 'ALL' || r.owner === owner))
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-4 text-[13px]">
        <label className="flex items-center gap-2">Status
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg border border-line bg-surface px-2 py-1">
            <option value="ALL">All ({rows.length})</option>{statuses.map((s) => <option key={s} value={s}>{s}</option>)}
          </select></label>
        <label className="flex items-center gap-2">Owner
          <select value={owner} onChange={(e) => setOwner(e.target.value)} className="max-w-[360px] rounded-lg border border-line bg-surface px-2 py-1">
            <option value="ALL">All</option>{owners.map((s) => <option key={s} value={s}>{s}</option>)}
          </select></label>
        <span className="text-muted">{shown.length} shown · from Test Log/defect_log.csv</span>
      </div>
      <div className="space-y-3">
        {shown.map((r) => {
          const st = dispositionStatus(r.disposition)
          return (
            <Card key={r.defect_id} id={r.defect_id} className={clsx('scroll-mt-6 p-4', loc.hash === `#${r.defect_id}` && 'ring-2 ring-accent')}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-[13px] font-semibold">{r.defect_id}</span>
                <Status value={st} tone={st === 'FIXED' || st === 'CLOSED' ? 'ok' : st === 'OPEN' ? 'warn' : st === 'ACCEPTED' ? 'info' : 'none'} label={st === 'ACCEPTED' ? 'Accepted known error' : plain(st)} />
                <Status value={r.severity} />
                <span className="text-[12.5px] text-muted">{r.date} · stage {r.stage} · {r.task}</span>
              </div>
              <p className="mt-1.5 text-[14px]">{r.summary}</p>
              <div className="mt-1.5 grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 text-[12.5px]">
                <span className="text-muted">Owner</span><span>{r.owner}</span>
                <span className="text-muted">Rule / section</span><span>{r.rule_or_section}</span>
                <span className="text-muted">Disposition</span><span>{r.disposition}</span>
              </div>
              <div className="mt-2"><Collapse summary="Evidence, expected, actual, notes">
                <div className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 text-[12.5px]">
                  <span className="text-muted">Evidence</span><span>{r.evidence}</span>
                  <span className="text-muted">Expected</span><span>{r.expected}</span>
                  <span className="text-muted">Actual</span><span>{r.actual}</span>
                  <span className="text-muted">Decided by</span><span>{r.decided_by}</span>
                  <span className="text-muted">Notes</span><span>{r.notes || '—'}</span>
                </div>
              </Collapse></div>
            </Card>
          )
        })}
      </div>
    </>
  )
}

function Activity({ ep }: { ep: string }) {
  const eid = useEid(ep)
  const loc = useLocation()
  const [q, setQ] = useState(() => (loc.hash.startsWith('#ACT_') ? loc.hash.slice(1) : ''))
  const rows = useMemo(() => ((eid.data?.activity_log || []) as R[]).slice().reverse(), [eid.data])
  if (eid.isLoading) return <Loading />
  if (eid.error) return <ErrorBox error={eid.error} what="the activity log" />
  const n = q.toLowerCase()
  const shown = rows.filter((r) => !n || JSON.stringify(r).toLowerCase().includes(n))
  return (
    <>
      <div className="mb-3 flex items-center gap-3 text-[13px]">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by action, object, actor or task" aria-label="Filter activity log" className="w-96 rounded-lg border border-line bg-surface px-3 py-1.5" />
        <span className="text-muted">{shown.length} of {rows.length} entries, newest first. Entries are never edited.</span>
      </div>
      <Card className="p-0">
        <table className="w-full text-[12.5px]">
          <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
            <th className="px-3 py-2 font-semibold">Entry</th><th className="px-3 py-2 font-semibold">Time</th><th className="px-3 py-2 font-semibold">Action</th><th className="px-3 py-2 font-semibold">Object</th><th className="px-3 py-2 font-semibold">Actor</th><th className="px-3 py-2 font-semibold">Reason</th>
          </tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.activity_id} className="border-b border-line align-top last:border-0">
                <td className="px-3 py-2"><IdChip id={r.activity_id} link={false} />{r.task_id && <div className="mt-1"><IdChip id={r.task_id} link={false} /></div>}</td>
                <td className="whitespace-nowrap px-3 py-2 font-mono text-[11.5px]">{r.timestamp}</td>
                <td className="px-3 py-2 font-semibold"><span title={`Stored as ${r.action}`}>{plain(r.action)}</span>{r.failure_category && <div><Status value="FAIL" label={r.failure_category} /></div>}</td>
                <td className="px-3 py-2"><IdChip id={r.object_id} />{r.object_version != null && <span className="ml-1 text-muted">v{r.object_version}</span>}{r.new_value_reference && <div className="mt-1 text-muted">→ <Verbatim text={String(r.new_value_reference)} /></div>}</td>
                <td className="px-3 py-2">{r.actor}</td>
                <td className="px-3 py-2"><Verbatim text={r.reason} />{r.notes && <div className="mt-1 text-muted"><Verbatim text={r.notes} /></div>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  )
}

function History() {
  const q = useWorkspaceHistory()
  if (q.isLoading) return <Loading what="Checking every file against the manifest" />
  if (q.error) return <ErrorBox error={q.error} what="the workspace history" />
  const h = q.data!
  return (
    <>
      <Card className="mb-4">
        <div className="flex items-center gap-2">
          {h.status.ok ? <CheckCircle2 className="text-ok-fg" size={18} aria-hidden /> : <CircleAlert className="text-bad-fg" size={18} aria-hidden />}
          <span className="font-semibold">{h.status.ok ? 'Every file matches the manifest.' : 'Some files do not match the manifest.'}</span>
          <span className="text-[13px] text-muted">operator_kit.py status</span>
        </div>
        <pre className="mt-3 overflow-auto rounded-lg bg-surface-2 p-3 font-mono text-[12px]">{h.status.output}</pre>
        {h.manifest_sha256 && <div className="mt-2 text-[12px] text-muted">WORKSPACE_MANIFEST.json sha256 <span className="font-mono">{h.manifest_sha256}</span></div>}
      </Card>
      <Card className="p-0">
        <table className="w-full text-[13px]">
          <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
            <th className="px-3 py-2 font-semibold">Revision</th><th className="px-3 py-2 font-semibold">Recorded</th><th className="px-3 py-2 font-semibold">Note</th><th className="px-3 py-2 font-semibold">Manifest hash</th>
          </tr></thead>
          <tbody>
            {(h.rows as R[]).map((r) => (
              <tr key={r.revision} className="border-b border-line align-top last:border-0">
                <td className="px-3 py-2 font-mono font-semibold">W{String(r.revision).padStart(4, '0')}</td>
                <td className="whitespace-nowrap px-3 py-2 font-mono text-[12px]">{r.recorded_at}</td>
                <td className="px-3 py-2">{r.note}</td>
                <td className="px-3 py-2 font-mono text-[11.5px]">{r.manifest_sha256 ? r.manifest_sha256.slice(0, 16) : <span className="font-sans text-muted" title="The workspace keeps only the current manifest and its parent's hash. Older hashes live in the W-numbered zips.">in the W{String(r.revision).padStart(4, '0')} zip</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  )
}

export default function Logs() {
  const { ep = '' } = useParams()
  const [sp, setSp] = useSearchParams()
  const tab = sp.get('tab') || 'decisions'
  const dl = useDecisionLog(ep)
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Logs</span>} title="Logs" />
      <Tabs value={tab} onChange={(k) => setSp({ tab: k })} tabs={[
        { key: 'decisions', label: 'Decision log' }, { key: 'defects', label: 'Defects and gaps' },
        { key: 'activity', label: 'Activity log' }, { key: 'history', label: 'Workspace history' },
      ]} />
      {tab === 'decisions' && (dl.isLoading ? <Loading /> : dl.error ? <ErrorBox error={dl.error} what="the decision log" /> : <Card><Markdown>{dl.data || '_The decision log is empty._'}</Markdown></Card>)}
      {tab === 'defects' && <Defects ep={ep} />}
      {tab === 'activity' && <Activity ep={ep} />}
      {tab === 'history' && <History />}
    </div>
  )
}
