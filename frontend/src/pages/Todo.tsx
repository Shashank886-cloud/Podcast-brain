import { useQueryClient } from '@tanstack/react-query'
import { AddRealFootage } from '../Broll'
import { clsx } from 'clsx'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowRight, Check, Loader2 } from 'lucide-react'
import ActivityPanel from '../ActivityPanel'
import AskForChanges from '../AskForChanges'
import HowMuchToMake from '../HowMuchToMake'
import WhoIsTalking, { GuestName, SwapSpeakers } from '../WhoIsTalking'
import { post, useEid, useTodo, type R } from '../api'
import { ApprovalAction, ApproveAll, FlagReviewAction, QuotePickAction, TranscriptAcceptAction } from '../actionForms'
import { useExpert } from '../mode'
import { ErrorBox, IdChip, Loading } from '../ui'

export function greeting() {
  const h = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: 'Asia/Kolkata' }).format(new Date()))
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

const DOT: Record<string, string> = { red: 'bg-stop', amber: 'bg-wait', green: 'bg-go' }
const primary = 'pb-press inline-flex min-h-11 items-center gap-1.5 rounded-xl bg-accent-strong px-4 text-[14px] font-semibold text-on-accent shadow-[0_4px_14px_-4px_color-mix(in_srgb,var(--pb-accent-strong)_60%,transparent)]'

function TryAgain({ ep, label }: { ep: string; label: string }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  return (
    <button className={primary} disabled={busy} onClick={async () => {
      setBusy(true)
      try { await post(`/api/episodes/${ep}/engine/auto/start`); await qc.invalidateQueries() } finally { setBusy(false) }
    }}>{busy ? 'Starting…' : label}</button>
  )
}

function Action({ ep, job, eid }: { ep: string; job: R; eid?: R }) {
  const expert = useExpert()
  const a = job.action
  if (a.type === 'auto_start') return <TryAgain ep={ep} label={a.label} />
  if (a.type === 'music_upload') return <AddMusic label={a.label} />
  if (a.type === 'broll_upload') return <AddRealFootage ep={ep} pid={a.pid} moments={a.moments} />
  if (a.type === 'keep_cut') return <KeepCut ep={ep} runId={a.run_id} reviewId={a.review_id} label={a.label} />
  if (a.type === 'expert_link') return expert ? <Link to={`/ep/${ep}/${a.to}`} className={primary}>{a.label}<ArrowRight size={16} aria-hidden /></Link> : null
  if (a.type === 'link') return <Link to={`/ep/${ep}/${a.to}`} className={primary}>{a.label}<ArrowRight size={16} aria-hidden /></Link>
  if (a.type === 'approve') return (
    <>
      <Link to={`/ep/${ep}/review/${a.object_id}`} className={primary}>Review<ArrowRight size={16} aria-hidden /></Link>
      {expert ? a.buttons.map((b: R) => <ApprovalAction key={b.kind} ep={ep} objectId={a.object_id} type={b.kind} label={b.label} />)
        : <ApproveAll ep={ep} objectId={a.object_id} />}
    </>
  )
  if (a.type === 'swap') return <SwapSpeakers ep={ep} />
  if (a.type === 'transcript') return expert ? <TranscriptAcceptAction ep={ep} /> : null
  if (a.type === 'flag') {
    const flag = (eid?.sensitivity_flags as R[] | undefined)?.find((f) => f.flag_id === a.flag_id)
    return flag ? <FlagReviewAction ep={ep} flag={flag} label="Review it" /> : null
  }
  if (a.type === 'watch') return <Link to={`/ep/${ep}/review/${a.review_id}`} className={primary}>{a.label}<ArrowRight size={16} aria-hidden /></Link>
  if (a.type === 'quote_pick') return <Link to={`/ep/${ep}/review/${a.review_id}`} className={primary}>See the versions<ArrowRight size={16} aria-hidden /></Link>
  return null
}

function JobCard({ ep, job, eid, n }: { ep: string; job: R; eid?: R; n: number }) {
  const expert = useExpert()
  const [open, setOpen] = useState(false)
  return (
    <li className="pb-rise rounded-2xl border border-line bg-surface p-5 shadow-[0_1px_2px_rgba(0,0,0,.04)]" style={{ animationDelay: `${0.1 + n * 0.06}s` }} data-testid="todo-job">
      <div className="flex flex-wrap items-start gap-4">
        <span aria-hidden className={clsx('mt-1.5 h-3.5 w-3.5 shrink-0 rounded-full', DOT[job.tone], job.tone === 'red' && 'pb-pulse')} />
        <span className="sr-only">{job.tone === 'red' ? 'Stuck: ' : 'Needs a look: '}</span>
        <div className="min-w-0 flex-[999_1_360px]">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-display text-[17.5px] font-bold leading-snug">{job.title}</h3>
            {expert && (job.codes as string[]).slice(0, 4).map((c) => <IdChip key={c} id={c} />)}
          </div>
          <p className="mt-1 text-[14.5px] leading-relaxed text-muted">{job.why}</p>
          {job.action.type === 'quote_pick' && <QuotePickAction ep={ep} />}
          {job.action.type === 'transcript' && !expert && <WhoIsTalking ep={ep} />}
          {job.action.type === 'approve' && <div className="mt-3"><AskForChanges ep={ep} objectId={job.action.object_id} name={job.title.replace(/^Approve /, '').replace(/ for .*$/, '')} /></div>}
          {open && <p className="pb-rise mt-3 rounded-xl bg-surface-2 px-3.5 py-2.5 font-mono text-[12.5px] leading-relaxed text-muted ring-1 ring-line">{job.details}</p>}
        </div>
        <div className="flex flex-[1_1_240px] flex-wrap items-center justify-end gap-2">
          <Action ep={ep} job={job} eid={eid} />
          <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="min-h-11 px-2 text-[13.5px] text-muted underline underline-offset-4 hover:text-ink">
            {open ? 'Hide details' : 'Details'}
          </button>
        </div>
      </div>
    </li>
  )
}

function Tile({ n, label, dot, pulse }: { n: number; label: string; dot: string; pulse?: boolean }) {
  return (
    <div className="pb-rise flex items-center gap-3 rounded-2xl border border-line bg-surface px-4 py-3.5">
      <span aria-hidden className={clsx('h-3.5 w-3.5 shrink-0 rounded-full', dot, pulse && 'pb-pulse')} />
      <div><div className="font-display text-[26px] font-extrabold leading-none">{n}</div><div className="mt-0.5 text-[13.5px] text-muted">{label}</div></div>
    </div>
  )
}

export default function Todo() {
  const { ep = '' } = useParams()
  const expert = useExpert()
  const todo = useTodo(ep)
  const eid = useEid(ep)
  if (todo.isLoading) return <Loading what="Working out what needs you" />
  if (todo.error) return <ErrorBox error={todo.error} what="the to-do list" />
  const t = todo.data!
  const left = t.jobs.length
  const total = left + t.done.length
  return (
    <div className="mx-auto max-w-[1000px] space-y-7">
      <header className="pb-rise space-y-2">
        <p className="text-[14.5px] text-muted">{greeting()} · {t.name}</p>
        <h1 className="font-display text-[clamp(30px,4vw,44px)] font-extrabold leading-[1.06] tracking-tight [text-wrap:balance]" data-testid="todo-headline">
          {left ? `${left} thing${left === 1 ? '' : 's'} need${left === 1 ? 's' : ''} you` : 'Nothing needs you right now'}
        </h1>
        <div className="flex max-w-[560px] items-center gap-3 pt-1">
          <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-track" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={t.done.length} aria-label="Steps done">
            <div className="h-full rounded-full bg-go transition-[width] duration-700" style={{ width: `${total ? Math.max(4, (t.done.length / total) * 100) : 0}%` }} />
          </div>
          <span className="whitespace-nowrap text-[13.5px] font-semibold text-muted">{t.done.length} of {total} done</span>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Tile n={t.counts.red} label="Stuck" dot="bg-stop" pulse={t.counts.red > 0} />
        <Tile n={t.counts.amber} label="Needs your look" dot="bg-wait" />
        <Tile n={t.done.length} label="Done by Claude" dot="bg-go" />
      </div>

      <ActivityPanel ep={ep} />

      <section>
        <h2 className="mb-3 font-display text-[20px] font-bold">Your to-do list</h2>
        {left === 0
          ? <p className="pb-pop rounded-2xl bg-ok-bg px-5 py-4 font-semibold text-ok-fg">All clear. New jobs appear here when Claude needs you.</p>
          : <ol className="space-y-3">{t.jobs.map((j: R, n: number) => <JobCard key={j.id} ep={ep} job={j} eid={eid.data} n={n} />)}</ol>}
      </section>

      {t.working.length > 0 && (
        <section className="pb-rise rounded-2xl border border-line bg-surface px-5 py-4" data-testid="todo-working">
          <h2 className="font-display text-[17px] font-bold">Claude is working on</h2>
          <ul className="mt-2 space-y-1.5 text-[14.5px]">
            {t.working.map((w: R) => <li key={w.id} className="flex items-start gap-2"><Loader2 size={16} className="mt-0.5 shrink-0 animate-spin text-accent-strong motion-reduce:animate-none" aria-hidden /><span className="deva">{w.text}</span></li>)}
          </ul>
        </section>
      )}

      <GuestName ep={ep} />
      <HowMuchToMake ep={ep} />

      {t.done.length > 0 && (
        <section className="pb-rise rounded-2xl border border-line bg-surface px-5 py-4">
          <h2 className="font-display text-[17px] font-bold">Already done</h2>
          <ul className="mt-2 grid gap-x-6 gap-y-1.5 text-[14px] text-muted sm:grid-cols-2">
            {t.done.map((d: string) => <li key={d} className="flex items-center gap-2"><Check size={16} className="shrink-0 text-go" aria-hidden />{d}</li>)}
          </ul>
        </section>
      )}

      {t.problems.total > 0 && (
        <p className="pb-rise text-[14px] text-muted" data-testid="todo-problems">
          The engine’s problem log has {t.problems.total} notes: {t.problems.fixed} fixed, {t.problems.accepted} accepted as they are, and {t.problems.open} still open for Claude and the editor. None of them need the team.
          {' '}{expert ? <Link to={`/ep/${ep}/logs?tab=defects`} className="font-semibold text-accent-strong underline underline-offset-4">Open the log</Link> : 'Switch to Expert to read them.'}
        </p>
      )}
    </div>
  )
}


/** Adds music tracks from this computer to the show's Music Library (reels get background music). */
function AddMusic({ label }: { label: string }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (files: FileList | null) => {
    if (!files?.length) return
    setBusy(true); setErr('')
    try {
      for (const f of Array.from(files)) {
        const r = await fetch(`/api/music?name=${encodeURIComponent(f.name)}`, { method: 'POST', body: f })
        if (!r.ok) throw new Error((await r.json()).detail || 'That track could not be added.')
      }
      await qc.invalidateQueries()
    } catch (e) { setErr(String((e as Error).message || e)) } finally { setBusy(false) }
  }
  return (
    <span className="inline-flex flex-col gap-1">
      <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-accent-strong px-4 py-2 text-[14px] font-semibold text-on-accent">
        {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : null}{busy ? 'Adding…' : label}
        <input type="file" accept="audio/*,.mp3,.wav,.m4a" multiple className="sr-only" disabled={busy} onChange={(e) => go(e.target.files)} />
      </label>
      {err && <span role="alert" className="text-[13px] text-bad-fg">{err}</span>}
    </span>
  )
}


/** Claude wouldn't finish a cut you approved: keep it as it is (Claude records your decision and finishes it). */
function KeepCut({ ep, runId, reviewId, label }: { ep: string; runId: string; reviewId: string; label: string }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try { await post(`/api/runs/${runId}/production/keep`, {}); await qc.invalidateQueries() }
    catch (e) { setErr(String((e as Error).message || e)) } finally { setBusy(false) }
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button disabled={busy} onClick={go} className="rounded-full bg-go px-4 py-2 text-[14px] font-semibold text-white disabled:opacity-60">{busy ? 'Sending…' : label}</button>
      <Link to={`/ep/${ep}/review/${reviewId}`} className="rounded-full bg-surface px-4 py-2 text-[14px] font-semibold text-ink ring-1 ring-line">Watch it again</Link>
      {err && <span role="alert" className="text-[13px] text-bad-fg">{err}</span>}
    </span>
  )
}
