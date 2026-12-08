import { clsx } from 'clsx'
import { Clock } from 'lucide-react'
import type { TimeRange, TimeSpanData } from './api'
import { fmtMs } from './ui'

export function rangeText(r: TimeRange) {
  if (r.end_ms == null) return `from ${fmtMs(r.start_ms)}`
  return `${fmtMs(r.start_ms)} to ${r.end_guessed ? 'about ' : ''}${fmtMs(r.end_ms)}`
}

function hover(span: TimeSpanData) {
  const lines: string[] = []
  if (span.parts?.length) lines.push(`Made of ${span.parts.map((p) => p.id).join(', ')}.`)
  if (span.ranges.some((r) => r.from === 'cut')) lines.push('Times from the cut records (source_start_ms / source_end_ms), or from their segments where a cut has no end.')
  if (span.segment_ids.length) lines.push(`Transcript segments ${span.segment_ids.join(', ')}.`)
  if (span.ranges.some((r) => r.end_guessed)) lines.push('"about": the transcript gives only a start time here, so the end is where the next line starts.')
  if (span.ranges.some((r) => r.provisional)) lines.push('Times come from the captions (PROVISIONAL); check them against the video before cutting.')
  if (span.ranges.some((r) => r.end_ms == null)) lines.push('No end time is known for the last line.')
  if (span.untimed_segment_ids.length) lines.push(`No time in the transcript for ${span.untimed_segment_ids.join(', ')} (UNAVAILABLE).`)
  return lines.join('\n')
}

/** Start and end in the episode, in plain words; the record details sit in the hover text. */
export function TimeSpan({ span, className, label = true }: { span?: TimeSpanData; className?: string; label?: boolean }) {
  if (!span) return null
  const untimed = span.untimed_segment_ids.length
  return (
    <span className={clsx('inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[12.5px]', className)} title={hover(span)} data-testid="timespan">
      <Clock size={13} aria-hidden className="shrink-0 text-muted" />
      {label && <span className="text-muted">In the episode</span>}
      {span.timed
        ? span.ranges.map((r, i) => <span key={i} className="whitespace-nowrap font-mono font-medium">{rangeText(r)}{i < span.ranges.length - 1 ? ',' : ''}</span>)
        : <span className="italic text-warn-fg">no times in the transcript</span>}
      {span.timed && untimed > 0 && <span className="text-muted">· {untimed} {untimed === 1 ? 'line has' : 'lines have'} no time</span>}
    </span>
  )
}
