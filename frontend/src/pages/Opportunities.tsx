import { useExpert } from '../mode'
import { useEffect, useMemo, useState } from 'react'
import { useLocation, useParams } from 'react-router-dom'
import { useEid, useTimings, useValidation, type R, type TimeSpanData } from '../api'
import { TimeSpan } from '../timing'
import { ShortlistAction } from '../actionForms'
import { Card, Collapse, ErrorBox, Field, IdChip, IdList, Loading, PageHeader, Status, Tabs, currentAuthoritative, scoreOf } from '../ui'
import { plain } from '../labels'

const ASSET_COLL: Record<string, [string, string]> = {
  REEL: ['reels', 'reel_id'], CAROUSEL: ['carousels', 'carousel_id'], COMPILATION: ['compilations', 'compilation_id'], QUOTE: ['quote_versions', 'quote_version_id'],
}

function bestPrelim(o: R) {
  return Math.max(...((o.format_recommendations || []) as R[]).map((f) => f.scoring_reference?.total_score ?? 0), 0)
}

export function ApprovalRow({ a, warning }: { a: R; warning?: R }) {
  return (
    <div className="rounded-xl border border-line bg-surface-2 p-3 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <IdChip id={a.approval_id} link={false} />
        <span className="font-semibold">{plain(a.approval_type)} approval</span>
        <Status value={a.approval_status} />
        <span className="text-muted">on v{a.object_version} · {a.actor} · {a.decision_at}</span>
      </div>
      {a.conditions?.length > 0 && <ul className="mt-1.5 list-disc pl-5">{a.conditions.map((c: string, i: number) => <li key={i}>Condition: {c}</li>)}</ul>}
      {a.notes && <div className="mt-1 text-muted">{a.notes}</div>}
      {warning && <div className="mt-1.5 rounded-lg bg-warn-bg px-2 py-1 text-warn-fg">Validator warning (rule {warning.rule}): {warning.message}</div>}
    </div>
  )
}

function OppCard({ o, rank, eid, warnings, span }: { o: R; rank: number; eid: R; warnings: R[]; span?: TimeSpanData }) {
  const stories = (eid.stories as R[]).filter((s) => o.source_story_ids?.includes(s.story_id))
  const insights = (eid.insights as R[]).filter((s) => o.source_insight_ids?.includes(s.insight_id))
  const approvals = (eid.approvals as R[]).filter((a) => a.object_id === o.opportunity_id)
  const flags = (eid.sensitivity_flags as R[]).filter((f) => o.sensitivity_flag_ids?.includes(f.flag_id))
  return (
    <Card id={o.opportunity_id} className="scroll-mt-6">
      <div className="flex items-start gap-4">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-accent-soft font-display font-extrabold text-accent-strong" title="Rank by best first score">{rank}</div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <IdChip id={o.opportunity_id} link={false} />
            <Status value={o.recommendation_status} />
            <span className="text-[12.5px] text-muted">tier</span><Status value={o.opportunity_tier} label={o.opportunity_tier ? `Tier ${o.opportunity_tier}` : 'No tier'} title="Overall tier for this opportunity" />
            <span className="text-[12.5px] text-muted">v{o.object_version}</span>
          </div>
          <h3 className="mt-1.5 font-display text-[17px] font-bold leading-snug">{o.working_title}</h3>
          <p className="mt-1 text-[13.5px] text-muted">{o.audience_question}</p>
          <TimeSpan span={span} className="mt-1.5" />
        </div>
      </div>

      <div className="mt-4 overflow-hidden rounded-xl border border-line">
        <table className="w-full text-[13px]">
          <thead><tr className="bg-surface-2 text-left text-[11px] uppercase tracking-wider text-muted">
            <th className="px-3 py-2 font-semibold">Format</th><th className="px-3 py-2 font-semibold">Recommended</th>
            <th className="px-3 py-2 font-semibold">First score</th><th className="px-3 py-2 font-semibold">Final score (made piece)</th>
          </tr></thead>
          <tbody>
            {(o.format_recommendations as R[]).map((f) => {
              const pre = scoreOf(f.scoring_reference)
              const [coll, idf] = ASSET_COLL[f.format] || []
              const dev = f.developed_asset_id && coll ? (eid[coll] as R[]).find((x) => x[idf] === f.developed_asset_id) : null
              const auth = dev ? currentAuthoritative(dev) : null
              return (
                <tr key={f.format} className="border-t border-line">
                  <td className="px-3 py-2 font-semibold">{plain(f.format)}</td>
                  <td className="px-3 py-2">{f.recommended ? 'Yes' : 'No'}</td>
                  <td className="px-3 py-2"><span className="font-mono">{pre.total ?? '—'}</span> {pre.tier && <Status value={pre.tier} label={`Tier ${pre.tier}`} />}</td>
                  <td className="px-3 py-2">
                    {f.developed_asset_id ? (
                      <span className="inline-flex items-center gap-2">
                        <IdChip id={f.developed_asset_id} />
                        {auth ? <><span className="font-mono">{auth.total_score}</span><Status value={auth.selection_tier} label={`Tier ${auth.selection_tier}`} /></>
                          : <Status value="UNTIERED" label="No final score yet" />}
                      </span>
                    ) : <span className="text-muted">not made</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-4 grid grid-cols-3 gap-4 text-[13px]">
        <Field label="Stories">{stories.length ? stories.map((s) => <div key={s.story_id} className="mb-1"><IdChip id={s.story_id} link={false} /> {s.title}</div>) : <span className="text-muted">none</span>}</Field>
        <Field label="Insights">{insights.length ? insights.map((s) => <div key={s.insight_id} className="mb-1"><IdChip id={s.insight_id} link={false} /> {s.insight_title}</div>) : <span className="text-muted">none</span>}</Field>
        <Field label="Flags">{flags.length ? flags.map((f) => <div key={f.flag_id} className="mb-1 flex items-center gap-1.5"><IdChip id={f.flag_id} link={false} /><Status value={f.severity} /> <span className="text-muted">{plain(f.flag_category)}</span></div>) : <span className="text-muted">none</span>}</Field>
      </div>
      <div className="mt-3 text-[13px]"><Field label="Claims"><IdList ids={o.claim_ids} empty="none" /></Field></div>

      {approvals.length > 0 && (
        <div className="mt-4">
          <div className="mb-1.5 text-[11.5px] font-semibold uppercase tracking-wider text-muted">Your approval</div>
          <div className="space-y-2">{approvals.map((a) => <ApprovalRow key={a.approval_id} a={a} warning={warnings.find((w) => w.object === a.approval_id)} />)}</div>
        </div>
      )}
      <div className="mt-4">
        <Collapse summary="Description and editorial reasoning">
          <div className="space-y-2 text-[13.5px]"><p>{o.description}</p><p className="text-muted">{o.editorial_reasoning}</p></div>
        </Collapse>
      </div>
    </Card>
  )
}

export default function Opportunities() {
  const expert = useExpert()
  const { ep = '' } = useParams()
  const eid = useEid(ep)
  const times = useTimings(ep).data || {}
  const val = useValidation(ep)
  const loc = useLocation()
  const [tab, setTab] = useState('all')
  const ranked = useMemo(() => ((eid.data?.content_opportunities || []) as R[]).slice().sort((a, b) => bestPrelim(b) - bestPrelim(a)), [eid.data])
  useEffect(() => { if (loc.hash && ranked.length) document.getElementById(loc.hash.slice(1))?.scrollIntoView() }, [loc.hash, ranked.length])
  if (eid.isLoading) return <Loading what="Loading opportunities" />
  if (eid.error) return <ErrorBox error={eid.error} what="opportunities" />
  const shown = ranked.filter((o) => tab === 'all' || o.recommendation_status === tab)
  const n = (s: string) => ranked.filter((o) => o.recommendation_status === s).length
  return (
    <div>
      <PageHeader eyebrow={expert ? <span><span className="font-mono">{ep}</span> › Opportunities</span> : undefined} title={expert ? 'Opportunities' : 'Ideas'}
        sub="Ideas found in the episode, best first-score first. The ones you selected show your approval."
        right={<ShortlistAction ep={ep} label="Shortlist decision…" />} />
      <Tabs value={tab} onChange={setTab} tabs={[
        { key: 'all', label: `All (${ranked.length})` }, { key: 'ACCEPTED', label: `Selected (${n('ACCEPTED')})` },
        { key: 'UNDER_REVIEW', label: `Waiting for you (${n('UNDER_REVIEW')})` }, { key: 'DRAFT', label: `Draft (${n('DRAFT')})` },
      ]} />
      <div className="space-y-4">{shown.map((o) => <OppCard key={o.opportunity_id} o={o} rank={ranked.indexOf(o) + 1} eid={eid.data!} warnings={val.data?.warnings || []} span={times[o.opportunity_id]} />)}</div>
    </div>
  )
}
