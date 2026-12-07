import { useParams } from 'react-router-dom'
import { useInbox, type R } from '../api'
import { Card, Empty, ErrorBox, IdList, LinkIds, Loading, PageHeader, Status } from '../ui'

const KIND_LABEL: Record<string, string> = {
  TRANSCRIPT: 'Transcript', SHORTLIST: 'Shortlist', FLAG_REVIEW: 'Flag review', FACTUAL_VERIFICATION: 'Factual verification',
  APPROVAL: 'Missing approval', VALIDATOR_ERROR: 'Validator error',
}
const ORDER = ['VALIDATOR_ERROR', 'TRANSCRIPT', 'FLAG_REVIEW', 'FACTUAL_VERIFICATION', 'SHORTLIST', 'APPROVAL']

export default function InboxPage() {
  const { ep = '' } = useParams()
  const inbox = useInbox(ep)
  if (inbox.isLoading) return <Loading what="Collecting what is waiting on you" />
  if (inbox.error) return <ErrorBox error={inbox.error} what="the decisions inbox" />
  const items = inbox.data || []
  const groups = ORDER.map((k) => ({ k, items: items.filter((i) => i.kind === k) })).filter((g) => g.items.length)
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Decisions inbox</span>} title="Decisions inbox"
        sub="Everything waiting on the editor or senior reviewer, with the reason and the rule that requires it. Nothing here can be actioned yet: the action buttons arrive in Milestone 2." />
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
                    <span className="text-muted">Rule</span><span>{i.rule}</span>
                    <span className="text-muted">Records</span><span><IdList ids={i.objects.slice(0, 20)} />{i.objects.length > 20 && <span className="text-muted"> and {i.objects.length - 20} more</span>}</span>
                  </div>
                  {i.note && <div className="mt-2 rounded-lg bg-surface-2 px-3 py-1.5 text-[12.5px] text-muted"><LinkIds text={i.note} /></div>}
                </Card>
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}
