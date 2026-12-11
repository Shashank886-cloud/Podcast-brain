import { useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useEid, type R } from './api'
import { ActionDialog } from './ActionDialog'
import { IdChip, Status, Verbatim } from './ui'
import { plain } from './labels'
import { plainError, useExpert } from './mode'

const btn = 'pb-press inline-flex min-h-10 items-center gap-1.5 rounded-xl bg-accent-strong px-4 py-1.5 text-[13.5px] font-semibold text-on-accent hover:opacity-90'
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
                    {(o.format_recommendations as R[]).filter((f) => f.format !== 'COMPILATION').map((f) => (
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

export function FlagReviewAction({ ep, flag, label = 'Review flag…' }: { ep: string; flag: R; label?: string }) {
  const senior = flag.severity === 'CRITICAL' || ['POTENTIALLY_DEFAMATORY', 'UNVERIFIED_SERIOUS_ALLEGATION'].includes(flag.flag_category)
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState('')
  const [notes, setNotes] = useState('')
  const options = ['APPROVED', 'APPROVED_WITH_MODIFICATIONS', 'REJECTED', ...(senior ? [] : ['ESCALATED'])]
  return (
    <>
      <button className={btn} onClick={() => { setStatus(''); setNotes(''); setOpen(true) }}>{label}</button>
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

// ---------------------------------------------------------------- transcript acceptance

export function TranscriptAcceptAction({ ep }: { ep: string }) {
  const [open, setOpen] = useState(false)
  const [info, setInfo] = useState<R | null>(null)
  const [reason, setReason] = useState('')
  const [applyCr, setApplyCr] = useState(true)
  const [names, setNames] = useState<Record<string, string>>({})
  const load = async () => {
    const d = await fetch(`/api/episodes/${ep}/transcript-acceptance`).then((r) => r.json())
    setInfo(d); setReason(''); setApplyCr(!!d.change_request); setNames({}); setOpen(true)
  }
  const trv = info?.drafts?.[0]
  const cr = info?.change_request
  return (
    <>
      <button className={btn + ' mt-3'} onClick={load}>Accept the transcript…</button>
      <ActionDialog ep={ep} action="transcript_acceptance" title="Accept the transcript and confirm the speakers" open={open} onClose={() => setOpen(false)}
        valid={!!trv && !!reason.trim()}
        params={{ transcript_version_id: trv?.transcript_version_id, reason, apply_change_request: applyCr && !!cr,
          speakers: Object.entries(names).map(([speaker_id, display_name]) => ({ speaker_id, display_name })) }}>
        {!trv ? <p className="text-[13.5px]">There is no draft transcript waiting.</p> : (
          <div className="space-y-4 text-[13.5px]">
            <p>Transcript <IdChip id={trv.transcript_version_id} link={false} /> has {trv.segments} segments. <a className="text-accent-strong underline" href={`/ep/${ep}/transcript`} target="_blank" rel="noreferrer">Read it on the Transcript page</a> before accepting.
              {info!.unattributed_speech_segments > 0 && <> {info!.unattributed_speech_segments} speech segments have no speaker; they stay that way.</>}</p>
            <Lines label="Why you accept it (goes into the decision log)" value={reason} onChange={setReason} placeholder="For example: read through; matches the supplied file" />
            {cr && (
              <label className="flex gap-2"><input type="checkbox" checked={applyCr} onChange={() => setApplyCr(!applyCr)} />
                <span>Apply the transcript agent's episode change request: {Object.entries(cr.proposed as R).map(([k, v]) => `${plain(k) || k} → ${Array.isArray(v) ? v.join(', ') : v}`).join('; ')}</span></label>
            )}
            <section>
              <h3 className="mb-1 font-semibold">Speakers</h3>
              <p className="mb-2 text-[12.5px] text-muted">Type a name to confirm who the speaker is. Leave it empty to keep the speaker unconfirmed.</p>
              {(info!.speakers as R[]).map((s) => (
                <div key={s.speaker_id} className="mb-2 rounded-lg border border-line p-3">
                  <div className="flex items-center gap-2"><IdChip id={s.speaker_id} link={false} /><span>{s.display_name}</span><Status value={s.identification_status} /><span className="text-[12px] text-muted">{plain(s.speaker_role) || s.speaker_role}</span></div>
                  {s.notes && <div className="mt-1 text-[12.5px] text-muted"><Verbatim text={String(s.notes).slice(0, 300)} /></div>}
                  <input aria-label={`Name for ${s.speaker_id}`} className={input + ' mt-2'} value={names[s.speaker_id] ?? ''} placeholder="Name (as it should be written)"
                    onChange={(e) => setNames((n) => ({ ...n, [s.speaker_id]: e.target.value }))} />
                </div>
              ))}
            </section>
          </div>
        )}
      </ActionDialog>
    </>
  )
}

// ---------------------------------------------------------------- status change made by the console (Orchestration)

export function StatusWriteAction({ ep, title }: { ep: string; title: string }) {
  const [open, setOpen] = useState(false)
  const [params, setParams] = useState<R | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [conv, setConv] = useState(false)
  const load = async () => {
    setErr(null)
    const d = await fetch(`/api/episodes/${ep}/engine/status-write`).then((r) => r.json())
    if (!d.params) { setErr('The console does not know how to make this status change.'); return }
    setParams(d.params); setConv(false); setOpen(true)
  }
  return (
    <>
      <button className={btn + ' mt-4'} onClick={load}>Make this status change…</button>
      {err && <p role="alert" className="mt-2 text-[13px] text-bad-fg">{err}</p>}
      {params && (
        <ActionDialog ep={ep} action="status_write" title={title} open={open} onClose={() => setOpen(false)} params={{ ...params, ...(conv ? { convention: 'G24' } : {}) }}>
          <div className="space-y-3 text-[13.5px]">
            <p>The console makes this change itself, as the Orchestration Layer. The preview shows every field that changes and the validator's result. Nothing is written until you confirm.</p>
            <label className="flex gap-2 text-[13px] text-muted"><input type="checkbox" checked={conv} onChange={() => setConv(!conv)} />
              <span>If this episode has no versioning convention yet, use the same one as EP_0001 (G-24). Your choice goes into its decision log.</span></label>
          </div>
        </ActionDialog>
      )}
    </>
  )
}

// ---------------------------------------------------------------- quote pick (decision log only)

export function QuotePickAction({ ep, onDone }: { ep: string; onDone?: () => void }) {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<R[]>([])
  const [pick, setPick] = useState<Record<string, boolean | undefined>>({})
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const load = async () => {
    const d = await fetch(`/api/episodes/${ep}/quote-pick`).then((r) => r.json())
    setItems(d.items); setPick({}); setReason(''); setMsg(null); setOpen(true)
  }
  const chosen = Object.entries(pick).filter(([, v]) => v !== undefined)
  const save = async () => {
    setBusy(true); setMsg(null)
    const res = await fetch(`/api/episodes/${ep}/quote-pick`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason, items: chosen.map(([quote_version_id, to_qc]) => ({ quote_version_id, to_qc })) }) })
    const d = await res.json()
    setBusy(false)
    setMsg({ ok: res.ok, text: res.ok ? d.message : d.detail })
    if (res.ok) { setOpen(false); onDone?.() }
  }
  return (
    <div className="mt-3">
      {!open && <button className={btn} onClick={load}>Pick the quotes…</button>}
      {msg && <p role={msg.ok ? 'status' : 'alert'} className={`mt-2 text-[13px] ${msg.ok ? 'text-ok-fg' : 'text-bad-fg'}`}>{msg.text}</p>}
      {open && (
        <div className="mt-2 space-y-2 rounded-lg border border-line bg-canvas p-3 text-[13.5px]" aria-label="Quote pick">
          <p className="text-[12.5px] text-muted">Choose, one by one, whether each quote version goes on to QC. The documents have no dossier field for this choice, so it is written to the decision log only.</p>
          {items.map((q) => (
            <div key={q.quote_version_id} className="rounded-lg border border-line bg-surface p-3">
              <div className="flex flex-wrap items-center gap-2"><IdChip id={q.quote_version_id} link={false} /><span className="text-[12px] text-muted">{plain(q.version_type) || q.version_type} · tier {q.selection_tier ?? '—'} · v{q.object_version}</span></div>
              <Verbatim text={q.quote_text ?? q.text} className="deva mt-1 block" />
              <div className="mt-2 flex gap-4">
                <label className="flex items-center gap-1.5"><input type="radio" name={q.quote_version_id} checked={pick[q.quote_version_id] === true} onChange={() => setPick((p) => ({ ...p, [q.quote_version_id]: true }))} />Goes to QC</label>
                <label className="flex items-center gap-1.5"><input type="radio" name={q.quote_version_id} checked={pick[q.quote_version_id] === false} onChange={() => setPick((p) => ({ ...p, [q.quote_version_id]: false }))} />Does not go on</label>
              </div>
            </div>
          ))}
          <Lines label="Reason (goes into the decision log)" value={reason} onChange={setReason} />
          <div className="flex gap-2">
            <button className={btn} disabled={busy || !chosen.length || !reason.trim()} onClick={save}>{busy ? 'Saving…' : `Record ${chosen.length} pick${chosen.length === 1 ? '' : 's'}`}</button>
            <button className="rounded-lg border border-line px-3 py-1.5 text-[13px]" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- Simple mode: one Approve button

export function ApproveAll({ ep, objectId, label = 'Approve' }: { ep: string; objectId: string; label?: string }) {
  const qc = useQueryClient()
  const expert = useExpert()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const pv = await fetch(`/api/episodes/${ep}/actions/approve_all/preview`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ object_id: objectId }) })
      const d = await pv.json()
      if (!pv.ok) throw new Error(d.detail)
      if (!d.can_confirm) throw new Error("It couldn't be approved yet: one of its checks isn't done.")
      const c = await fetch(`/api/episodes/${ep}/actions/confirm`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preview_id: d.preview_id }) })
      if (!c.ok) throw new Error((await c.json()).detail)
      await qc.invalidateQueries()
    } catch (e) { setErr(String((e as Error).message || e)) } finally { setBusy(false) }
  }
  return (
    <>
      <button className={btn} disabled={busy} onClick={go}>{busy ? 'Approving…' : label}</button>
      {err && <p role="alert" className="text-[13px] text-bad-fg">{plainError(err, expert)}</p>}
    </>
  )
}
