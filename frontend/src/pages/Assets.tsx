import { clsx } from 'clsx'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Clock, Download, Printer } from 'lucide-react'
import { useEid, useObjectHistory, useTimings, useValidation, type R, type TimeSpanData } from '../api'
import { TimeSpan } from '../timing'
import {
  Card, Collapse, Emphasis, Empty, ErrorBox, Field, H2, IdChip, IdList, Loading, PageHeader, QC_ONLY_GATES, Status,
  Verbatim, currentAuthoritative, speakerName,
} from '../ui'
import { plain } from '../labels'
import { ApprovalRow } from './Opportunities'
import { ApprovalAction } from '../actionForms'

type Kind = 'REEL' | 'CAROUSEL' | 'COMPILATION' | 'QUOTE_VERSION'
const KINDS: { kind: Kind; coll: string; idf: string; label: string }[] = [
  { kind: 'REEL', coll: 'reels', idf: 'reel_id', label: 'Reel' },
  { kind: 'CAROUSEL', coll: 'carousels', idf: 'carousel_id', label: 'Carousel' },
  { kind: 'COMPILATION', coll: 'compilations', idf: 'compilation_id', label: 'Compilation' },
  { kind: 'QUOTE_VERSION', coll: 'quote_versions', idf: 'quote_version_id', label: 'Quote card' },
]

export function allAssets(eid: R) {
  return KINDS.flatMap((k) => ((eid[k.coll] || []) as R[]).map((rec) => ({ ...k, id: rec[k.idf] as string, rec })))
}

function title(a: { kind: Kind; rec: R }) {
  return a.kind === 'QUOTE_VERSION' ? `${a.rec.version_type} quote version of ${a.rec.quote_id}` : a.rec.working_title
}

function editorialApproved(eid: R, id: string) {
  return (eid.approvals as R[]).some((x) => x.object_id === id && x.approval_type === 'EDITORIAL' && x.approval_status === 'APPROVED')
}

// ---------------------------------------------------------------- list

export default function Assets() {
  const { ep = '' } = useParams()
  const eid = useEid(ep)
  const times = useTimings(ep).data || {}
  if (eid.isLoading) return <Loading what="Loading assets" />
  if (eid.error) return <ErrorBox error={eid.error} what="assets" />
  const list = allAssets(eid.data!)
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Asset review</span>} title="Asset review"
        sub="Every developed piece, with its QC outcome and your approvals. Open one for the full review pack."
        right={list.length > 0 && <div className="flex gap-2">
          <a href={`/api/episodes/${ep}/timings.csv`} download title="One row per piece and per cut or slide: start and end in the episode, for the video editor" className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-medium hover:border-accent"><Download size={14} aria-hidden /> Timestamps (CSV)</a>
          <Link to={`/ep/${ep}/review-pack`} className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-medium hover:border-accent"><Printer size={14} aria-hidden /> Review pack (PDF)</Link>
        </div>} />
      {list.length === 0 && <Empty title="No pieces developed yet." next="Pieces appear after the Development stage." />}
      <div className="grid grid-cols-2 gap-4">
        {list.map((a) => {
          const auth = currentAuthoritative(a.rec)
          const accepted = editorialApproved(eid.data!, a.id)
          return (
            <Link key={a.id} to={`/ep/${ep}/assets/${a.id}`} className="block">
              <Card className="h-full transition-shadow hover:shadow-md">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11.5px] font-semibold uppercase tracking-wider text-accent-strong">{a.label}</span>
                  <IdChip id={a.id} link={false} /><span className="text-[12px] text-muted">v{a.rec.object_version}</span>
                  {accepted && <Status value="ACCEPTED" label="Accepted by you" />}
                </div>
                <div className={clsx('mt-2 font-display text-[16px] font-bold leading-snug', a.kind === 'QUOTE_VERSION' && 'text-[15px]')}>
                  {a.kind === 'QUOTE_VERSION' ? <Verbatim text={a.rec.quote_text} /> : title(a)}
                </div>
                <TimeSpan span={times[a.id]} className="mt-2" />
                <div className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px]">
                  {a.rec.recommendation_status && <><span className="text-muted">status</span><Status value={a.rec.recommendation_status} /></>}
                  {a.kind === 'QUOTE_VERSION' && <Status value={a.rec.version_type} />}
                  <span className="text-muted">QC</span><Status value={a.rec.qc_outcome ?? qcOutcomeOf(eid.data!, a.id)} label={a.rec.qc_outcome ?? qcOutcomeOf(eid.data!, a.id) ? undefined : 'Not run'} />
                  <span className="text-muted">score</span>{auth ? <><span className="font-mono">{auth.total_score}</span><Status value={auth.selection_tier} label={`tier ${auth.selection_tier}`} /></> : <Status value="UNTIERED" />}
                </div>
              </Card>
            </Link>
          )
        })}
      </div>
    </div>
  )
}

export function qcOutcomeOf(eid: R, id: string): string | null {
  const sums = (eid.qc_records as R[]).filter((q) => q.object_id === id && q.qc_outcome)
  return sums.length ? sums[sums.length - 1].qc_outcome : null
}

// ---------------------------------------------------------------- detail

export function AssetDetail() {
  const { ep = '', id = '' } = useParams()
  const eid = useEid(ep)
  if (eid.isLoading) return <Loading what="Loading the review pack" />
  if (eid.error) return <ErrorBox error={eid.error} what="this asset" />
  const a = allAssets(eid.data!).find((x) => x.id === id)
  if (!a) return <Empty title={`No asset called ${id} in this EID.`} next={<Link className="text-accent-strong underline" to={`/ep/${ep}/assets`}>Back to all assets</Link>} />
  return (
    <div>
      <Link to={`/ep/${ep}/assets`} className="no-print mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft size={14} aria-hidden /> All assets</Link>
      <AssetReview ep={ep} eid={eid.data!} a={a} />
    </div>
  )
}

/** One piece's review pack. In the printed pack (pack=true) the action buttons and the interactive version diff are left out. */
export function AssetReview({ ep, eid: d, a, pack = false }: { ep: string; eid: R; a: ReturnType<typeof allAssets>[number]; pack?: boolean }) {
  const id = a.id
  const r = a.rec
  const qcOutcome = r.qc_outcome ?? qcOutcomeOf(d, id)
  const auth = currentAuthoritative(r)
  const times = useTimings(ep).data || {}
  return (
    <div>
      <PageHeader
        eyebrow={<span className="flex items-center gap-2"><span className="font-semibold uppercase tracking-wider text-accent-strong">{a.label}</span><IdChip id={id} link={false} /></span>}
        title={a.kind === 'QUOTE_VERSION' ? `Quote card · ${plain(r.version_type)}` : r.working_title}
        right={pack ? undefined : <Link to={`/ep/${ep}/review-pack?only=${id}`} className="no-print inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-medium hover:border-accent"><Printer size={14} aria-hidden /> Print or save as PDF</Link>}
      />
      <Card className="mb-6">
        <div className="grid grid-cols-5 gap-4">
          <Field label="Version">v{r.object_version}</Field>
          <Field label="Status">{r.recommendation_status ? <Status value={r.recommendation_status} /> : <span className="text-muted">from your approval</span>}</Field>
          <Field label="QC outcome"><Status value={qcOutcome} label={qcOutcome ? undefined : 'Not run'} /></Field>
          <Field label="Authoritative score">{auth ? <span className="inline-flex items-center gap-2"><span className="font-mono text-[18px] font-semibold">{auth.total_score}</span><Status value={auth.selection_tier} label={`tier ${auth.selection_tier}`} /></span> : <Status value="UNTIERED" label="No score for this version" />}</Field>
          <Field label="Production">{r.production_status ? <Status value={r.production_status} /> : '—'}</Field>
        </div>
        <div className="mt-4 border-t border-line pt-3"><Field label="Where in the episode"><TimeSpan span={times[id]} label={false} className="text-[14px]" /></Field></div>
      </Card>

      {a.kind === 'REEL' && <ReelBody eid={d} r={r} times={times} />}
      {a.kind === 'COMPILATION' && <CompilationBody eid={d} r={r} times={times} />}
      {a.kind === 'CAROUSEL' && <CarouselBody eid={d} r={r} times={times} />}
      {a.kind === 'QUOTE_VERSION' && <QuoteBody eid={d} r={r} />}

      <ScoreBreakdown r={r} />
      <ClaimPresentations eid={d} list={r.claim_presentations || []} />
      <H2 right={pack ? undefined : <span className="no-print"><ApprovalAction ep={ep} objectId={id} /></span>}>Approvals</H2>
      {(d.approvals as R[]).filter((x) => x.object_id === id).length
        ? <div className="space-y-2">{(d.approvals as R[]).filter((x) => x.object_id === id).map((x) => <ApprovalRow key={x.approval_id} a={x} />)}</div>
        : <Empty title="No approvals recorded for this piece." />}
      <Gates r={r} ep={ep} id={id} />
      <QcRecords eid={d} id={id} />
      {pack ? <VersionList ep={ep} id={id} /> : <VersionHistory ep={ep} id={id} />}
    </div>
  )
}

// ---------------------------------------------------------------- reel / compilation

type Times = Record<string, TimeSpanData>

function CutList({ eid, r, times }: { eid: R; r: R; times: Times }) {
  const id = r.reel_id || r.compilation_id
  const all = (eid.cuts as R[]).filter((c) => c.parent_object_id === id)
  const listed = (r.cut_ids as string[]).map((cid) => all.find((c) => c.cut_id === cid)).filter(Boolean) as R[]
  const removed = all.filter((c) => !r.cut_ids.includes(c.cut_id))
  const segs = new Map((eid.transcript_segments as R[]).map((s) => [s.segment_id, s]))
  const onScreen = (r.on_screen_text || []) as R[]
  const row = (c: R, isRemoved: boolean, i: number) => (
    <li key={c.cut_id} className={clsx('rounded-xl border border-line p-4', isRemoved ? 'bg-none-bg opacity-60' : 'bg-surface')} data-removed={isRemoved || undefined}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="grid h-6 w-6 place-items-center rounded-full bg-accent-soft font-mono text-[12px] font-semibold text-accent-strong">{isRemoved ? '–' : i + 1}</span>
        <IdChip id={c.cut_id} link={false} />
        <span className="text-[12.5px] font-semibold uppercase tracking-wider">{plain(c.cut_purpose)}</span>
        <span className="text-[12px] text-muted">position {c.cut_order} · v{c.object_version}</span>
        {isRemoved && <Status value="NOT_EVALUATED" label="Removed from this version" />}
        <Status value={c.timestamp_status} />
      </div>
      <TimeSpan span={times[c.cut_id]} className="mt-1.5" />
      <div className="mt-2 space-y-2">
        {(c.source_segment_ids as string[]).map((sid) => {
          const s = segs.get(sid)
          return (
            <div key={sid} className="grid grid-cols-[130px_1fr] gap-3">
              <div className="text-[12px]"><div className="font-semibold">{speakerName(eid, s?.speaker_id) ?? <span className="italic text-warn-fg">No speaker</span>}</div><IdChip id={sid} /></div>
              <Verbatim text={s?.original_text} className={clsx('text-[14.5px]', isRemoved && 'line-through decoration-1')} />
            </div>
          )
        })}
      </div>
      {onScreen.filter((t) => t.cut_id === c.cut_id).map((t, k) => (
        <div key={k} className="mt-2 rounded-lg bg-accent-soft px-3 py-1.5 text-[13px]"><span className="mr-2 text-[11px] font-semibold uppercase tracking-wider text-accent-strong">On screen</span><Verbatim text={t.text} /></div>
      ))}
      <div className="mt-2"><Collapse summary="Editing and transition notes"><div className="space-y-1 text-[13px] text-muted"><p><Verbatim text={c.editing_notes} /></p><p><Verbatim text={c.transition_notes} /></p></div></Collapse></div>
    </li>
  )
  return (
    <>
      <H2>Cut list</H2>
      <ol className="space-y-3">{listed.map((c, i) => row(c, false, i))}</ol>
      {removed.length > 0 && (
        <>
          <div className="mt-4 text-[12.5px] text-muted">Cuts removed in a later version (kept on record; see DEF-006):</div>
          <ol className="mt-2 space-y-3">{removed.map((c, i) => row(c, true, i))}</ol>
        </>
      )}
    </>
  )
}

function ReelBody({ eid, r, times }: { eid: R; r: R; times: Times }) {
  return (
    <>
      <Card className="mb-2">
        <div className="text-[11.5px] font-semibold uppercase tracking-wider text-muted">Hook · {plain(r.hook_type)}</div>
        <div className="mt-1 font-display text-[22px] font-bold leading-snug"><Verbatim text={r.hook} /></div>
        <div className="mt-4 text-[11.5px] font-semibold uppercase tracking-wider text-muted">On-screen text</div>
        <ul className="mt-1 space-y-1">{(r.on_screen_text as R[]).map((t, i) => <li key={i} className="flex items-center gap-2 text-[14px]"><IdChip id={t.cut_id} link={false} /><Verbatim text={t.text} /> <span className="text-[11px] text-muted">{t.language}</span></li>)}</ul>
        {r.central_question && <div className="mt-4"><Field label="Central question"><Verbatim text={r.central_question} /></Field></div>}
      </Card>
      <CutList eid={eid} r={r} times={times} />
      <Card className="mt-4 grid grid-cols-[1fr_200px] gap-6">
        <Field label="Caption"><Verbatim text={r.caption} /></Field>
        <Field label="Estimated duration"><span className="inline-flex items-center gap-1.5 font-mono"><Clock size={14} aria-hidden />{r.estimated_duration_seconds} s</span><div className="text-[12px] text-muted">{r.aspect_ratio}</div></Field>
      </Card>
      <div className="mt-3"><Collapse summary="Editorial rationale"><p className="text-[13.5px]"><Verbatim text={r.editorial_rationale} /></p></Collapse></div>
    </>
  )
}

function CompilationBody({ eid, r, times }: { eid: R; r: R; times: Times }) {
  const np = r.narrative_progression || {}
  return (
    <>
      <Card className="mb-2">
        <Field label={`Theme · ${plain(r.compilation_type)}`}><p className="text-[14.5px]">{r.editorial_theme}</p></Field>
        {np.spine_question && <div className="mt-3"><Field label="Spine question"><Verbatim text={np.spine_question} /></Field></div>}
        {np.viewer_promise && <div className="mt-3"><Field label="Viewer promise"><Verbatim text={np.viewer_promise} /></Field></div>}
      </Card>
      <CutList eid={eid} r={r} times={times} />
      <Card className="mt-4 grid grid-cols-[1fr_200px] gap-6">
        <Field label="Structure"><Verbatim text={np.structure} /></Field>
        <Field label="Estimated duration"><span className="inline-flex items-center gap-1.5 font-mono"><Clock size={14} aria-hidden />{r.estimated_duration_seconds} s</span></Field>
      </Card>
      <div className="mt-3"><Collapse summary="Editorial rationale"><p className="text-[13.5px]"><Verbatim text={r.editorial_rationale} /></p></Collapse></div>
    </>
  )
}

// ---------------------------------------------------------------- carousel

function CarouselBody({ eid, r, times }: { eid: R; r: R; times: Times }) {
  const slides = (r.slide_ids as string[]).map((sid) => (eid.slides as R[]).find((s) => s.slide_id === sid)).filter(Boolean) as R[]
  return (
    <>
      <Card className="mb-4"><Field label="Central idea"><p className="text-[14.5px]">{r.central_idea}</p></Field></Card>
      <H2>Slides</H2>
      <div className="grid grid-cols-3 gap-5">
        {slides.map((s) => (
          <div key={s.slide_id}>
            <div className="mx-auto aspect-[4/5] w-full max-w-[300px] overflow-hidden rounded-[28px] border-[6px] border-ink bg-surface shadow-md">
              <div className="flex h-full flex-col p-5">
                <div className="flex items-center justify-between text-[10px] text-muted"><span>{s.slide_order} / {slides.length}</span><span className="uppercase tracking-wider">{s.slide_type}</span></div>
                <div className="mt-3 font-display text-[18px] font-bold leading-snug"><Emphasis text={s.headline} /></div>
                <div className="mt-3 whitespace-pre-wrap text-[13px] leading-relaxed"><Emphasis text={s.body_text} /></div>
              </div>
            </div>
            <div className="mx-auto mt-2 max-w-[300px] space-y-1.5 text-[12.5px]">
              <div className="flex flex-wrap items-center gap-1"><IdChip id={s.slide_id} link={false} /><span className="text-muted">v{s.object_version}</span><IdList ids={s.claim_ids} empty="" /></div>
              <TimeSpan span={times[s.slide_id]} label={false} />
              <Collapse summary="Visual direction"><div className="space-y-1 text-muted">{String(s.visual_direction || '').split(' | ').map((p: string, i: number) => <div key={i}>{p}</div>)}</div></Collapse>
            </div>
          </div>
        ))}
      </div>
      <div className="mt-3"><Collapse summary="Editorial rationale"><p className="text-[13.5px]">{r.editorial_rationale}</p></Collapse></div>
    </>
  )
}

// ---------------------------------------------------------------- quote

function QuoteBody({ eid, r }: { eid: R; r: R }) {
  const base = (eid.quotes as R[]).find((q) => q.quote_id === r.quote_id)
  const segs = (eid.transcript_segments as R[]).filter((s) => r.source_segment_ids?.includes(s.segment_id))
  return (
    <>
      <div className="mb-4 grid grid-cols-[1fr_320px] gap-5">
        <div className="grid place-items-center rounded-3xl bg-ink px-10 py-12 text-canvas">
          <div className="max-w-[520px] text-center">
            <div className="font-display text-[22px] font-bold leading-relaxed"><Verbatim text={r.quote_text} className="!leading-relaxed" /></div>
            <div className="mt-4 text-[13px] opacity-80">— {speakerName(eid, base?.speaker_id)}</div>
          </div>
        </div>
        <Card>
          <Field label="Version type"><Status value={r.version_type} /></Field>
          <div className="mt-3"><Field label="Language">{plain(r.language)}</Field></div>
          <div className="mt-3"><Field label="Wording check"><Status value={r.source_match_status} /></Field></div>
          <div className="mt-3"><Field label="Visual presentation"><span className="text-[13px]"><Verbatim text={r.visual_presentation} /></span></Field></div>
        </Card>
      </div>
      <Card className="mb-2">
        <Field label={<span className="inline-flex items-center gap-2">Base quote <IdChip id={r.quote_id} link={false} /></span>}><Verbatim text={base?.original_text} className="text-[15px]" /></Field>
        <div className="mt-4 text-[11.5px] font-semibold uppercase tracking-wider text-muted">Source segments</div>
        {segs.map((s) => <div key={s.segment_id} className="mt-2 grid grid-cols-[130px_1fr] gap-3"><div className="text-[12px]"><div className="font-semibold">{speakerName(eid, s.speaker_id)}</div><IdChip id={s.segment_id} /></div><Verbatim text={s.original_text} className="text-[14px]" /></div>)}
      </Card>
      <div className="mt-3"><Collapse summary="Editorial rationale"><p className="text-[13.5px]"><Verbatim text={r.editorial_rationale} /></p></Collapse></div>
    </>
  )
}

// ---------------------------------------------------------------- shared blocks

function ScoreBreakdown({ r }: { r: R }) {
  const refs = (r.scoring_references || []) as R[]
  const auth = currentAuthoritative(r)
  const shown = auth || refs[refs.length - 1]
  if (!shown) return null
  return (
    <>
      <H2 right={<span className="text-[12.5px] text-muted">{refs.length} scoring reference{refs.length === 1 ? '' : 's'} on record</span>}>Score breakdown</H2>
      <Card>
        <div className="mb-3 flex flex-wrap items-center gap-2 text-[13px]">
          <span className="font-semibold">{plain(shown.scoring_role)} score</span><span className="text-muted">{shown.scoring_model_id} model {shown.scoring_model_version} · scored on v{shown.scored_object_version} by {shown.scored_by} · {shown.scored_at}</span>
          {!auth && <Status value="UNTIERED" label="not the current version" />}
        </div>
        <div className="grid grid-cols-7 gap-2">
          {(shown.individual_criterion_scores as R[]).map((c) => (
            <div key={c.criterion_id} className="rounded-xl border border-line bg-surface-2 p-2.5 text-center" title={c.rationale}>
              <div className="font-mono text-[11px] text-muted">{c.criterion_id}</div>
              <div className="mt-1 font-display text-[22px] font-extrabold">{c.score ?? '—'}<span className="text-[12px] font-medium text-muted">/5</span></div>
              <div className="text-[10.5px] text-muted">{plain(c.confidence)} confidence</div>
            </div>
          ))}
        </div>
        <div className="mt-3 flex items-center gap-2"><span className="text-[13px] text-muted">Total</span><span className="font-mono text-[18px] font-semibold">{shown.total_score}</span><Status value={shown.selection_tier} label={`tier ${shown.selection_tier}`} /></div>
        <div className="mt-3"><Collapse summary="Criterion rationale and scoring notes">
          <div className="space-y-2 text-[13px]">
            {(shown.individual_criterion_scores as R[]).map((c) => <div key={c.criterion_id}><span className="font-mono text-[12px] font-semibold">{c.criterion_id}</span> {c.rationale}{c.weaknesses && <span className="text-muted"> Weakness: {c.weaknesses}</span>}</div>)}
            <p className="text-muted">{shown.scoring_notes}</p>
          </div>
        </Collapse></div>
      </Card>
    </>
  )
}

function ClaimPresentations({ eid, list }: { eid: R; list: R[] }) {
  if (!list.length) return null
  return (
    <>
      <H2>How claims are presented</H2>
      <Card className="p-0">
        <table className="w-full text-[13px]">
          <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
            <th className="px-4 py-2 font-semibold">Claim</th><th className="px-4 py-2 font-semibold">Fact-check</th><th className="px-4 py-2 font-semibold">How it's shown</th><th className="px-4 py-2 font-semibold">Where</th><th className="px-4 py-2 font-semibold">Notes</th>
          </tr></thead>
          <tbody>
            {list.map((p, i) => {
              const c = (eid.factual_claims as R[]).find((x) => x.claim_id === p.claim_id)
              return (
                <tr key={i} className="border-b border-line align-top last:border-0">
                  <td className="px-4 py-2"><IdChip id={p.claim_id} /></td>
                  <td className="px-4 py-2"><Status value={c?.verification_status} /></td>
                  <td className="px-4 py-2"><Status value={p.presentation_mode} tone="info" />{p.context_added && <div className="mt-1 text-[12px]">Context added: {p.context_text}</div>}</td>
                  <td className="px-4 py-2 font-mono text-[12px]">{p.location}</td>
                  <td className="px-4 py-2 text-muted"><Verbatim text={p.notes} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </Card>
    </>
  )
}

function Gates({ r, ep, id }: { r: R; ep: string; id: string }) {
  const val = useValidation(ep)
  const unresolved = (val.data?.unresolved || []).filter((u: R) => u.object === id)
  return (
    <>
      <H2>Release checks</H2>
      <Card className="p-0">
        <table className="w-full text-[13px]">
          <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
            <th className="px-4 py-2 font-semibold">Check</th><th className="px-4 py-2 font-semibold">Result</th><th className="px-4 py-2 font-semibold">Evidence</th>
          </tr></thead>
          <tbody>
            {((r.gate_results || []) as R[]).map((g) => {
              const qcOnly = QC_ONLY_GATES.includes(g.gate_code)
              return (
                <tr key={g.gate_code} className="border-b border-line align-top last:border-0">
                  <td className="px-4 py-2 text-[13px]"><span title={`Stored as ${g.gate_code}`}>{plain(g.gate_code)}</span>{qcOnly && <span className="ml-2 rounded-md bg-info-bg px-1.5 py-px font-sans text-[10.5px] font-semibold text-info-fg" title="The validator never computes this gate (gap G-20). QC's decision is in the QC records below.">QC-only · G-20</span>}</td>
                  <td className="px-4 py-2"><Status value={g.result} /></td>
                  <td className="px-4 py-2 text-muted">{g.evidence}<div className="text-[11.5px]">evaluated on v{g.evaluated_object_version} · {g.evaluated_at}</div></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </Card>
      <div className="mt-2 text-[12px] text-muted">Checks marked QC-only · G-20 are judged by QC, not the validator, so they show “Not checked” here even when QC passed them. QC's own results are in the QC records below.</div>
      {unresolved.map((u: R, i: number) => <div key={i} className="mt-2 rounded-xl bg-info-bg px-3 py-2 text-[13px] text-info-fg">Validator unresolved ({u.rule}): {u.message}</div>)}
    </>
  )
}

const SEV_ORDER = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']

function QcRecords({ eid, id }: { eid: R; id: string }) {
  const recs = (eid.qc_records as R[]).filter((q) => q.object_id === id)
  const stages = [...new Set(recs.map((q) => q.evaluation_stage))]
  if (!recs.length) return (<><H2>QC records</H2><Empty title="No QC records for this piece yet." /></>)
  return (
    <>
      <H2 right={<span className="text-[12.5px] text-muted">{recs.length} records</span>}>QC records</H2>
      <div className="space-y-5">
        {stages.map((st) => {
          const rs = recs.filter((q) => q.evaluation_stage === st)
          const summary = rs.find((q) => q.qc_type === 'EVALUATION_SUMMARY')
          return (
            <Card key={st}>
              <div className="mb-3 flex items-center gap-2">
                <span className="font-display text-[15px] font-bold">{plain(st)}</span>
                {summary && <><span className="text-[13px] text-muted">outcome</span><Status value={summary.qc_outcome} /></>}
                <span className="text-[12.5px] text-muted">on v{rs[0].object_version}</span>
              </div>
              <ul className="space-y-2">
                {rs.slice().sort((a, b) => SEV_ORDER.indexOf(a.severity) - SEV_ORDER.indexOf(b.severity)).map((q) => (
                  <li key={q.qc_id} className={clsx('rounded-xl border-l-4 bg-surface-2 p-3',
                    q.severity === 'CRITICAL' || q.severity === 'HIGH' ? 'border-bad-fg' : q.severity === 'MEDIUM' ? 'border-warn-fg' : 'border-line')}>
                    <div className="flex flex-wrap items-center gap-2 text-[13px]">
                      <IdChip id={q.qc_id} link={false} /><span className="font-semibold" title={`Stored as ${q.qc_type}`}>{plain(q.qc_type)}</span><Status value={q.qc_status} /><Status value={q.severity} label={`${plain(q.severity)} severity`} />
                      {q.qc_outcome && <Status value={q.qc_outcome} />}
                      <span className="text-[12px] text-muted">{q.reviewer} · {q.reviewed_at}</span>
                    </div>
                    {q.issues?.length > 0 && <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[13px]">{q.issues.map((x: string, i: number) => <li key={i}><Verbatim text={x} /></li>)}</ul>}
                    {q.corrective_action && <div className="mt-1.5 text-[13px]"><span className="font-semibold">Corrective action:</span> <Verbatim text={q.corrective_action} /></div>}
                  </li>
                ))}
              </ul>
            </Card>
          )
        })}
      </div>
    </>
  )
}

function stringify(v: unknown) {
  return typeof v === 'string' ? v : JSON.stringify(v, null, 2)
}

function VersionList({ ep, id }: { ep: string; id: string }) {
  const hist = useObjectHistory(ep, id)
  return (
    <>
      <H2>Version history</H2>
      <div className="text-[13px]">
        {hist.isLoading ? 'Reading history snapshots…' : hist.error ? 'Version history could not be read.' : (hist.data || []).map((s, i) => (
          <span key={i} className="mr-3">v{s.object_version} <span className="text-muted">(dossier v{s.first_eid_version}{s.last_eid_version !== s.first_eid_version && `–v${s.last_eid_version}`})</span></span>
        ))}
        <div className="mt-1 text-[12px] text-muted">The field-by-field comparison is on the piece's page in the console.</div>
      </div>
    </>
  )
}

function VersionHistory({ ep, id }: { ep: string; id: string }) {
  const hist = useObjectHistory(ep, id)
  const states = hist.data || []
  const [pair, setPair] = useState<[number, number] | null>(null)
  const [a, b] = pair ?? [Math.max(0, states.length - 2), states.length - 1]
  const diff = useMemo(() => {
    if (states.length < 2) return []
    const A = states[a].record, B = states[b].record
    const keys = [...new Set([...Object.keys(A), ...Object.keys(B)])]
    return keys.filter((k) => JSON.stringify(A[k]) !== JSON.stringify(B[k])).map((k) => ({ k, before: A[k], after: B[k] }))
  }, [states, a, b])
  return (
    <>
      <H2>Version history</H2>
      {hist.isLoading && <Loading what="Reading history snapshots" />}
      {hist.error && <ErrorBox error={hist.error} what="the version history" />}
      {states.length > 0 && (
        <Card>
          <ol className="mb-4 flex flex-wrap gap-2 text-[12.5px]">
            {states.map((s, i) => (
              <li key={i} className={clsx('rounded-lg border px-2.5 py-1', (i === a || i === b) ? 'border-accent bg-accent-soft' : 'border-line')}>
                <span className="font-semibold">v{s.object_version}</span> <span className="text-muted">EID v{s.first_eid_version}{s.last_eid_version !== s.first_eid_version && `–v${s.last_eid_version}`}</span>
              </li>
            ))}
          </ol>
          {states.length < 2 ? <div className="text-muted">Only one saved state, so there is nothing to compare.</div> : (
            <>
              <div className="mb-3 flex items-center gap-2 text-[13px]">
                Compare
                <select aria-label="Earlier state" value={a} onChange={(e) => setPair([Number(e.target.value), b])} className="rounded-lg border border-line bg-surface px-2 py-1">
                  {states.map((s, i) => <option key={i} value={i}>v{s.object_version} (EID v{s.first_eid_version})</option>)}
                </select>
                with
                <select aria-label="Later state" value={b} onChange={(e) => setPair([a, Number(e.target.value)])} className="rounded-lg border border-line bg-surface px-2 py-1">
                  {states.map((s, i) => <option key={i} value={i}>v{s.object_version} (EID v{s.first_eid_version})</option>)}
                </select>
                <span className="text-muted">· {diff.length} field{diff.length === 1 ? '' : 's'} changed</span>
              </div>
              <div className="text-[12px] text-muted">Each box is a distinct saved state. Status-only changes keep the same version number (convention G-24), so two states can share one.</div>
              <div className="mt-3 space-y-3">
                {diff.map(({ k, before, after }) => (
                  <div key={k}>
                    <div className="mb-1 font-mono text-[12px] font-semibold">{k}</div>
                    <div className="grid grid-cols-2 gap-2">
                      <pre className="deva max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-bad-bg/60 p-2 text-[12px]">{before === undefined ? '(absent)' : stringify(before)}</pre>
                      <pre className="deva max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-ok-bg/60 p-2 text-[12px]">{after === undefined ? '(absent)' : stringify(after)}</pre>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </Card>
      )}
    </>
  )
}
