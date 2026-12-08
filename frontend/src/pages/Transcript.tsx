import { clsx } from 'clsx'
import { useEffect, useMemo, useState } from 'react'
import { useLocation, useParams, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import { useEid, type R } from '../api'
import { useExpert } from '../mode'
import { plain } from '../labels'
import { Card, ErrorBox, IdChip, Loading, PageHeader, Status, Verbatim, fmtMs, speakerName } from '../ui'

export default function Transcript() {
  const expert = useExpert()
  const { ep = '' } = useParams()
  const eid = useEid(ep)
  const loc = useLocation()
  const [sp] = useSearchParams()
  const [q, setQ] = useState(() => sp.get('q') || '')
  const [onlyClaims, setOnlyClaims] = useState(false)

  const d = eid.data
  const { trv, segments } = useMemo(() => {
    if (!d) return { trv: null, segments: [] as R[] }
    const trv = (d.transcript_versions as R[]).find((t) => t.transcript_version_id === d.episode?.current_transcript_version_id) || d.transcript_versions[0]
    const byId = new Map((d.transcript_segments as R[]).map((s) => [s.segment_id, s]))
    const order = ((trv?.segment_membership || []) as R[]).slice().sort((a, b) => a.order_index - b.order_index)
    return { trv, segments: order.map((m) => byId.get(m.segment_id)).filter(Boolean) as R[] }
  }, [d])

  useEffect(() => {
    if (loc.hash && segments.length) {
      document.getElementById(loc.hash.slice(1))?.scrollIntoView({ block: 'center' })
    }
  }, [loc.hash, segments.length])

  if (eid.isLoading) return <Loading what="Loading the transcript" />
  if (eid.error) return <ErrorBox error={eid.error} what="the transcript" />

  const needle = q.trim().toLowerCase()
  const shown = segments.filter((s) => {
    if (onlyClaims && !(s.factual_claim_ids?.length || s.sensitivity_flag_ids?.length)) return false
    if (!needle) return true
    const hay = [s.segment_id, s.original_text, speakerName(d!, s.speaker_id), ...(s.factual_claim_ids || []), ...(s.sensitivity_flag_ids || [])].join(' ').toLowerCase()
    return hay.includes(needle)
  })
  const target = loc.hash.slice(1)

  return (
    <div>
      <PageHeader
        eyebrow={<span><span className="font-mono">{ep}</span> › Transcript</span>}
        title="Transcript"
        sub={<>Working transcript <IdChip id={trv?.transcript_version_id} link={false} /> <Status value={trv?.version_status} /> · {segments.length} segments, shown verbatim in the order of the transcript version.</>}
      />
      <div className="sticky top-0 z-10 -mx-2 mb-4 flex items-center gap-3 bg-canvas/95 px-2 py-2 backdrop-blur">
        <label className="flex flex-1 items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2 focus-within:border-accent">
          <Search size={16} className="text-muted" aria-hidden />
          <span className="sr-only">Search the transcript</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search text, speaker, SEG_, CLM_ or SFL_ IDs" className="w-full bg-transparent text-[14px] outline-none" />
        </label>
        <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={onlyClaims} onChange={(e) => setOnlyClaims(e.target.checked)} /> Only segments with claims or flags</label>
        <span className="text-[13px] text-muted" aria-live="polite">{shown.length} shown</span>
      </div>

      <Card className="p-0">
        <ol>
          {shown.map((s) => {
            if (s.segment_type === 'OTHER') {
              return (
                <li key={s.segment_id} id={s.segment_id} className="border-b border-line bg-surface-2 px-5 py-3">
                  <div className="flex items-center justify-between">
                    <h3 className="font-display text-[15px] font-bold">{s.original_text}</h3>
                    <IdChip id={s.segment_id} link={false} />
                  </div>
                </li>
              )
            }
            const spk = speakerName(d!, s.speaker_id)
            const isNonSpeech = s.segment_type === 'NON_SPEECH'
            return (
              <li key={s.segment_id} id={s.segment_id}
                className={clsx('grid grid-cols-[150px_1fr] gap-4 border-b border-line px-5 py-3 last:border-0', target === s.segment_id && 'bg-accent-soft')}>
                <div className="text-[12.5px]">
                  {spk
                    ? <div className="font-semibold">{spk}</div>
                    : <div className="font-semibold italic text-warn-fg" title="No speaker is known for this segment">{isNonSpeech ? 'Non-speech' : 'No speaker'}</div>}
                  <div className="mt-0.5 flex items-center gap-1.5 text-muted">
                    <span className="font-mono">{fmtMs(s.start_ms) ?? '—:—'}</span>
                    <Status value={s.timestamp_status} className="!px-1.5 !text-[10px]" />
                  </div>
                  <div className="mt-1"><IdChip id={s.segment_id} link={false} /></div>
                </div>
                <div>
                  <Verbatim text={s.original_text} className={clsx('text-[15px]', isNonSpeech && 'italic text-muted')} />
                  {(s.factual_claim_ids?.length > 0 || s.sensitivity_flag_ids?.length > 0) && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {(s.factual_claim_ids || []).map((c: string) => <IdChip key={c} id={c} className="!border-info-fg/30 !bg-info-bg !text-info-fg" />)}
                      {(s.sensitivity_flag_ids || []).map((f: string) => {
                        const flag = (d!.sensitivity_flags as R[]).find((x) => x.flag_id === f)
                        return <span key={f} title={flag?.description} className="inline-flex items-center gap-1 rounded-md bg-warn-bg px-1.5 py-px font-mono text-[11px] text-warn-fg">{expert ? `${f} · ${flag?.severity}` : `Sensitive · ${plain(flag?.severity)}`}</span>
                      })}
                    </div>
                  )}
                </div>
              </li>
            )
          })}
        </ol>
        {shown.length === 0 && <div className="p-10 text-center text-muted">No segment matches “{q}”. Try a shorter word, or clear the search.</div>}
      </Card>
    </div>
  )
}
