import { clsx } from 'clsx'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Check, Circle, Film, Info } from 'lucide-react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { mediaUrl, post, useCarouselImages, useReview, type R } from '../api'
import { ApprovalAction, ApproveAll } from '../actionForms'
import AskForChanges from '../AskForChanges'
import CarouselImages from '../CarouselImages'
import { BrollList } from '../Broll'
import { useExpert } from '../mode'
import { ErrorBox, Loading } from '../ui'

const DOT: Record<string, string> = { red: 'bg-stop', amber: 'bg-wait', green: 'bg-go' }
const BADGE: Record<string, [string, string]> = {
  red: ['bg-bad-bg text-bad-fg', 'Look carefully'], amber: ['bg-warn-bg text-warn-fg', 'Needs your OK'], green: ['bg-ok-bg text-ok-fg', 'Ready'],
}
const KIND: Record<string, string> = { REEL: 'Reel', CAROUSEL: 'Carousel', COMPILATION: 'Compilation', QUOTE_VERSION: 'Quote card' }

function Preview({ p, ep }: { p: R; ep: string }) {
  const imgs = useCarouselImages(ep, p.id, p.kind === 'CAROUSEL').data
  const first = imgs?.made ? imgs.slides[0]?.images?.[imgs.style] : null
  const head = p.kind === 'QUOTE_VERSION' ? p.quote : p.kind === 'CAROUSEL' ? p.slides[0]?.headline : p.hook
  return (
    <div className="flex flex-col items-center gap-4">
      {first ? <img src={mediaUrl(ep, first)} alt="Slide 1 as it will be posted" className="pb-rise w-[280px] max-w-full rounded-[22px] shadow-[0_24px_60px_rgba(0,0,0,.45)]" /> :
      <div className={clsx('pb-rise relative flex w-[280px] max-w-full flex-col justify-between overflow-hidden rounded-[22px] bg-gradient-to-br from-[#3A3363] to-[#1F1B38] p-5 text-white shadow-[0_24px_60px_rgba(0,0,0,.45)]',
        p.kind === 'CAROUSEL' || p.kind === 'QUOTE_VERSION' ? 'aspect-[4/5]' : 'aspect-[9/16]')}>
        <span className="self-start rounded-full bg-white/15 px-2.5 py-0.5 text-[12.5px] font-semibold">{KIND[p.kind]}{p.seconds ? ` · about ${p.seconds} s` : ''}</span>
        <Film size={40} className="self-center opacity-30" aria-hidden />
        <span className="deva font-display text-[19px] font-extrabold leading-snug [text-wrap:balance]">{head}</span>
      </div>}
      {p.when && <p className="text-[13.5px] text-[#C9C5E6]">From the episode at {p.when}</p>}
      {p.kind === 'CAROUSEL' && p.slides.length > 0 && (
        <ol className="w-[280px] max-w-full space-y-1.5 text-[13px] text-[#D7D3F0]">
          {p.slides.map((s: R, i: number) => <li key={s.id} className="deva"><span className="font-semibold text-white">{i + 1}.</span> {s.headline}</li>)}
        </ol>
      )}
    </div>
  )
}

/** The cut is ready: watch it here, then Looks right, or say what's wrong. */
function Watch({ ep, m }: { ep: string; m: R }) {
  const qc = useQueryClient()
  const [wrong, setWrong] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const send = async (looks_right: boolean) => {
    setBusy(true); setErr(null)
    try { await post(`/api/runs/${m.run_id}/production/verdict`, { looks_right, note }); qc.invalidateQueries() }
    catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="mt-3 space-y-3">
      {(m.watch as string[]).map((f) => <video key={f} src={mediaUrl(ep, { path: f })} controls preload="metadata" className="w-full max-w-[360px] rounded-xl bg-black" />)}
      {m.chapters && <Chapters c={m.chapters} />}
      {(m.watch as string[]).slice(0, 1).map((f) => <BrollList key={f} ep={ep} file={f} />)}
      {m.finished ? <p className="text-[13.5px]">{m.percent === 100 ? 'This is the finished video.' : 'You said it looks right. Claude is finishing the paperwork; you don\'t need to do anything.'}</p> : <>
      {m.watch.length === 0 && <p className="text-[14px]">No video file came out of the cut. Say so below and Claude will look at it.</p>}
      {!m.clean && m.watch.length > 0 && <p className="text-[13.5px]">The automatic check flagged something in the file, so watch it closely.</p>}
      <div className="flex flex-wrap gap-2">
        {m.watch.length > 0 && <button disabled={busy} onClick={() => send(true)} className="rounded-full bg-go px-4 py-2 text-[14px] font-semibold text-white disabled:opacity-60">Looks right</button>}
        <button disabled={busy} onClick={() => setWrong(!wrong)} className="rounded-full bg-surface px-4 py-2 text-[14px] font-semibold text-ink ring-1 ring-line">Something's wrong</button>
      </div>
      {wrong && <div className="space-y-2">
        <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-[14px] text-ink" placeholder="For example: it cuts off the last word, or the sound is out of sync." />
        <button disabled={busy || note.trim().length < 5} onClick={() => send(false)} className="rounded-full bg-accent-strong px-4 py-2 text-[14px] font-semibold text-on-accent disabled:opacity-60">Send to Claude</button>
      </div>}
      {err && <p role="alert" className="text-[14px]">{err}</p>}
      </>}
    </div>
  )
}

/** Where each part starts in the finished video, and where it comes from in the episode. */
function Chapters({ c }: { c: R }) {
  const [copied, setCopied] = useState(false)
  const rows = c.rows as R[]
  const text = rows.map((r) => `${r.at} ${r.title}`).join('\n')
  return (
    <div className="rounded-xl bg-surface/60 px-3 py-2 text-ink" data-testid="chapters">
      <div className="flex items-center justify-between gap-2 text-[13.5px] font-semibold">
        <span>Timestamps{c.exact ? '' : ' (close, to within a few seconds)'}</span>
        <button className="rounded-full px-3 py-1 text-[13px] ring-1 ring-line" onClick={() => { navigator.clipboard.writeText(text); setCopied(true) }}>{copied ? 'Copied' : 'Copy for YouTube'}</button>
      </div>
      <table className="mt-1 w-full text-[13.5px]"><tbody>
        {rows.map((r, i) => <tr key={i}><td className="w-16 py-0.5 font-mono">{r.at}</td><td className="py-0.5">{r.title}</td><td className="py-0.5 text-right opacity-70">episode {r.from}</td></tr>)}
      </tbody></table>
    </div>
  )
}

/** The piece's video is being made: a stage in plain words and a bar. */
function Making({ m, ep }: { m: R; ep: string }) {
  return (
    <div className="pb-pop rounded-2xl bg-info-bg px-4 py-3 text-info-fg" role="status" aria-live="polite" data-testid="making">
      <div className="flex items-center justify-between text-[14.5px] font-semibold"><span>{m.text}…</span><span>{m.percent}%</span></div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-white/40" role="progressbar" aria-valuenow={m.percent} aria-valuemin={0} aria-valuemax={100} aria-label={m.text}>
        <div className="h-full rounded-full bg-go transition-[width] duration-1000" style={{ width: `${m.percent}%` }} />
      </div>
      {m.watch ? <Watch ep={ep} m={m} /> : <p className="mt-1.5 text-[13px] opacity-80">The figure is an estimate. This page updates by itself.</p>}
    </div>
  )
}

export default function Review() {
  const { ep = '', id = 'first' } = useParams()
  const expert = useExpert()
  const q = useReview(ep, id)
  if (q.isLoading) return <Loading what="Opening the piece" />
  if (q.error) return <ErrorBox error={q.error} what="this piece" />
  const p = q.data!
  const s = p.simple as R
  const [badgeCls, badgeText] = expert ? BADGE[p.tone]
    : s.state === 'approved' ? BADGE.green.slice(0, 1).concat('Approved') as [string, string]
    : s.state === 'waiting' ? ['bg-info-bg text-info-fg', s.badge] as [string, string]
    : BADGE[p.tone]
  return (
    <div className="-mx-10 -mb-10" data-testid="review">
      <nav aria-label="Pieces" className="mx-10 mb-4 flex flex-wrap gap-2">
        {p.all.map((x: R) => (
          <Link key={x.id} to={`/ep/${ep}/review/${x.id}`} aria-current={x.id === p.id ? 'page' : undefined}
            className={clsx('relative overflow-hidden rounded-full px-3.5 py-1.5 text-[13.5px] font-semibold ring-1 ring-line', x.id === p.id ? 'bg-accent-strong text-on-accent ring-accent-strong' : 'bg-surface hover:ring-accent')}>
            {x.name}{x.making && <span className="ml-1.5 font-normal opacity-80">· {x.making.percent}%</span>}
            {x.making && <span aria-hidden className="absolute inset-x-0 bottom-0 h-[3px] bg-go/30"><span className="block h-full bg-go transition-[width] duration-1000" style={{ width: `${x.making.percent}%` }} /></span>}
          </Link>
        ))}
      </nav>
      <div className="flex flex-wrap overflow-hidden border-t border-line">
        <div className="flex flex-[1_1_380px] justify-center bg-[#1B1830] px-6 py-10"><div className="sticky top-8 self-start"><Preview p={p} ep={ep} /></div></div>
        <div className="flex-[999_1_480px] space-y-6 px-10 py-9">
          <header className="pb-rise space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className={clsx('rounded-full px-3 py-1 text-[13px] font-semibold', badgeCls)}>{badgeText}</span>
              <span className="text-[14px] text-muted">{p.name}</span>
              {expert && <span className="font-mono text-[12.5px] text-muted">{p.tech}</span>}
            </div>
            <h1 className="font-display text-[clamp(26px,3vw,38px)] font-extrabold leading-[1.1] tracking-tight [text-wrap:balance]">{p.title}</h1>
            {p.summary && <p className="deva text-[16px] text-muted">{p.summary}</p>}
            {p.caption && <p className="deva rounded-xl bg-surface-2 px-4 py-3 text-[14.5px] ring-1 ring-line"><span className="font-semibold">Caption: </span>{p.caption}</p>}
          </header>

          {p.making && <Making m={p.making} ep={ep} />}

          {p.asked && <p className="pb-pop rounded-xl bg-info-bg px-4 py-3 text-[14.5px] text-info-fg">You asked for changes: “{p.asked}”. Claude makes them on the next run, then it comes back here.</p>}

          {p.kind === 'CAROUSEL' && <CarouselImages ep={ep} id={p.id} />}

          <section className="space-y-2.5">
            <h2 className="font-display text-[18px] font-bold">What’s said in it</h2>
            {p.claims.length === 0 && <p className="text-[14.5px] text-muted">No factual claims in this piece, so there is nothing to fact-check.</p>}
            {p.claims.map((c: R, n: number) => (
              <div key={c.id} className="pb-rise flex gap-3 rounded-2xl bg-surface p-4 ring-1 ring-line" style={{ animationDelay: `${0.08 * n}s` }} data-testid="review-claim">
                <span aria-hidden className={clsx('mt-1.5 h-3 w-3 shrink-0 rounded-full', DOT[c.tone])} />
                <div className="min-w-0 space-y-1">
                  <p className="deva text-[15px]">“{c.said}”</p>
                  <p className="text-[14px] font-semibold">{c.verdict}</p>
                  {c.backed && <p className="text-[14px] text-muted"><span className="font-semibold text-ink">Backed by research: </span>{c.backed}</p>}
                  {c.not_backed && <p className="text-[14px] text-muted"><span className="font-semibold text-ink">Not backed: </span>{c.not_backed}</p>}
                  {expert && <p className="mt-1 font-mono text-[12px] text-muted">{c.tech}</p>}
                </div>
              </div>
            ))}
          </section>

          <section className="space-y-2">
            <h2 className="font-display text-[18px] font-bold">Checks already done</h2>
            <ul className="space-y-1.5">{p.checks.map((k: R) => (
              <li key={k.text} className="flex items-start gap-2.5 text-[15px]">
                {k.ok === true ? <Check size={18} className="mt-0.5 shrink-0 text-go" aria-label="Done" />
                  : k.ok === false ? <Circle size={16} className="mt-1 shrink-0 text-wait" aria-label="Not yet" />
                  : <Info size={17} className="mt-0.5 shrink-0 text-muted" aria-hidden />}{k.text}</li>))}</ul>
          </section>

          <div className="flex flex-wrap items-center gap-3 border-t border-line pt-5">
            {expert && p.needs.map((n: R) => <ApprovalAction key={n.kind} ep={ep} objectId={p.id} type={n.kind} label={n.label} />)}
            {!expert && s.state === 'ready' && <ApproveAll ep={ep} objectId={p.id} />}
            {!expert && s.state === 'waiting' && <span className="text-[14px] text-muted">{s.note}</span>}
            {p.needs.length === 0 && <span className="pb-pop rounded-full bg-ok-bg px-4 py-2 font-semibold text-ok-fg">Approved</span>}
            {!p.asked && <AskForChanges ep={ep} objectId={p.id} name={p.name} />}
          </div>
          <div className="flex justify-between text-[14px] font-semibold">
            {p.prev ? <Link to={`/ep/${ep}/review/${p.prev}`} className="inline-flex items-center gap-1.5 text-accent-strong"><ArrowLeft size={16} aria-hidden />Previous piece</Link> : <span />}
            {p.next ? <Link to={`/ep/${ep}/review/${p.next}`} className="inline-flex items-center gap-1.5 text-accent-strong">Next piece<ArrowRight size={16} aria-hidden /></Link> : <span />}
          </div>
        </div>
      </div>
    </div>
  )
}
