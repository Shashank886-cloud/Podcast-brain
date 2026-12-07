import { useParams } from 'react-router-dom'
import { useEid, useInbox, type R } from '../api'
import { ApprovalAction, FlagReviewAction, ShortlistAction } from '../actionForms'
import { Card, Empty, ErrorBox, IdList, LinkIds, Loading, PageHeader, Status } from '../ui'
import { plain } from '../labels'

const KIND_LABEL: Record<string, string> = {
  TRANSCRIPT: 'Transcript', SHORTLIST: 'Shortlist', FLAG_REVIEW: 'Flag review', FACTUAL_VERIFICATION: 'Fact-check sign-off',
  APPROVAL: 'Approvals needed', VALIDATOR_ERROR: 'Validation errors',
}
const ORDER = ['VALIDATOR_ERROR', 'TRANSCRIPT', 'FLAG_REVIEW', 'FACTUAL_VERIFICATION', 'SHORTLIST', 'APPROVAL']

export default function InboxPage() {
  const { ep = '' } = useParams()
  const inbox = useInbox(ep)
  const eid = useEid(ep)
  if (inbox.isLoading) return <Loading what="Collecting what is waiting on you" />
  if (inbox.error) return <ErrorBox error={inbox.error} what="the decisions inbox" />
  const items = inbox.data || []
  const groups = ORDER.map((k) => ({ k, items: items.filter((i) => i.kind === k) })).filter((g) => g.items.length)
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Decisions inbox</span>} title="Decisions inbox"
        sub="Everything waiting on the editor or senior reviewer, with the reason and the rule that requires it. Each action shows a preview of exactly what changes before you confirm it." />
      {items.length === 0 && <Empty title="Nothing is waiting on you." next="New items appear here when a stage needs your decision." />}
      <div className="space-y-6">
        {groups.map((g) => (
          <section key={g.k}>
            <h2 className="mb-2 font-display text-[16px] font-bold">{KIND_LABEL[g.k]} <span className="text-muted">({g.items.length})</span></h2>
            <div className="space-y-2.5">
              {g.items.map((i: R, n: number) => (
                <Card key={n} className="p-4" data-testid="inbox-item">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{i.title}</span>
                    {i.severity && <Status value={i.severity} />}
                    <span className="ml-auto rounded-full border border-line px-2 py-0.5 text-[12px] font-medium">For: {i.decided_by}</span>
                  </div>
                  <p className="mt-1.5 text-[13.5px]">{i.reason}</p>
                  <div className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12.5px]">
                    <span className="text-muted">Why</span><span>{i.rule}</span>
                    <span className="text-muted">Records</span><span><IdList ids={i.objects.slice(0, 20)} />{i.objects.length > 20 && <span className="text-muted"> and {i.objects.length - 20} more</span>}</span>
                  </div>
                  {i.note && <div className="mt-2 rounded-lg bg-surface-2 px-3 py-1.5 text-[12.5px] text-muted"><LinkIds text={i.note} /></div>}
                  <div className="mt-3 flex flex-wrap gap-2">
                    {i.kind === 'SHORTLIST' && <ShortlistAction ep={ep} label="Decide shortlist…" />}
                    {i.kind === 'FLAG_REVIEW' && eid.data && <FlagReviewAction ep={ep} flag={(eid.data.sensitivity_flags as R[]).find((f) => f.flag_id === i.objects[0])!} />}
                    {i.kind === 'APPROVAL' && (i.approval_kinds || []).map((k: string) => (
                      <ApprovalAction key={k} ep={ep} objectId={i.objects[0]} type={k as 'PRODUCTION'} label={`Give ${plain(k).toLowerCase()} approval…`} />
                    ))}
                    {(i.kind === 'FACTUAL_VERIFICATION' || i.kind === 'VALIDATOR_ERROR') && <span className="text-[12px] text-muted">No console action for this yet.</span>}
                  </div>
                </Card>
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}
