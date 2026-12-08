import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Printer } from 'lucide-react'
import { useEid, useEpisode, useTimings, type R } from '../api'
import { TimeSpan } from '../timing'
import { Card, Empty, ErrorBox, IdChip, Loading, Status, Verbatim } from '../ui'
import { plain } from '../labels'
import { AssetReview, allAssets, qcOutcomeOf } from './Assets'

function nowIst() {
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'long', timeStyle: 'short', timeZone: 'Asia/Kolkata' }).format(new Date()) + ' IST'
}

/** The editor's review pack: a cover page, then one page per piece. Printed or saved as PDF from the browser. */
export default function ReviewPack() {
  const { ep = '' } = useParams()
  const [sp, setSp] = useSearchParams()
  const eid = useEid(ep)
  const summary = useEpisode(ep)
  const times = useTimings(ep).data || {}
  const [made] = useState(nowIst)
  // selection lives in local state so a checkbox changes at once; the address bar follows it
  const [only, setOnly] = useState<string[] | null>(() => sp.get('only')?.split(',').filter(Boolean) ?? null)
  if (eid.isLoading || summary.isLoading) return <Loading what="Putting the review pack together" />
  if (eid.error) return <ErrorBox error={eid.error} what="the review pack" />
  const d = eid.data!
  const all = allAssets(d)
  const chosen = only ? all.filter((a) => only.includes(a.id)) : all
  const e = summary.data
  const v = e?.validation
  const approvals = (d.approvals || []) as R[]
  const approvalsOf = (id: string) => approvals.filter((x) => x.object_id === id && x.approval_status === 'APPROVED').map((x) => plain(x.approval_type))
  const toggle = (id: string) => {
    const cur = new Set(chosen.map((a) => a.id))
    if (cur.has(id)) cur.delete(id); else cur.add(id)
    const ids = all.map((a) => a.id).filter((x) => cur.has(x))
    const next = ids.length === all.length ? null : ids
    setOnly(next ?? null)
    setSp(next ? { only: next.join(',') || 'none' } : {}, { replace: true })
  }

  return (
    <div>
      <div className="no-print mb-6 rounded-xl border border-line bg-surface p-4">
        <Link to={`/ep/${ep}/assets`} className="mb-2 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft size={14} aria-hidden /> Asset review</Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="font-display text-[22px] font-extrabold">Review pack</h1>
            <p className="mt-1 max-w-[640px] text-[13.5px] text-muted">
              A printable copy of the asset review: a cover page, then one page per piece. Click the button, then pick “Save as PDF” as the printer to get a PDF file.
            </p>
          </div>
          <button onClick={() => window.print()} disabled={!chosen.length} className="inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 text-[14px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-40">
            <Printer size={16} aria-hidden /> Print or save as PDF
          </button>
        </div>
        <fieldset className="mt-4">
          <legend className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-muted">Pieces to include</legend>
          <div className="flex flex-wrap gap-2">
            {all.map((a) => (
              <label key={a.id} className="inline-flex items-center gap-2 rounded-lg border border-line px-2.5 py-1 text-[13px]">
                <input type="checkbox" checked={chosen.some((c) => c.id === a.id)} onChange={() => toggle(a.id)} />
                {a.label} <IdChip id={a.id} link={false} />
              </label>
            ))}
          </div>
        </fieldset>
      </div>

      {/* cover page */}
      <section aria-label="Cover page" className="print-avoid">
        <div className="text-[12px] font-semibold uppercase tracking-wider text-accent-strong">Podcast Brain · Review pack</div>
        <h1 className="mt-2 font-display text-[30px] font-extrabold leading-tight">
          <span className="font-mono">{ep}</span>{e?.speakers?.length ? ` · ${e.speakers.map((s) => s.display_name).join(' with ')}` : ''}
        </h1>
        <div className="mt-2 text-[14px] text-muted">
          {d.episode?.title ? <Verbatim text={d.episode.title} /> : <span className="italic">No episode title recorded</span>}
          {' · '}{plain(e?.original_language)} · dossier version {d.eid_version} · made {made}
        </div>

        <Card className="mt-6">
          <div className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-muted">Validation of dossier version {d.eid_version}</div>
          {e?.validation_error ? <div className="text-bad-fg">The validator could not run: {e.validation_error}</div> : v ? (
            <div className="text-[14px]">
              {v.base_errors + v.prototype_errors + v.errors} error{v.base_errors + v.prototype_errors + v.errors === 1 ? '' : 's'} · {v.warnings} warnings · {v.unresolved} unresolved items
              {e!.known_errors.length > 0 && (
                <div className="mt-1 text-[13px] text-muted">Includes {e!.known_errors.length} accepted known error{e!.known_errors.length > 1 ? 's' : ''}: {e!.known_errors.join(', ')} (see the defect log).</div>
              )}
            </div>
          ) : null}
        </Card>

        <h2 className="mb-2 mt-6 font-display text-[17px] font-bold">Pieces in this pack ({chosen.length})</h2>
        {chosen.length === 0 ? <Empty title="No pieces selected." next="Tick at least one piece above." /> : (
          <Card className="p-0">
            <table className="w-full text-[13px]">
              <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
                <th className="px-3 py-2">Piece</th><th className="px-3 py-2">Title</th><th className="px-3 py-2">In the episode</th><th className="px-3 py-2">Version</th><th className="px-3 py-2">QC</th><th className="px-3 py-2">Your approvals</th>
              </tr></thead>
              <tbody>
                {chosen.map((a) => (
                  <tr key={a.id} className="border-b border-line align-top last:border-0">
                    <td className="px-3 py-2">{a.label} <IdChip id={a.id} link={false} /></td>
                    <td className="px-3 py-2">{a.kind === 'QUOTE_VERSION' ? <Verbatim text={a.rec.quote_text} /> : a.rec.working_title}</td>
                    <td className="px-3 py-2"><TimeSpan span={times[a.id]} label={false} /></td>
                    <td className="px-3 py-2">v{a.rec.object_version}</td>
                    <td className="px-3 py-2"><Status value={a.rec.qc_outcome ?? qcOutcomeOf(d, a.id)} label={a.rec.qc_outcome ?? qcOutcomeOf(d, a.id) ? undefined : 'Not run'} /></td>
                    <td className="px-3 py-2">{approvalsOf(a.id).join(', ') || <span className="text-muted">none yet</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
        <p className="mt-4 text-[12px] text-muted">
          Times are minutes:seconds from the start of the episode. “About” means the transcript gives only a start time for that line, so the end is where the next line starts; times from captions should be checked against the video before cutting.
          {' '}Quotes, transcript text and validator messages are printed exactly as stored. Codes are shown in plain words; the stored code is on the piece's page in the console.
        </p>
      </section>

      {chosen.map((a) => (
        <section key={a.id} className="print-page mt-14 border-t-2 border-line pt-8 print:mt-0 print:border-0 print:pt-0" aria-label={`${a.label} ${a.id}`}>
          <AssetReview ep={ep} eid={d} a={a} pack />
        </section>
      ))}
    </div>
  )
}
