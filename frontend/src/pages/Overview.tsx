import { clsx } from 'clsx'
import { useParams } from 'react-router-dom'
import { Check, CircleDashed, Loader, OctagonAlert } from 'lucide-react'
import { useEid, useEpisode, usePipeline, type R } from '../api'
import { Card, ErrorBox, H2, IdChip, IdList, Loading, PageHeader, Status } from '../ui'
import { plain, plainLead } from '../labels'

const ICON: Record<string, typeof Check> = { DONE: Check, IN_PROGRESS: Loader, BLOCKED: OctagonAlert, NOT_RUN: CircleDashed }
const STATUS_LABEL: Record<string, string> = { DONE: 'Done', IN_PROGRESS: 'In progress', BLOCKED: 'Blocked', NOT_RUN: 'Not run' }
const DOT: Record<string, string> = {
  DONE: 'bg-ok-bg text-ok-fg border-ok-fg/30', IN_PROGRESS: 'bg-info-bg text-info-fg border-info-fg/30',
  BLOCKED: 'bg-bad-bg text-bad-fg border-bad-fg/40', NOT_RUN: 'bg-none-bg text-none-fg border-line',
}

function Tracker({ stages }: { stages: R[] }) {
  return (
    <ol className="grid grid-cols-12 gap-0" aria-label="Pipeline stages">
      {stages.map((s, i) => {
        const Icon = ICON[s.status] || CircleDashed
        return (
          <li key={s.key} className="relative flex flex-col items-center text-center" data-testid={`stage-${s.key}`}>
            {i > 0 && <span aria-hidden className={clsx('absolute left-0 right-1/2 top-4 h-0.5', stages[i - 1].status === 'DONE' ? 'bg-ok-fg/40' : 'bg-line')} />}
            {i < stages.length - 1 && <span aria-hidden className={clsx('absolute left-1/2 right-0 top-4 h-0.5', s.status === 'DONE' ? 'bg-ok-fg/40' : 'bg-line')} />}
            <span className={clsx('relative z-10 grid h-8 w-8 place-items-center rounded-full border', DOT[s.status])}><Icon size={15} aria-hidden /></span>
            <span className="mt-2 px-1 text-[12px] font-semibold leading-tight">{s.label}</span>
            <span className={clsx('mt-0.5 text-[11px]', s.status === 'BLOCKED' ? 'font-semibold text-bad-fg' : 'text-muted')}>{STATUS_LABEL[s.status]}</span>
            {s.reason && <span className="mt-0.5 px-1 text-[11px] leading-tight text-bad-fg">{s.reason}</span>}
          </li>
        )
      })}
    </ol>
  )
}

export default function Overview() {
  const { ep = '' } = useParams()
  const pipe = usePipeline(ep)
  const sum = useEpisode(ep)
  const eid = useEid(ep)
  if (pipe.isLoading || sum.isLoading) return <Loading what="Reading the episode" />
  if (pipe.error) return <ErrorBox error={pipe.error} what="the pipeline" />
  const p = pipe.data!
  const e = sum.data
  const speakers = e?.speakers.map((s) => `${s.display_name} (${plain(s.role)})`).join(' · ')
  const map = eid.data?.conversation_map
  return (
    <div>
      <PageHeader
        eyebrow={<span>Episodes › <span className="font-mono">{ep}</span></span>}
        title={<span className="flex items-center gap-3">{e?.title || `${ep} · ${e?.speakers.map((s) => s.display_name).join(' with ')}`} {p.processing_status && <Status value={p.processing_status} title="Episode status as recorded in the dossier" />}</span>}
        sub={<>{[speakers || 'No speakers recorded yet', e?.original_language && plain(e.original_language), `dossier version ${e?.eid_version}`].filter(Boolean).join(' · ')}{!e?.title && <> · <span className="italic">no episode title recorded</span></>}</>}
      />

      <Card className="mb-6 px-4 py-6"><Tracker stages={p.stages} /></Card>

      <H2>Stage detail</H2>
      <Card className="p-0">
        <table className="w-full text-[13.5px]">
          <thead><tr className="border-b border-line text-left text-[11.5px] uppercase tracking-wider text-muted">
            <th className="px-4 py-2.5 font-semibold">Stage</th><th className="px-4 py-2.5 font-semibold">Status</th>
            <th className="px-4 py-2.5 font-semibold">What happened</th><th className="px-4 py-2.5 font-semibold">Tasks</th>
          </tr></thead>
          <tbody>
            {p.stages.map((s: R) => (
              <tr key={s.key} className="border-b border-line last:border-0 align-top">
                <td className="px-4 py-3 font-semibold">{s.label}</td>
                <td className="px-4 py-3"><Status value={s.status} label={STATUS_LABEL[s.status]} /></td>
                <td className="px-4 py-3">
                  <div>{s.summary}</div>
                  {s.reason && <div className="mt-1 font-semibold text-bad-fg">Blocked: {s.reason}</div>}
                  {s.evidence?.length > 0 && <div className="mt-1.5"><IdList ids={s.evidence.slice(0, 12)} /></div>}
                </td>
                <td className="px-4 py-3"><IdList ids={s.tasks} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <p className="mt-2 text-[12.5px] text-muted">
        Read from the dossier and the task folders. Shortlist and Acceptance have no tasks because they are your own decisions.
      </p>

      <H2>Tasks</H2>
      <Card className="p-0">
        <table className="w-full text-[13.5px]">
          <thead><tr className="border-b border-line text-left text-[11.5px] uppercase tracking-wider text-muted">
            <th className="px-4 py-2.5 font-semibold">Task</th><th className="px-4 py-2.5 font-semibold">Component</th><th className="px-4 py-2.5 font-semibold">Type</th>
            <th className="px-4 py-2.5 font-semibold">Stage</th><th className="px-4 py-2.5 font-semibold">State</th><th className="px-4 py-2.5 font-semibold">Agent replies</th>
          </tr></thead>
          <tbody>
            {p.tasks.map((t: R) => (
              <tr key={t.task_id} className="border-b border-line last:border-0 align-top">
                <td className="px-4 py-2"><IdChip id={t.task_id} /></td>
                <td className="px-4 py-2">{t.component}</td>
                <td className="max-w-[340px] px-4 py-2 text-muted">{plainLead(t.task_type || (t.evaluation_stage ? `QC ${t.evaluation_stage}` : null))}</td>
                <td className="px-4 py-2">{plain(t.stage)}</td>
                <td className="px-4 py-2"><Status value={t.state === 'RECEIVED' ? 'DONE' : 'IN_PROGRESS'} label={plain(t.state)} /></td>
                <td className="px-4 py-2 font-mono text-[12px]">{t.replies.length}{t.has_sync && <span className="ml-2 text-muted">SYNC.md</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {map && (
        <>
          <H2>Conversation map</H2>
          <div className="grid grid-cols-2 gap-3">
            {(map.sections as R[]).map((s) => (
              <Card key={s.map_section_id} className="p-4">
                <div className="flex items-center gap-2"><span className="font-mono text-[11px] text-muted">{s.order_index}</span><span className="font-semibold">{s.title}</span><IdChip id={s.map_section_id} link={false} /></div>
                <div className="mt-1 text-[13px] text-muted">{s.description}</div>
                <div className="mt-2 text-[12px]"><IdChip id={s.start_segment_id} /> → <IdChip id={s.end_segment_id} /></div>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
