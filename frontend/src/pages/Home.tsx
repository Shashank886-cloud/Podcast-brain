import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CheckCircle2, CircleAlert, Film, Layers, Plus, Users } from 'lucide-react'
import { get, useEpisodes, useTodo, type EpisodeSummary, type R } from '../api'
import { useExpert } from '../mode'
import { Card, Empty, ErrorBox, IdChip, Loading, Status } from '../ui'
import { plain } from '../labels'
import { DeleteConfirm, DeleteEpisodeButton, DeletedNotice, RecentlyDeleted } from '../DeleteEpisode'

function greeting() {
  const h = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: 'Asia/Kolkata' }).format(new Date()))
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

function Wave() {
  // Decorative only: generated bars, no image files.
  const bars = Array.from({ length: 46 }, (_, i) => {
    const x = i / 45
    const h = 18 + 120 * Math.exp(-((x - 0.55) ** 2) / 0.03) * (0.6 + 0.4 * Math.abs(Math.sin(i * 1.7)))
    return { x: 8 + i * 7.2, h }
  })
  return (
    <svg viewBox="0 0 340 180" className="h-full w-full" aria-hidden>
      <defs>
        <linearGradient id="wg" x1="0" x2="1">
          <stop offset="0" stopColor="#F0A6D8" /><stop offset="0.5" stopColor="#7770E8" /><stop offset="1" stopColor="#B9A8F5" />
        </linearGradient>
      </defs>
      {bars.map((b, i) => <rect key={i} x={b.x} y={90 - b.h / 2} width="3.6" height={b.h} rx="1.8" fill="url(#wg)" opacity={0.85} />)}
    </svg>
  )
}

function Count({ n, label, tone }: { n: number | null | undefined; label: string; tone: 'bad' | 'warn' | 'info' }) {
  const cls = n ? (tone === 'bad' ? 'bg-bad-bg text-bad-fg' : tone === 'warn' ? 'bg-warn-bg text-warn-fg' : 'bg-info-bg text-info-fg') : 'bg-none-bg text-none-fg'
  return (
    <div className={`rounded-xl px-3 py-2 ${cls}`}>
      <div className="font-mono text-[20px] font-semibold leading-none">{n ?? '?'}</div>
      <div className="mt-1 text-[11.5px] font-semibold">{label}</div>
    </div>
  )
}

export function episodeName(e: EpisodeSummary) {
  if (e.title) return e.title
  const guests = e.speakers.filter((s) => (s.role || '').toUpperCase() === 'GUEST').map((s) => s.display_name).filter(Boolean)
  return guests.length ? `${guests.join(' and ')} episode` : e.episode_id
}

function TodoLine({ ep }: { ep: string }) {
  const t = useTodo(ep)
  if (!t.data) return null
  const n = t.data.jobs.length, red = t.data.counts.red
  return (
    <Link to={`/ep/${ep}/todo`} className="mt-4 inline-flex items-center gap-2 rounded-full bg-surface-2 px-3.5 py-1.5 text-[14px] font-semibold ring-1 ring-line hover:ring-accent" data-testid="home-todo-line">
      <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${red ? 'bg-stop pb-pulse' : n ? 'bg-wait' : 'bg-go'}`} />
      {n ? `${n} thing${n === 1 ? '' : 's'} need${n === 1 ? 's' : ''} you` : 'Nothing needs you'}{red ? ` · ${red} stuck` : ''}
    </Link>
  )
}

function EpisodeCard({ e, onDeleted }: { e: EpisodeSummary; onDeleted: (msg: string, ep: string) => void }) {
  const expert = useExpert()
  const [asking, setAsking] = useState(false)
  const v = e.validation
  const errors = v ? v.base_errors + v.prototype_errors + v.errors : null
  const speakers = e.speakers.map((s) => s.display_name || s.speaker_id).join(' with ')
  return (
    <Card className="transition-shadow hover:shadow-md" data-testid={`episode-card-${e.episode_id}`}>
      <div className="flex items-start justify-between gap-6">
        <div className="min-w-0">
          {expert && (
            <div className="flex items-center gap-2">
              <IdChip id={e.episode_id} link={false} />
              <Status value={e.processing_status} title="Episode status as recorded in the dossier" />
            </div>
          )}
          <h3 className="mt-2 font-display text-[20px] font-bold tracking-tight">
            {!expert ? episodeName(e) : e.title || <span>{speakers} <span className="text-[13px] font-medium text-muted">(no episode title recorded)</span></span>}
          </h3>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13.5px] text-muted">
            <span className="inline-flex items-center gap-1.5"><Users size={14} aria-hidden />{e.speakers.map((s) => `${s.display_name} (${plain(s.role)})`).join(' · ')}</span>
            <span>{plain(e.original_language)}{e.languages_present?.length ? ` (${e.languages_present.map(plain).join(', ')})` : ''}</span>
            <span>{plain(e.source_type)}</span>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Link to={`/ep/${e.episode_id}`} className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90">
            Open <ArrowRight size={15} aria-hidden />
          </Link>
          <DeleteEpisodeButton name={episodeName(e)} onClick={() => setAsking(true)} />
        </div>
      </div>
      {asking && <DeleteConfirm ep={e.episode_id} name={episodeName(e)} onCancel={() => setAsking(false)} onDone={onDeleted} />}

      {!expert && <TodoLine ep={e.episode_id} />}
      {expert && <div className="mt-5 grid grid-cols-[auto_1fr] gap-10">
        <div>
          <div className="mb-2 text-[11.5px] font-semibold uppercase tracking-wider text-muted">Validation · dossier version {e.eid_version}</div>
          {e.validation_error ? <div className="text-bad-fg">Validator failed: {e.validation_error}</div> : (
            <div className="flex flex-wrap gap-2">
              <Count n={errors} label="Errors" tone="bad" />
              <Count n={v?.warnings} label="Warnings" tone="warn" />
              <Count n={v?.unresolved} label="Unresolved" tone="info" />
            </div>
          )}
          {e.known_errors.length > 0 && (
            <div className="mt-2 text-[12.5px] text-muted">
              Includes {e.known_errors.length} known error you accepted{e.known_errors.length > 1 ? 's' : ''}: {e.known_errors.map((d) => <IdChip key={d} id={d} />)}
            </div>
          )}
        </div>
        <div className="grid grid-cols-2 gap-x-8 gap-y-3 text-[13.5px]">
          <div>
            <div className="text-[11.5px] font-semibold uppercase tracking-wider text-muted">Open tasks</div>
            <div className="mt-0.5">{e.open_tasks.length ? e.open_tasks.join(', ') : `None (${e.task_count} tasks finished)`}</div>
          </div>
          <div>
            <div className="text-[11.5px] font-semibold uppercase tracking-wider text-muted">Waiting on you</div>
            <Link to={`/ep/${e.episode_id}/inbox`} className="mt-0.5 inline-block font-semibold text-accent-strong hover:underline">{e.inbox_count} decisions</Link>
          </div>
          <div>
            <div className="text-[11.5px] font-semibold uppercase tracking-wider text-muted">Workspace</div>
            <div className="mt-0.5 flex items-center gap-1.5">
              <span className="font-mono">W{String(e.workspace_revision ?? 0).padStart(4, '0')}</span>
              {e.manifest_ok
                ? <span className="inline-flex items-center gap-1 text-ok-fg"><CheckCircle2 size={14} aria-hidden />manifest OK</span>
                : <span className="inline-flex items-center gap-1 text-bad-fg"><CircleAlert size={14} aria-hidden />manifest mismatch</span>}
            </div>
          </div>
          <div>
            <div className="text-[11.5px] font-semibold uppercase tracking-wider text-muted">Pieces made</div>
            <div className="mt-0.5 inline-flex items-center gap-1.5"><Layers size={14} aria-hidden />
              {e.asset_counts.REEL} reel · {e.asset_counts.CAROUSEL} carousel · {e.asset_counts.COMPILATION} compilation · {e.asset_counts.QUOTE_VERSION} quote cards
            </div>
            <div className="text-[12.5px] text-muted">{e.accepted_assets.length} accepted</div>
          </div>
        </div>
      </div>}
    </Card>
  )
}

export default function Home() {
  const eps = useEpisodes()
  const expert = useExpert()
  const first = eps.data?.[0]
  const me = useQuery({ queryKey: ['health'], queryFn: () => get<R>('/api/health') })
  const name = String(me.data?.editor || '').trim().split(/\s+/)[0]
  const [notice, setNotice] = useState<{ msg: string; ep: string } | null>(null)
  return (
    <div>
      <section className="relative mb-8 overflow-hidden rounded-3xl border border-line bg-surface px-8 py-8">
        <div className="pointer-events-none absolute -right-6 top-0 h-full w-[44%] opacity-90"><Wave /></div>
        <div className="relative max-w-[560px]">
          <div className="text-[14px] text-muted">{greeting()}{name && `, ${name}`}</div>
          <h1 className="mt-1 font-display text-[34px] font-extrabold leading-tight tracking-tight">What are we creating today?</h1>
          <p className="mt-1.5 text-[14.5px] text-muted">{expert ? 'Every number on these screens comes straight from the workspace and the toolkit.' : 'Open an episode to see what needs you, in plain words.'}</p>
          <div className="mt-6 grid gap-3">
            <Link to="/new-episode" className="flex items-center gap-3 rounded-2xl border border-line bg-surface-2 px-4 py-3 hover:border-accent">
              <span className="grid h-8 w-8 place-items-center rounded-full bg-accent-soft text-accent-strong"><Plus size={16} aria-hidden /></span>
              <div className="flex-1"><div className="text-[14px] font-semibold">Start a new episode</div><div className="text-[12.5px] text-muted">Give it a title, then add its files from Google Drive.</div></div>
              <ArrowRight size={16} aria-hidden />
            </Link>
            {(eps.data?.length ?? 0) >= 2 && (
              <Link to="/compilations" className="flex items-center gap-3 rounded-2xl border border-line bg-surface-2 px-4 py-3 hover:border-accent" data-testid="home-compilations">
                <span className="grid h-8 w-8 place-items-center rounded-full bg-accent-soft text-accent-strong"><Film size={16} aria-hidden /></span>
                <div className="flex-1"><div className="text-[14px] font-semibold">Make a compilation across episodes</div><div className="text-[12.5px] text-muted">One video on one idea, with every guest's view.</div></div>
                <ArrowRight size={16} aria-hidden />
              </Link>
            )}
            {first && (
              <Link to={expert ? `/ep/${first.episode_id}/assets` : `/ep/${first.episode_id}/todo`} className="flex items-center gap-3 rounded-2xl bg-accent-strong px-4 py-3 text-on-accent hover:opacity-95">
                <span className="grid h-8 w-8 place-items-center rounded-full bg-white/20"><Layers size={16} aria-hidden /></span>
                <div className="flex-1"><div className="text-[14px] font-semibold">Continue working</div><div className="text-[12.5px] opacity-90">{expert ? `${first.episode_id} · review the accepted pieces` : `${episodeName(first)} · your to-do list`}</div></div>
                <ArrowRight size={16} aria-hidden />
              </Link>
            )}
          </div>
        </div>
      </section>

      <h2 className="mb-3 font-display text-[17px] font-bold">Episodes</h2>
      {notice && <DeletedNotice msg={notice.msg} ep={notice.ep} onClose={() => setNotice(null)} />}
      {eps.isLoading && <Loading what="Reading the workspace and running the validator" />}
      {eps.error && <ErrorBox error={eps.error} what="episodes" />}
      {eps.data && eps.data.length === 0 && <Empty title="No episodes in this workspace yet." next="Episodes appear here once an episode workspace exists under Podcast Brain/Episode Workspaces." />}
      <div className="grid gap-4">{eps.data?.map((e) => <EpisodeCard key={e.episode_id} e={e} onDeleted={(msg, ep) => setNotice({ msg, ep })} />)}</div>
      <RecentlyDeleted />
    </div>
  )
}
