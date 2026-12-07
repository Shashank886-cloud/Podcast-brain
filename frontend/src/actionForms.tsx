import { useMemo, useState } from 'react'
import { useEid, type R } from './api'
import { ActionDialog } from './ActionDialog'
import { IdChip, Status, Verbatim } from './ui'
import { plain } from './labels'

const btn = 'inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3 py-1.5 text-[13px] font-semibold text-white hover:opacity-90'
const input = 'w-full rounded-lg border border-line bg-surface px-3 py-2 text-[13.5px]'

function Lines({ label, value, onChange, placeholder }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  return (
    <label className="block text-[13px]"><span className="mb-1 block font-semibold">{label}</span>
      <textarea rows={2} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className={input} />
    </label>
  )
}

const toList = (s: string) => s.split('\n').map((x) => x.trim()).filter(Boolean)

// ---------------------------------------------------------------- shortlist

type Choice = { decision: 'LEAVE' | 'SELECT' | 'DECLINE'; formats: string[] }

export function ShortlistAction({ ep, label = 'Decide shortlist' }: { ep: string; label?: string }) {
  const eid = useEid(ep)
  const [open, setOpen] = useState(false)
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const [reason, setReason] = useState('')
  const pending = useMemo(() => ((eid.data?.content_opportunities || []) as R[]).filter((o) => o.recommendation_status === 'UNDER_REVIEW'), [eid.data])
  const items = Object.entries(choices).filter(([, c]) => c.decision !== 'LEAVE')
    .map(([id, c]) => ({ opportunity_id: id, decision: c.decision, formats: c.formats }))
  const valid = items.length > 0 && items.every((i) => i.decision === 'DECLINE' || i.formats.length > 0)
  const set = (id: string, c: Partial<Choice>) => setChoices((s) => ({ ...s, [id]: { ...(s[id] || { decision: 'LEAVE', formats: [] }), ...c } }))
  if (!pending.length) return null
  return (
    <>
      <button className={btn} onClick={() => { setChoices({}); setOpen(true) }}>{label}</button>
      <ActionDialog ep={ep} action="shortlist" title="Choose which ideas to make" open={open} onClose={() => setOpen(false)} params={{ items, reason }} valid={valid}>
        <p className="mb-3 text-[13.5px] text-muted">For each opportunity, leave it, select formats to develop, or decline it. Every format you select becomes its own piece. Each choice is listed separately in the preview, and nothing is stored until you confirm.</p>
        <div className="space-y-2">
          {pending.map((o) => {
            const c = choices[o.opportunity_id] || { decision: 'LEAVE', formats: [] }
            return (
              <fieldset key={o.opportunity_id} className="rounded-xl border border-line p-3">
                <legend className="sr-only">{o.opportunity_id}</legend>
                <div className="flex items-start gap-2"><IdChip id={o.opportunity_id} link={false} /><span className="font-semibold">{o.working_title}</span><span className="ml-auto"><Status value={o.opportunity_tier} label={o.opportunity_tier ? `Tier ${o.opportunity_tier}` : 'No tier'} /></span></div>
                <div className="mt-2 flex flex-wrap items-center gap-4 text-[13px]">
                  {(['LEAVE', 'SELECT', 'DECLINE'] as const).map((d) => (
                    <label key={d} className="flex items-center gap-1.5"><input type="radio" name={`d-${o.opportunity_id}`} checked={c.decision === d} onChange={() => set(o.opportunity_id, { decision: d })} />{{ LEAVE: 'Leave under review', SELECT: 'Select', DECLINE: 'Decline' }[d]}</label>
                  ))}
                </div>
                {c.decision === 'SELECT' && (
                  <div className="mt-2 flex flex-wrap gap-3 text-[13px]">
                    {(o.format_recommendations as R[]).map((f) => (
                      <label key={f.format} className="flex items-center gap-1.5 rounded-lg border border-line px-2 py-1">
                        <input type="checkbox" checked={c.formats.includes(f.format)} onChange={(e) => set(o.opportunity_id, { formats: e.target.checked ? [...c.formats, f.format] : c.formats.filter((x) => x !== f.format) })} />
                        {plain(f.format)} <span className="font-mono text-muted">{f.scoring_reference?.total_score ?? '—'}</span> {f.recommended ? <span className="text-ok-fg">recommended</span> : <span className="text-muted">not recommended</span>}
                      </label>
                    ))}
                  </div>
                )}
              </fieldset>
            )
          })}
        </div>
        <div className="mt-3"><Lines label="Reason (goes into the decision log)" value={reason} onChange={setReason} /></div>
      </ActionDialog>
    </>
  )
}

// ---------------------------------------------------------------- approval

export function ApprovalAction({ ep, objectId, type, label }: { ep: string; objectId: string; type?: 'EDITORIAL' | 'PRODUCTION' | 'PUBLICATION'; label?: string }) {
  const [open, setOpen] = useState(false)
  const [kind, setKind] = useState(type || 'PUBLICATION')
  const [conds, setConds] = useState('')
  const [notes, setNotes] = useState('')
  return (
    <>
      <button className={btn} onClick={() => { setConds(''); setNotes(''); setKind(type || 'PUBLICATION'); setOpen(true) }}>{label || `Grant approval…`}</button>
      <ActionDialog ep={ep} action="approval" title={`Grant an approval on ${objectId}`} open={open} onClose={() => setOpen(false)}
        params={{ object_id: objectId, approval_type: kind, conditions: toList(conds), notes }}>
        <div className="space-y-3">
          <div className="flex gap-4 text-[13.5px]">
            {(['EDITORIAL', 'PRODUCTION', 'PUBLICATION'] as const).map((k) => <label key={k} className="flex items-center gap-1.5"><input type="radio" checked={kind === k} onChange={() => setKind(k)} />{plain(k)}</label>)}
          </div>
          <p className="text-[13px] text-muted">The approval is recorded on the piece's current version, in your name, with the clock time. It does not change any QC outcome or verification status.</p>
          <Lines label="Conditions (one per line, optional)" value={conds} onChange={setConds} placeholder="For example: Publish only after the design is signed off" />
          <Lines label="Notes (optional)" value={notes} onChange={setNotes} />
        </div>
      </ActionDialog>
    </>
  )
}

// ---------------------------------------------------------------- flag review

export function FlagReviewAction({ ep, flag }: { ep: string; flag: R }) {
  const senior = flag.severity === 'CRITICAL' || ['POTENTIALLY_DEFAMATORY', 'UNVERIFIED_SERIOUS_ALLEGATION'].includes(flag.flag_category)
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState('')
  const [notes, setNotes] = useState('')
  const options = ['APPROVED', 'APPROVED_WITH_MODIFICATIONS', 'REJECTED', ...(senior ? [] : ['ESCALATED'])]
  return (
    <>
      <button className={btn} onClick={() => { setStatus(''); setNotes(''); setOpen(true) }}>Review flag…</button>
      <ActionDialog ep={ep} action="flag_review" title={`Review ${flag.flag_id} as ${senior ? 'senior reviewer' : 'authorised editor'}`} open={open} onClose={() => setOpen(false)}
        params={{ flag_id: flag.flag_id, review_status: status, review_notes: notes, role: senior ? 'senior reviewer' : 'authorised editor' }} valid={!!status && !!notes.trim()}>
        <div className="space-y-3 text-[13.5px]">
          <div className="flex items-center gap-2"><IdChip id={flag.flag_id} link={false} /><Status value={flag.severity} /><span className="text-muted">{plain(flag.flag_category)}</span></div>
          <p><Verbatim text={flag.description} /></p>
          {senior && <p className="rounded-lg bg-warn-bg px-3 py-2 text-warn-fg">Doc 06 §8.4 routes this flag to a senior reviewer. In a one-reviewer project you may hold both roles; the review is recorded as the senior reviewer's.</p>}
          <div className="flex flex-wrap gap-4">{options.map((o) => <label key={o} className="flex items-center gap-1.5"><input type="radio" checked={status === o} onChange={() => setStatus(o)} />{plain(o)}</label>)}</div>
          <Lines label="Review note (required, stored on the flag)" value={notes} onChange={setNotes} />
        </div>
      </ActionDialog>
    </>
  )
}
