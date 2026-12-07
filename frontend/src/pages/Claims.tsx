import { clsx } from 'clsx'
import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { X } from 'lucide-react'
import { useEid, type R } from '../api'
import { Card, Empty, ErrorBox, Field, H2, IdChip, Loading, PageHeader, Status, Verbatim, speakerName } from '../ui'
import { plain } from '../labels'
import { allAssets } from './Assets'

function Linkify({ text }: { text?: string | null }) {
  if (!text) return <span className="text-muted">—</span>
  const parts = text.split(/(https?:\/\/[^\s;,)]+)/g)
  return <>{parts.map((p, i) => /^https?:\/\//.test(p)
    ? <a key={i} href={p} target="_blank" rel="noopener noreferrer" className="break-all text-accent-strong underline">{p}</a>
    : <span key={i}>{p}</span>)}</>
}

function usedIn(eid: R, claimId: string) {
  const out: { id: string; label: string; presentations: R[] }[] = []
  for (const a of allAssets(eid)) {
    const pres = ((a.rec.claim_presentations || []) as R[]).filter((p) => p.claim_id === claimId)
    const slidePres: R[] = a.kind === 'CAROUSEL'
      ? (eid.slides as R[]).filter((s) => a.rec.slide_ids.includes(s.slide_id)).flatMap((s) => ((s.claim_presentations || []) as R[]).filter((p) => p.claim_id === claimId).map((p) => ({ ...p, location: p.location || s.slide_id })))
      : []
    if ((a.rec.claim_ids || []).includes(claimId) || pres.length || slidePres.length) out.push({ id: a.id, label: a.label, presentations: [...pres, ...slidePres] })
  }
  return out
}

function ClaimDetail({ eid, c, onClose }: { eid: R; c: R; onClose: () => void }) {
  const segs = (eid.transcript_segments as R[]).filter((s) => c.source_segment_ids?.includes(s.segment_id))
  const uses = usedIn(eid, c.claim_id)
  return (
    <Card className="sticky top-4 max-h-[calc(100vh-2rem)] min-w-0 overflow-y-auto break-words" aria-label={`Claim ${c.claim_id}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2"><IdChip id={c.claim_id} link={false} /><Status value={c.verification_status} />{c.is_high_impact && <Status value="HIGH" label="High-impact" title="A claim that could cause harm if wrong" />}{c.requires_human_review && <Status value="WARNING" label="Needs human review" />}</div>
        <button onClick={onClose} aria-label="Close claim" className="rounded-md p-1 text-muted hover:bg-surface-2"><X size={16} /></button>
      </div>
      <div className="mt-3 text-[16px]"><Verbatim text={c.claim_text} /></div>
      <div className="mt-3 grid grid-cols-2 gap-3 text-[13px]">
        <Field label="Speaker">{speakerName(eid, c.speaker_id) ?? <span className="italic text-warn-fg">No speaker</span>}</Field>
        <Field label="Type">{plain(c.claim_type)} · said by {plain(c.claim_origin).toLowerCase()}</Field>
        <Field label="Evidence strength">{plain(c.evidence_strength)}</Field>
        <Field label="Confidence">{plain(c.verification_confidence)}</Field>
        <Field label="Checked on version">{c.verified_claim_version ?? '—'} (current v{c.object_version})</Field>
        <Field label="Review due">{c.review_by ?? '—'}</Field>
      </div>
      <H2>Source segments</H2>
      {segs.map((s) => <div key={s.segment_id} className="mb-2 text-[14px]"><IdChip id={s.segment_id} /> <Verbatim text={s.original_text} /></div>)}
      {c.claim_context && <p className="text-[13px] text-muted">{c.claim_context}</p>}
      {(c.supported_portion || c.unsupported_portion) && (
        <>
          <H2>Verification result</H2>
          <div className="space-y-2 text-[13px]">
            {c.supported_portion && <div className="rounded-lg bg-ok-bg p-2.5 text-ok-fg"><span className="font-semibold">Supported:</span> {c.supported_portion}</div>}
            {c.unsupported_portion && <div className="rounded-lg bg-bad-bg p-2.5 text-bad-fg"><span className="font-semibold">Not supported:</span> <Verbatim text={c.unsupported_portion} /></div>}
            {c.limitations && <div className="text-muted"><span className="font-semibold">Limitations:</span> {c.limitations}</div>}
            {c.verification_notes && <div className="text-muted">{c.verification_notes}</div>}
            <div className="text-[12px] text-muted">{c.verification_agent} · {c.verification_timestamp}</div>
          </div>
        </>
      )}
      <H2>Evidence ({(c.evidence_records || []).length})</H2>
      {(c.evidence_records || []).length === 0 ? <div className="text-[13px] text-muted">No evidence records. This claim has not been verified.</div> : (
        <ul className="space-y-2">
          {(c.evidence_records as R[]).map((e, i) => (
            <li key={i} className="rounded-xl border border-line bg-surface-2 p-3 text-[13px]">
              <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{e.source_title}</span><Status value={e.relationship} tone={e.relationship === 'SUPPORTS' ? 'ok' : e.relationship === 'CONTRADICTS' ? 'bad' : 'warn'} /><Status value={e.reliability_tier} tone="none" /></div>
              <div className="text-muted">{e.publisher_or_author} · {e.publication_date} · retrieved {e.retrieved_at}</div>
              <div className="mt-1"><Linkify text={e.locator} /></div>
              {e.relevant_passage && <blockquote className="mt-1.5 border-l-2 border-line pl-2 italic">{e.relevant_passage}</blockquote>}
            </li>
          ))}
        </ul>
      )}
      <H2>Used in</H2>
      {uses.length === 0 ? <div className="text-[13px] text-muted">Not used in any piece.</div> : (
        <ul className="space-y-2">{uses.map((u) => (
          <li key={u.id} className="rounded-xl border border-line p-3 text-[13px]">
            <div className="flex items-center gap-2"><span className="font-semibold">{u.label}</span><IdChip id={u.id} /></div>
            {u.presentations.length === 0 ? <div className="mt-1 text-warn-fg">Listed in claim_ids, but no claim presentation is recorded.</div>
              : u.presentations.map((p, i) => <div key={i} className="mt-1"><Status value={p.presentation_mode} tone="info" /> <span className="font-mono text-[12px]">{p.location}</span> <span className="text-muted"><Verbatim text={p.notes} /></span></div>)}
          </li>
        ))}</ul>
      )}
    </Card>
  )
}

export default function Claims() {
  const { ep = '', id } = useParams()
  const nav = useNavigate()
  const eid = useEid(ep)
  const [status, setStatus] = useState('ALL')
  const [hi, setHi] = useState(false)
  const [review, setReview] = useState(false)
  const [usedOnly, setUsedOnly] = useState(false)
  const claims = useMemo(() => (eid.data?.factual_claims || []) as R[], [eid.data])
  const used = useMemo(() => new Set(eid.data ? allAssets(eid.data).flatMap((a) => a.rec.claim_ids || []) : []), [eid.data])
  if (eid.isLoading) return <Loading what="Loading claims" />
  if (eid.error) return <ErrorBox error={eid.error} what="claims" />
  const statuses = [...new Set(claims.map((c) => c.verification_status))]
  const shown = claims.filter((c) => (status === 'ALL' || c.verification_status === status) && (!hi || c.is_high_impact) && (!review || c.requires_human_review) && (!usedOnly || used.has(c.claim_id)))
  const current = id ? claims.find((c) => c.claim_id === id) : null
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Claims</span>} title="Claims and fact-checks" sub={`${claims.length} registered claims. Fact-check results come from the Verification agent; the console never changes them.`} />
      <div className="mb-4 flex flex-wrap items-center gap-4 text-[13px]">
        <label className="flex items-center gap-2">Status
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg border border-line bg-surface px-2 py-1">
            <option value="ALL">All</option>{statuses.map((s) => <option key={s} value={s}>{s} ({claims.filter((c) => c.verification_status === s).length})</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={hi} onChange={(e) => setHi(e.target.checked)} /> High-impact</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={review} onChange={(e) => setReview(e.target.checked)} /> Needs human review</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={usedOnly} onChange={(e) => setUsedOnly(e.target.checked)} /> Used in a piece</label>
        <span className="text-muted" aria-live="polite">{shown.length} shown</span>
      </div>
      <div className={clsx('grid gap-5', current ? 'grid-cols-[minmax(0,1fr)_420px]' : 'grid-cols-1')}>
        <Card className="p-0">
          <table className="w-full text-[13px]">
            <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
              <th className="px-3 py-2 font-semibold">Claim</th><th className="px-3 py-2 font-semibold">Text</th><th className="px-3 py-2 font-semibold">Status</th>{!current && <><th className="px-3 py-2 font-semibold">Flags</th><th className="px-3 py-2 font-semibold">Used</th></>}
            </tr></thead>
            <tbody>
              {shown.map((c) => (
                <tr key={c.claim_id} onClick={() => nav(`/ep/${ep}/claims/${c.claim_id}`)} className={clsx('cursor-pointer border-b border-line align-top last:border-0 hover:bg-surface-2', id === c.claim_id && 'bg-accent-soft')}>
                  <td className="px-3 py-2"><Link to={`/ep/${ep}/claims/${c.claim_id}`} className="font-mono text-[12px] text-accent-strong underline-offset-2 hover:underline">{c.claim_id}</Link><div className="text-[11px] text-muted">{plain(c.claim_type)}</div></td>
                  <td className="px-3 py-2"><Verbatim text={c.claim_text} className="line-clamp-2" /><div className="text-[11.5px] text-muted">{speakerName(eid.data!, c.speaker_id) ?? 'No speaker'}</div></td>
                  <td className="px-3 py-2"><Status value={c.verification_status} /></td>
                  {!current && <><td className="space-y-1 px-3 py-2">{c.is_high_impact && <div><Status value="HIGH" label="High-impact" /></div>}{c.requires_human_review && <div><Status value="WARNING" label="Human review" /></div>}</td>
                  <td className="px-3 py-2">{used.has(c.claim_id) ? 'Yes' : <span className="text-muted">No</span>}</td></>}
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <div className="p-8 text-center text-muted">No claims match these filters. Clear a filter to see more.</div>}
        </Card>
        {current && <ClaimDetail eid={eid.data!} c={current} onClose={() => nav(`/ep/${ep}/claims`)} />}
        {id && !current && <Empty title={`No claim ${id} in this EID.`} />}
      </div>
      <div className="mt-2 text-[12px] text-muted">Source links open in your browser; the console itself never goes online.</div>
    </div>
  )
}
