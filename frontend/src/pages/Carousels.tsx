import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import { Brain, CalendarHeart, Check, ChevronDown, ChevronLeft, ChevronRight, Download, ExternalLink, Layers, Lightbulb, Palette, Pencil, RefreshCw, RotateCcw, Sparkles, Square, Trash2, Upload, UserRound, Wand2, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { get, post, send, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'
import { BringBack } from '../Sharing'

// The Carousel Engine (backend app/carousels.py). Shashank, 2026-12-30: paste a YouTube or Google Drive link, see every topic with the directions it
// could take, pick, and only then is a carousel made. "Edit text" shows directions first; a direction of one's own ("include mindset") or typed words work too.
// Everything made is kept by guest.

export const KEY = ['carousels']
export const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-[12.5px] font-semibold hover:border-accent disabled:opacity-50'
export const primary = 'inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50'
export const field = 'rounded-lg border border-line bg-canvas px-2.5 py-2 text-[14px]'
export const fileUrl = (rel: string, small = false, v: string | number = '') => `/api/carousels/file?path=${encodeURIComponent(rel)}${small ? '&small=1' : ''}&v=${v}`
export const atWork = (x: R) => x.status === 'working' || x.status === 'waiting'
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

export type Act = ReturnType<typeof useAct>
export function useAct() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async (url: string, body?: unknown) => {
    setBusy(true); setErr('')
    try { const got = body instanceof File ? await send<R>(url, body) : await post<R>(url, body); await qc.invalidateQueries({ queryKey: KEY }); return got } catch (e) { setErr(e instanceof Error ? e.message : String(e)); return null } finally { setBusy(false) }
  }
  return { busy, err, run }
}

export const Problem = ({ text }: { text?: string }) => (text ? <div role="alert" className="mt-2 rounded-xl bg-bad-bg px-3 py-2 text-[14px] text-bad-fg">{text}</div> : null)

export function Working({ x, d }: { x: R; d: R }) {
  const act = useAct()
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="working">
      <div role="status" className="flex min-w-0 flex-1 items-center gap-2 rounded-xl bg-info-bg px-3 py-2 text-[14px] text-info-fg">
        <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full bg-wait pb-pulse" />{d.stopping ? 'Stopping… this can take a few seconds.' : x.message}
      </div>
      <button type="button" disabled={act.busy || d.stopping} onClick={() => act.run('/api/carousels/stop')} className={btn}><Square size={12} aria-hidden />Stop</button>
      <Problem text={act.err} />
    </div>
  )
}

export function Choice({ label, value, options, onPick }: { label: string; value: string; options: [string, string][]; onPick: (v: string) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap rounded-xl border border-line bg-canvas p-0.5">
      {options.map(([k, l]) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onPick(k)}
          className={`rounded-lg px-3.5 py-1.5 text-[13px] font-semibold ${value === k ? 'bg-accent text-white shadow-sm' : 'text-muted hover:text-ink'}`}>{l}</button>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- setting up a new computer

function Setup() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: [...KEY, 'setup'], queryFn: () => get<R>('/api/carousels/setup'), staleTime: 60_000 })
  const act = useAct()
  const [checking, setChecking] = useState(false)
  if (!q.data) return null
  const d = q.data as R
  const again = async () => { setChecking(true); try { qc.setQueryData([...KEY, 'setup'], await get<R>('/api/carousels/setup?fresh=true')) } finally { setChecking(false) } }
  const steps = (
    <ul className="grid gap-2">
      {(d.steps as R[]).map((s) => (
        <li key={s.id} className="flex items-start gap-3 rounded-xl border border-line p-3" data-testid={`setup-${s.id}`}>
          <span aria-hidden className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full ${s.ok ? 'bg-ok-bg text-ok-fg' : s.later ? 'bg-none-bg text-none-fg' : 'bg-warn-bg text-warn-fg'}`}>{s.ok ? <Check size={13} /> : s.later ? '·' : '!'}</span>
          <div className="min-w-0 flex-1">
            <p className="text-[14px] font-semibold">{s.name}<span className="sr-only">{s.ok ? ': ready' : s.later ? ': later' : ': needed'}</span></p>
            <p className="text-[13px] text-muted">{s.text}</p>
            {s.trouble && <p className="mt-1 text-[13px] text-bad-fg">{s.trouble}</p>}
            {s.allow && <button type="button" disabled={act.busy} onClick={() => act.run('/api/carousels/setup', { allow: true })} className={`${primary} mt-2`}>{act.busy ? 'Opening YouTube once to check…' : 'Allow'}</button>}
            {s.link && <a href={s.link} target="_blank" rel="noreferrer" className={`${btn} mt-2`}><ExternalLink size={13} aria-hidden />Get Google Chrome</a>}
          </div>
        </li>
      ))}
    </ul>
  )
  const check = <button type="button" disabled={checking} onClick={again} className={`${btn} mt-3`}><RefreshCw size={13} aria-hidden />{checking ? 'Checking…' : 'Check again'}</button>
  if (d.ready) return <div className="mb-5"><Collapse summary="This computer is ready">{steps}{check}</Collapse></div>
  return (
    <Card className="mb-5">
      <h2 className="text-[17px] font-bold">Set up this computer</h2>
      <p className="mb-3 mt-0.5 text-[14px] text-muted">You do this once. It needs a few things before the first carousel, and tells you what is still missing.</p>
      {steps}{check}<Problem text={act.err} />
    </Card>
  )
}

// ---------------------------------------------------------------- a new video

function Add() {
  const act = useAct()
  const [kind, setKind] = useState('youtube')
  const [size, setSize] = useState('clip')
  const [link, setLink] = useState('')
  const [guest, setGuest] = useState('')
  const [direction, setDirection] = useState('')
  return (
    <Card className="mb-6">
      <form onSubmit={async (e) => { e.preventDefault(); if (await act.run('/api/carousels/videos', { link, kind, size, guest, direction })) { setLink(''); setGuest(''); setDirection('') } }}>
        <div className="flex flex-wrap gap-3">
          <Choice label="Where the video is" value={kind} onPick={setKind} options={[['youtube', 'YouTube link'], ['drive', 'Google Drive link']]} />
          <Choice label="What it is" value={size} onPick={setSize} options={[['clip', 'Clip'], ['whole', 'Whole podcast']]} />
        </div>
        <p className="mt-2 text-[13px] text-muted">
          {size === 'clip' ? 'One careful read, a handful of topics.' : 'Read in parts so nothing in the middle is missed, then all topics are compared and the strongest come first. This takes longer.'}
          {kind === 'drive' && ' Pictures come straight from the video, so they are the sharpest.'}
        </p>
        <label htmlFor="link" className="sr-only">Link</label>
        <input id="link" value={link} onChange={(e) => setLink(e.target.value)} placeholder={kind === 'youtube' ? 'https://www.youtube.com/watch?v=…' : 'https://drive.google.com/file/d/…'} className={`${field} mt-3 w-full`} />
        <div className="mt-3 flex flex-wrap gap-3">
          <label className="min-w-[200px] flex-1 text-[12.5px] font-semibold">Guest's name<input value={guest} maxLength={60} onChange={(e) => setGuest(e.target.value)} placeholder="As it should stand on the slides" className={`${field} mt-1 w-full font-normal`} /></label>
          <label className="min-w-[260px] flex-[2] text-[12.5px] font-semibold">A direction, if you have one<input value={direction} maxLength={300} onChange={(e) => setDirection(e.target.value)} placeholder="Find me mindset topics" className={`${field} mt-1 w-full font-normal`} /></label>
        </div>
        <button type="submit" disabled={act.busy || !link.trim()} className={`${primary} mt-4`}><Sparkles size={15} aria-hidden />Find topics</button>
        <Problem text={act.err} />
      </form>
    </Card>
  )
}

// ---------------------------------------------------------------- topics and their directions

function Topic({ s, t }: { s: R; t: R }) {
  const act = useAct()
  const [pick, setPick] = useState(0)
  const [own, setOwn] = useState('')
  const [big, setBig] = useState(false)
  const url = `/api/carousels/videos/${s.id}/topics/${t.id}`
  const angle = t.angles[pick] as R | undefined
  const mine = pick < 0
  if (t.dropped) return null
  return (
    <li className="rounded-2xl border border-line bg-surface p-4" data-testid="topic">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[12.5px] font-semibold text-muted">
            {t.kind === 'list' && <span className="mr-2 rounded-full bg-info-bg px-2 py-0.5 text-info-fg">List of {t.items.length}</span>}
            {t.explain?.fits && <span className="mr-2 inline-flex items-center gap-1 rounded-full bg-ok-bg px-2 py-0.5 text-ok-fg"><Lightbulb size={12} aria-hidden />Explainer Recommended</span>}
            {t.name} · {clock(t.start)} · {t.score}/10
          </p>
          <p className="mt-1.5 text-[21px] font-extrabold leading-tight" data-testid="hook">{mine ? own.trim() ? `In your direction: ${own.trim()}` : 'Your own direction' : (angle?.hook as string[]).join(' ')}</p>
          <p className="mt-1 text-[13.5px] text-muted">{t.point}</p>
        </div>
        <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/drop`, {})} className={btn} title="It learns from this"><X size={13} aria-hidden />Not for us</button>
      </div>
      <fieldset className="mt-3">
        <legend className="text-[12.5px] font-semibold">Direction</legend>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {(t.angles as R[]).map((a, i) => (
            <button key={a.name} type="button" aria-pressed={pick === i} title={a.why} onClick={() => setPick(i)}
              className={`rounded-full border px-3 py-1 text-[13px] font-semibold ${pick === i ? 'border-accent bg-accent text-white' : 'border-line hover:border-accent'}`}>{a.name}</button>
          ))}
          <button type="button" aria-pressed={mine} onClick={() => setPick(-1)} className={`rounded-full border border-dashed px-3 py-1 text-[13px] font-semibold ${mine ? 'border-accent bg-accent text-white' : 'border-line hover:border-accent'}`}>My own…</button>
        </div>
        {mine && <input autoFocus aria-label="Your own direction" value={own} maxLength={500} onChange={(e) => setOwn(e.target.value)} placeholder="Include mindset" className={`${field} mt-2 w-full`} />}
      </fieldset>
      <blockquote className="mt-3 border-l-4 border-accent pl-3 text-[14px]">
        <p className="font-semibold">“{t.quote.words}”</p>
        {t.quote.english && <p className="text-[13px] text-muted">“{t.quote.english}”</p>}
        <p className="text-[12.5px] text-muted">{t.quote.who === 'host' ? 'Himeesh' : s.guest || 'The guest'}</p>
      </blockquote>
      {t.items?.length > 0 && <ol className="mt-3 list-decimal space-y-0.5 pl-5 text-[13.5px]">{(t.items as R[]).map((x) => <li key={x.from}>{x.text} <span className="text-muted">({clock(x.at)})</span></li>)}</ol>}
      {t.care && <p className="mt-3 rounded-xl bg-warn-bg px-3 py-2 text-[13px] text-warn-fg">Before you post it: {t.care}</p>}
      {t.explain?.fits && (
        <div className="mt-3 rounded-xl border border-line bg-canvas p-3" data-testid="explainer">
          <p className="text-[13.5px]"><span className="font-semibold">Better as an explainer:</span> {t.explain.why}</p>
          {t.explain.lesson && <p className="mt-1 text-[13.5px]"><span className="font-semibold">What people take away:</span> {t.explain.lesson}</p>}
          {t.mockup && <button type="button" onClick={() => setBig(!big)} aria-expanded={big} title={big ? 'Make it smaller' : 'Make it bigger'} className={`mt-2 block w-full overflow-hidden rounded-lg ${big ? 'max-w-[720px]' : 'max-w-[340px]'}`}><img src={fileUrl(t.mockup, false, t.mocked)} alt="How it would look: the first slide and one from the inside" loading="lazy" className="w-full" /></button>}
          {t.mockup && <p className="mt-1 text-[12px] text-muted">A mockup. The text gets better when it is made.</p>}
          <button type="button" disabled={act.busy || (mine && !own.trim())} onClick={() => act.run(`${url}/make`, { explainer: true, ...(mine ? { direction: own } : { angle: pick }) })} className={`${primary} mt-2.5`}><Lightbulb size={15} aria-hidden />Make it as an explainer</button>
        </div>
      )}
      {t.explain && !t.explain.fits && <p className="mt-3 text-[12.5px] text-muted" data-testid="no-explainer">Not recommended as an explainer: {t.explain.why}</p>}
      <button type="button" disabled={act.busy || (mine && !own.trim())} onClick={() => act.run(`${url}/make`, mine ? { direction: own } : { angle: pick })} className={`${t.explain?.fits ? btn : primary} mt-3.5`}><Wand2 size={15} aria-hidden />{t.explain?.fits ? 'Make a normal carousel' : 'Make this carousel'}</button>
      <Problem text={act.err} />
    </li>
  )
}

function Video({ s, d, onNamed }: { s: R; d: R; onNamed: (name: string) => void }) {
  const act = useAct()
  const [more, setMore] = useState('')
  const [name, setName] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const url = `/api/carousels/videos/${s.id}`
  const topics = (s.topics as R[]).filter((t) => !t.dropped)
  const away = (s.topics as R[]).filter((t) => t.dropped)
  const shown = all ? topics : topics.slice(0, 6)
  return (
    <Card className="mb-5" >
      <div data-testid="video">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-[16px] font-bold">{s.title || 'New video'}</h3>
            <p className="text-[12.5px] text-muted">{s.kind === 'youtube' ? 'YouTube' : 'Google Drive'} · {s.size === 'clip' ? 'Clip' : 'Whole podcast'}{s.seconds ? ` · ${clock(s.seconds)}` : ''}{s.carousels ? ` · ${s.carousels} carousel${s.carousels === 1 ? '' : 's'} made` : ''}</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {name === null ? <button type="button" disabled={atWork(s)} onClick={() => setName(s.guest || '')} className={btn}><UserRound size={13} aria-hidden />{s.guest || 'Add the guest’s name'}</button>
              : <form className="flex gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`${url}/guest`, { name })) { onNamed(name.trim()); setName(null) } }}>
                <input autoFocus aria-label="Guest's name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} className={`${field} py-1`} />
                <button type="submit" disabled={act.busy || !name.trim()} className={btn}>Save</button></form>}
            {topics.length > 0 && !atWork(s) && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/again`, { pictures: true })} className={btn}><RefreshCw size={13} aria-hidden />Take new pictures</button>}
            {!s.carousels && !atWork(s) && <button type="button" disabled={act.busy} onClick={() => act.run(`/api/carousels/remove/${s.id}`)} className={btn} aria-label="Remove this video"><Trash2 size={13} aria-hidden /></button>}
          </div>
        </div>
        <Problem text={act.err} />
        <div className="mt-3">
          {atWork(s) ? <Working x={s} d={d} />
            : s.status === 'asking' ? (
              <div>
                <p className="text-[14px] font-semibold">{s.message} Click on the face. It asks only once.</p>
                <div className="mt-2 flex flex-wrap gap-3">
                  {(s.faces as string[]).map((f, i) => <button key={f} type="button" disabled={act.busy} onClick={() => act.run(`${url}/host`, { face: i })} aria-label={`Face ${i + 1}`} className="overflow-hidden rounded-2xl border-2 border-line hover:border-accent"><img src={fileUrl(f)} alt="" className="h-32 w-32 object-cover" /></button>)}
                  <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/host`, {})} className={btn}>{d.host} isn't in this video</button>
                </div>
              </div>
            ) : (
              <p className={`text-[13.5px] ${s.trouble ? 'text-bad-fg' : 'text-muted'}`}>{s.message}{(s.status === 'failed' || s.trouble) && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/again`)} className={`${btn} ml-2`}><RefreshCw size={13} aria-hidden />Try again</button>}</p>
            )}
        </div>
        {!atWork(s) && topics.some((t) => !t.explain) && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/explainers`)} className={`${btn} mt-3`}><Lightbulb size={13} aria-hidden />Which would work as an explainer?</button>}
        {topics.length > 0 && <>
          <ul className="mt-4 grid gap-3">{shown.map((t) => <Topic key={t.id} s={s} t={t} />)}</ul>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {topics.length > 6 && <button type="button" onClick={() => setAll(!all)} className={btn}>{all ? 'Show fewer' : `Show all ${topics.length} topics`}</button>}
            {!atWork(s) && <form className="flex min-w-[300px] flex-1 gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`${url}/topics`, { direction: more })) setMore('') }}>
              <input aria-label="A direction for more topics" value={more} maxLength={400} onChange={(e) => setMore(e.target.value)} placeholder="More topics, for example: about raising children" className={`${field} flex-1 py-1.5`} />
              <button type="submit" disabled={act.busy} className={btn}><Sparkles size={13} aria-hidden />Find more</button></form>}
          </div>
        </>}
        {away.length > 0 && <div className="mt-3"><Collapse summary={`Not for us (${away.length})`}><ul className="space-y-1.5 text-[13.5px]">{away.map((t) => <li key={t.id}>{t.name} <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/topics/${t.id}/drop`, { back: true })} className={`${btn} ml-1`}>Bring back</button></li>)}</ul></Collapse></div>}
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------- one carousel

/** Shows ways to go, takes a direction of one's own. */
function Ways({ ways, busy, onGo, label }: { ways: R[]; busy: boolean; onGo: (direction: string) => void; label: string }) {
  const [own, setOwn] = useState('')
  return (
    <div>
      <ul className="grid gap-1.5">
        {ways.slice(0, 8).map((w) => (
          <li key={w.name}><button type="button" disabled={busy} onClick={() => onGo(`${w.name}: ${w.hook}`)} className="w-full rounded-xl border border-line px-3 py-2 text-left hover:border-accent disabled:opacity-50">
            <span className="text-[12.5px] font-semibold text-muted">{w.name}</span><span className="block text-[14.5px] font-bold leading-snug">{w.hook}</span></button></li>
        ))}
      </ul>
      <form className="mt-2 flex gap-1.5" onSubmit={(e) => { e.preventDefault(); onGo(own) }}>
        <input aria-label={label} value={own} maxLength={500} onChange={(e) => setOwn(e.target.value)} placeholder="Your own direction: include mindset" className={`${field} min-w-0 flex-1`} />
        <button type="submit" disabled={busy || !own.trim()} className={btn}><Sparkles size={13} aria-hidden />Go</button>
      </form>
    </div>
  )
}

/** The words in the list, comparison or question on an explainer slide, one after the other (backend carousels_explainer.texts_of). */
const blockTexts = (b?: R | null): string[] => (!b ? [] : b.kind === 'list' ? b.items : b.kind === 'ask' ? [b.text] : [b.left.big, b.left.small, b.right.big, b.right.small])
const sentences = (s: R) => [...((s.body as string[]) || []), ...blockTexts(s.block)].join(' ').replaceAll('*', '')

function Typed({ x, first, busy, onSave }: { x: R; first: boolean; busy: boolean; onSave: (body: R) => void }) {
  const [lines, setLines] = useState<R[]>([])
  const [q, setQ] = useState({ words: '', english: '' })
  const [story, setStory] = useState('')
  const [body, setBody] = useState('')
  const [block, setBlock] = useState<string[]>([])
  useEffect(() => {
    setLines((x.lines as R[]).map((l) => ({ ...l })))
    setQ({ words: x.quote?.words || '', english: x.quote?.english || '' })
    setStory(x.story || '')
    setBody(((x.body as string[]) || []).join('\n'))
    setBlock(blockTexts(x.block))
  }, [x])
  const onSlide = x.story === undefined               // made before this rule: the quote stands on the slide
  const put = (i: number, v: R) => setLines(lines.map((l, k) => (k === i ? { ...l, ...v } : l)))
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSave({ lines: lines.filter((l) => l.text.trim()), ...(x.quote && onSlide ? { quote: q.words, english: q.english } : {}), ...(x.body || first || x.role === 'save' ? {} : { story: story }), ...(x.body ? { body: body.split('\n').filter((l) => l.trim()), block } : {}) }) }}>
      {lines.map((l, i) => (
        <div key={i} className="mb-1.5 flex items-center gap-2">
          <input aria-label={`Line ${i + 1}`} value={l.text} maxLength={60} onChange={(e) => put(i, { text: e.target.value })} className={`${field} min-w-0 flex-1 font-semibold`} />
          {!x.key && <label className="inline-flex items-center gap-1 text-[12.5px]"><input type="checkbox" checked={!!l.yellow} onChange={(e) => put(i, { yellow: e.target.checked })} />Yellow</label>}
        </div>
      ))}
      {lines.length < 3 && <button type="button" onClick={() => setLines([...lines, { text: '', yellow: false }])} className={btn}>Add a line</button>}
      {!x.body && !first && x.role !== 'save' && <label className="mt-3 block text-[12.5px] font-semibold">What happened, small under the bold line<input value={story} maxLength={130} onChange={(e) => setStory(e.target.value)} className={`${field} mt-1 w-full font-normal`} /></label>}
      {x.quote && onSlide && <div className="mt-3 grid gap-1.5">
        <label className="text-[12.5px] font-semibold">What was said, in Roman letters<textarea rows={2} value={q.words} onChange={(e) => setQ({ ...q, words: e.target.value })} className={`${field} mt-1 w-full font-normal`} /></label>
        <label className="text-[12.5px] font-semibold">What it means in English<textarea rows={2} value={q.english} onChange={(e) => setQ({ ...q, english: e.target.value })} className={`${field} mt-1 w-full font-normal`} /></label>
      </div>}
      {x.body && !first && <div className="mt-3 grid gap-1.5">
        <label className="text-[12.5px] font-semibold">Sentences, one paragraph on each line. Put *stars* around the words to highlight.<textarea rows={4} value={body} onChange={(e) => setBody(e.target.value)} className={`${field} mt-1 w-full font-normal`} /></label>
        {block.map((t, i) => <input key={i} aria-label={`Box ${i + 1}`} value={t} maxLength={80} onChange={(e) => setBlock(block.map((o, k) => (k === i ? e.target.value : o)))} className={field} />)}
      </div>}
      <button type="submit" disabled={busy} className={`${primary} mt-3`}><Check size={15} aria-hidden />{busy ? 'Drawing…' : 'Use these words'}</button>
    </form>
  )
}

const Lines = ({ lines }: { lines: R[] }) => <>{lines.map((l, i) => <span key={i} className={l.yellow ? 'text-accent underline decoration-2 underline-offset-4' : ''}>{i ? ' ' : ''}{l.text}</span>)}</>

/** The new text of the whole carousel, to read before anything is drawn. */
function Draft({ c, act }: { c: R; act: Act }) {
  const d = c.draft as R
  return (
    <div className="rounded-2xl border-2 border-accent p-4" data-testid="draft">
      <p className="text-[15px] font-bold">New text, steered to: {d.direction}</p>
      {d.note && <p className="mt-1 text-[13px] text-muted">{d.note}</p>}
      <ol className="mt-3 space-y-2.5">
        {(d.slides as R[]).map((s, i) => (
          <li key={i} className="grid gap-x-4 gap-y-0.5 text-[14px] sm:grid-cols-2">
            <p className="text-muted"><span className="mr-2 font-semibold">{i + 1}</span>{(c.slides[i]?.lines as R[] | undefined)?.map((l) => l.text).join(' ') || '(new slide)'}</p>
            <div><p className="font-bold">{s.lead && `${s.lead} `}{(s.lines as R[]).map((l) => l.text).join(' ')}</p>{s.story && <p className="text-[13px]">{s.story}</p>}{s.quote && <p className="text-[12.5px] text-muted">Really said: “{s.quote.words}”</p>}{sentences(s) && <p className="text-[13px]">{sentences(s)}</p>}</div>
          </li>
        ))}
      </ol>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" disabled={act.busy} onClick={() => act.run(`/api/carousels/${c.id}/draft`, { use: true })} className={primary}><Check size={15} aria-hidden />{act.busy ? 'Drawing…' : 'Use this text'}</button>
        <button type="button" disabled={act.busy} onClick={() => act.run(`/api/carousels/${c.id}/draft`, { use: false })} className={btn}>Keep the old one</button>
      </div>
    </div>
  )
}

function EditText({ c, n, act, onClose }: { c: R; n: number; act: Act; onClose: () => void }) {
  const [whole, setWhole] = useState(false)
  const x = c.slides[n - 1] as R
  const d = c.draft as R | null
  const url = `/api/carousels/${c.id}`
  const offered = d && d.n === n ? (d.texts as R[]) : (x.others as R[])
  return (
    <div className="rounded-2xl border border-line p-4" data-testid="edit-text">
      <div className="mb-3 flex items-center justify-between gap-2">
        <Choice label="What to change" value={whole ? 'all' : 'one'} onPick={(v) => setWhole(v === 'all')} options={[['one', `Slide ${n}`], ['all', 'Whole carousel']]} />
        <button type="button" onClick={onClose} className={btn} aria-label="Close Edit text"><X size={13} aria-hidden /></button>
      </div>
      {whole ? <>
        <p className="mb-2 text-[13px] text-muted">Pick where the whole carousel should go, or say it yourself. You read the new text before anything is drawn.</p>
        <Ways ways={c.ways} busy={act.busy} label="A direction for the whole carousel" onGo={(direction) => act.run(`${url}/steer`, { direction })} />
      </> : <>
        <p className="mb-1.5 text-[13px] font-semibold">Directions for this slide</p>
        {d?.n === n && d.note && <p className="mb-2 text-[13px] text-muted">{d.note}</p>}
        <ul className="grid gap-1.5">
          {offered.map((o, i) => <li key={i}><button type="button" disabled={act.busy} onClick={() => act.run(`${url}/slides/${n}/text`, { lines: o.lines, name: o.name })} className="w-full rounded-xl border border-line px-3 py-2 text-left hover:border-accent disabled:opacity-50">
            <span className="text-[12.5px] font-semibold text-muted">{o.name}</span><span className="block text-[14.5px] font-bold leading-snug"><Lines lines={o.lines} /></span></button></li>)}
        </ul>
        <div className="mt-2"><Ways ways={[]} busy={act.busy} label="A direction for this slide" onGo={(direction) => act.run(`${url}/steer`, { direction, slide: n })} /></div>
        <p className="mb-1.5 mt-4 text-[13px] font-semibold">Or type the words yourself</p>
        <Typed x={x} first={n === 1} busy={act.busy} onSave={(body) => act.run(`${url}/slides/${n}/text`, body)} />
      </>}
    </div>
  )
}

/** Other designs for the whole carousel: each on the real slides, with why it suits. Shashank, 2026-12-31: "right under that there is another button where we can give a design direction". */
function EditDesign({ c, act, onClose }: { c: R; act: Act; onClose: () => void }) {
  const [own, setOwn] = useState('')
  const g = c.designs as R | undefined
  const url = `/api/carousels/${c.id}/design`
  const options = ((g?.options ?? []) as R[]).map((o, i): R => ({ ...o, i }))
  const list = (some: R[], best: boolean) => (
    <ul className="grid gap-2.5">{some.map((o, k) => (
      <li key={o.files[0]}><button type="button" disabled={act.busy || o.used} aria-pressed={o.used} onClick={() => act.run(url, { use: o.i })} className={`w-full rounded-xl border p-3 text-left disabled:cursor-default ${o.used ? 'border-accent' : 'border-line hover:border-accent disabled:opacity-50'}`}>
        <span className="flex flex-wrap items-center gap-2"><span className="text-[15px] font-bold">{o.name}</span>
          {best && k === 0 && <span className="rounded-full bg-info-bg px-2 py-0.5 text-[12px] font-semibold text-info-fg">Suits it best</span>}
          {o.used && <span className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-muted"><Check size={13} aria-hidden />On your slides now</span>}</span>
        <span className="mt-0.5 block text-[13px] text-muted">{o.why}</span>
        <span className="mt-2 grid grid-cols-3 gap-1.5">{(o.files as string[]).map((f) => <img key={f} src={fileUrl(f)} alt="" className="w-full rounded-md" />)}</span>
      </button></li>
    ))}</ul>
  )
  const asked = options.filter((o) => o.direction), found = options.filter((o) => !o.direction)
  return (
    <div className="rounded-2xl border border-line p-4" data-testid="edit-design">
      <div className="mb-1 flex items-center justify-between gap-2">
        <p className="text-[15px] font-bold">Designs for the whole carousel</p>
        <button type="button" onClick={onClose} className={btn} aria-label="Close Edit design"><X size={13} aria-hidden /></button>
      </div>
      <p className="mb-3 text-[13px] text-muted">Only the drawing changes. The words, people and quotes stay.</p>
      {g && <>
        {g.note && <p className="mb-2 rounded-xl bg-warn-bg px-3 py-2 text-[13px] text-warn-fg">{g.note}</p>}
        {g.now?.why && <p className="mb-3 text-[13px]"><span className="font-semibold">The design it has now{g.now.best ? ' still suits it best' : ''}:</span> {g.now.why}</p>}
        {asked.length > 0 && <><p className="mb-2 text-[13px]"><span className="font-semibold">Your direction:</span> {asked[0].direction}</p>{list(asked, false)}</>}
        {found.length > 0 && <>{asked.length > 0 && <p className="mb-2 mt-4 text-[13px] font-semibold">Recommended</p>}{list(found, !g.now?.best)}</>}
      </>}
      <form className="mt-3 flex gap-1.5" onSubmit={(e) => { e.preventDefault(); void act.run(url, { direction: own }) }}>
        <input aria-label="A direction for the design" value={own} maxLength={500} onChange={(e) => setOwn(e.target.value)} placeholder="Your own design direction: show it as a mountain" className={`${field} min-w-0 flex-1`} />
        <button type="submit" disabled={act.busy || !own.trim()} className={btn}><Sparkles size={13} aria-hidden />Go</button>
      </form>
      <button type="button" disabled={act.busy} onClick={() => act.run(url, {})} className={`${btn} mt-2`}>{g ? <><RefreshCw size={13} aria-hidden />Suggest other designs</> : <><Sparkles size={13} aria-hidden />Suggest designs that suit it</>}</button>
    </div>
  )
}

function Pictures({ c, s, n, act }: { c: R; s: R; n: number; act: Act }) {
  const x = c.slides[n - 1] as R
  const who = x.show === 'both' ? ['guest', 'host'] : [x.show]
  return (
    <Collapse summary="Change the picture">
      {x.show === 'none' ? <p className="text-[13px] text-muted">Nobody is on this slide.</p> : who.map((w) => (
        <div key={w} className="mb-2"><p className="mb-1 text-[12.5px] font-semibold">{w === 'host' ? 'Himeesh' : s.guest || 'The guest'}</p>
          <div className="flex flex-wrap gap-2">{(s.stills?.[w] as R[] | undefined)?.map((p) => (
            <button key={p.id} type="button" disabled={act.busy} aria-pressed={x.stills?.[w] === p.id} aria-label={`Picture ${p.id}`} onClick={() => act.run(`/api/carousels/${c.id}/slides/${n}/picture`, { who: w, still: p.id })}
              className={`h-20 w-24 overflow-hidden rounded-xl border-2 bg-[#222] ${x.stills?.[w] === p.id ? 'border-accent' : 'border-line hover:border-accent'}`}><img src={fileUrl(p.file, true)} alt="" loading="lazy" className="h-full w-full object-cover object-top" /></button>
          ))}</div></div>
      ))}
    </Collapse>
  )
}

/** On a compilation: any picture of the podcast a slide is about, the thumbnail, or one of the team's own (backend carousels_compile.use_picture). */
function PodcastPictures({ c, n, act }: { c: R; n: number; act: Act }) {
  const x = c.slides[n - 1] as R
  const all = c.podcasts as R[]
  const [instead, setInstead] = useState('')
  const pics = x.pics as string[]
  const old = pics.includes(instead) ? instead : pics[0] || ''
  const of = (id: string) => all.find((p) => (p.pictures as R[]).some((q) => q.id === id))
  const some = x.sid ? all.filter((p) => p.id === x.sid) : [...all].sort((a, b) => Number(b === of(old)) - Number(a === of(old)))
  const url = `/api/carousels/${c.id}/slides/${n}/podcast-picture`
  const own = async (p: R, f?: File) => {
    const got = f && await act.run(`/api/carousels/compilations/${c.source}/podcasts/${p.id}/picture`, f)
    if (got) await act.run(url, { picture: got.picture, instead: old })
  }
  const face = (on: boolean) => `h-20 w-28 overflow-hidden rounded-xl border-2 bg-[#222] disabled:opacity-60 ${on ? 'border-accent' : 'border-line hover:border-accent'}`
  const file = (id: string) => (of(id)?.pictures as R[] | undefined)?.find((q) => q.id === id)?.file || ''
  const kind = (id: string) => String((of(id)?.pictures as R[] | undefined)?.find((q) => q.id === id)?.kind || '').replace('own', 'thumb')
  const trio = Boolean(x.sid) && pics.length > 1          // guest, host and thumbnail each keep their place, so only pictures of the same one are offered
  const names: Record<string, string> = { thumb: 'The thumbnail', own: 'Your own picture', host: 'A picture of Himeesh', guest: 'A picture of the guest' }
  return (
    <Collapse summary="Change the picture">
      {pics.length > 1 && <div className="mb-3"><p className="mb-1 text-[12.5px] font-semibold">Which one do you want to change?</p>
        <div className="flex flex-wrap gap-2">{pics.map((p, i) => <button key={p} type="button" aria-label={`Picture ${i + 1} on this slide`} aria-pressed={old === p} onClick={() => setInstead(p)} className={face(old === p)}><img src={fileUrl(file(p), true)} alt="" className="h-full w-full object-cover" /></button>)}</div></div>}
      {some.map((p) => (
        <div key={p.id} className="mb-3"><p className="mb-1 text-[12.5px] font-semibold">{p.guest || p.title}</p>
          <div className="flex flex-wrap gap-2">
            {(p.pictures as R[]).filter((q) => !trio || kind(q.id) === kind(old)).map((q) => <button key={q.id} type="button" disabled={act.busy} aria-pressed={pics.includes(q.id)} aria-label={names[q.kind]} onClick={() => act.run(url, { picture: q.id, instead: old })} className={face(pics.includes(q.id))}><img src={fileUrl(q.file, true)} alt="" loading="lazy" className="h-full w-full object-cover" /></button>)}
            {(!trio || kind(old) === 'thumb') && <OwnPicture label="Your own" busy={act.busy} onPick={(f) => own(p, f)} />}
          </div></div>
      ))}
    </Collapse>
  )
}

export function OwnPicture({ label, busy, onPick }: { label: string; busy: boolean; onPick: (f?: File) => void }) {
  return <label className={`${btn} cursor-pointer self-center focus-within:border-accent`}><Upload size={13} aria-hidden />{label}<input type="file" accept="image/*,.jpg,.jpeg,.png" className="sr-only" disabled={busy} onChange={(e) => { onPick(e.target.files?.[0]); e.target.value = '' }} /></label>
}

export function Carousel({ c, s, d, open, onOpen }: { c: R; s: R; d: R; open: boolean; onOpen: (v: boolean) => void }) {
  const act = useAct()
  const [n, setN] = useState(1)
  const [edit, setEdit] = useState<'' | 'text' | 'design'>('')
  const slides = c.slides as R[]
  const at = Math.min(n, slides.length || 1)
  const x = slides[at - 1]
  const url = `/api/carousels/${c.id}`
  const v = `${c.shown}-${c.versions.length}-${c.drawn}`
  const step = (k: number) => setN(Math.max(1, Math.min(slides.length, at + k)))
  return (
    <article className="rounded-2xl border border-line bg-surface p-4" data-testid="carousel">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h4 className="text-[15.5px] font-bold">{c.title}{c.explainer && <span className="ml-2 rounded-full bg-info-bg px-2 py-0.5 align-middle text-[12px] font-semibold text-info-fg">Explainer</span>}</h4>
          <p className="text-[12.5px] text-muted">{c.direction ? `Your direction: ${c.direction}` : c.angle?.name} · {new Date(c.made_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}{slides.length ? ` · ${slides.length} slides` : ''}{c.video ? ` · from ${c.video}` : ''}{d.shared && c.made_by ? ` · made by ${c.made_by}` : ''}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {slides.length > 0 && <a href={`${url}/zip`} className={btn}><Download size={13} aria-hidden />Download all</a>}
          {slides.length > 0 && !c.explainer && !c.compile && !atWork(c) && <button type="button" disabled={act.busy} title="Makes a new one. This one stays as it is." onClick={() => {
            if (c.fit?.fits === false && !window.confirm(`This topic may be weak as an explainer. ${c.fit.why}\n\nMake it anyway? This carousel stays as it is.`)) return
            void act.run(`${url}/explain`)
          }} className={btn}><Lightbulb size={13} aria-hidden />Turn into explainer</button>}
          {slides.length > 0 && <button type="button" onClick={() => onOpen(!open)} aria-expanded={open} className={btn}>{open ? 'Close' : <><Pencil size={13} aria-hidden />Open</>}</button>}
          {!atWork(c) && <button type="button" disabled={act.busy} aria-label={`Delete ${c.title}`} onClick={() => { if (window.confirm(`Delete this carousel and its saved slides?${d.shared ? ' It goes for the whole team, and can be brought back for 30 days at the bottom of this page.' : ''}`)) void act.run(`/api/carousels/remove/${c.id}`) }} className={btn}><Trash2 size={13} aria-hidden /></button>}
        </div>
      </div>
      <div className="mt-2">{atWork(c) ? <Working x={c} d={d} /> : (c.trouble || !slides.length || open) && c.message && <p className={`text-[13.5px] ${c.trouble ? 'text-bad-fg' : 'text-muted'}`}>{c.message}
        {!slides.length && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/again`)} className={`${btn} ml-2`}><RefreshCw size={13} aria-hidden />Try again</button>}</p>}</div>
      <Problem text={act.err} />
      {slides.length > 0 && !open && <button type="button" onClick={() => onOpen(true)} aria-label={`Open ${c.title}`} className="mt-3 flex w-full gap-1 overflow-hidden rounded-xl">{slides.map((p) => <img key={p.file} src={fileUrl(p.file, true, v)} alt="" loading="lazy" className="min-w-0 flex-1" />)}</button>}
      {open && x && (
        <div className="mt-3 grid gap-5 lg:grid-cols-[minmax(0,460px)_minmax(0,1fr)]">
          <div>
            <div className="relative overflow-hidden rounded-2xl bg-black" onKeyDown={(e) => { if (e.key === 'ArrowRight') step(1); if (e.key === 'ArrowLeft') step(-1) }}>
              <img src={fileUrl(x.file, false, v)} alt={x.end ? 'The last slide: our logo and usernames' : `Slide ${at}: ${(x.lines as R[]).map((l) => l.text).join(' ')}`} className="w-full" />
              <button type="button" aria-label="Previous slide" disabled={at === 1} onClick={() => step(-1)} className="absolute left-2 top-1/2 grid h-9 w-9 place-items-center rounded-full bg-white/90 text-black disabled:opacity-0"><ChevronLeft size={20} /></button>
              <button type="button" aria-label="Next slide" disabled={at === slides.length} onClick={() => step(1)} className="absolute right-2 top-1/2 grid h-9 w-9 place-items-center rounded-full bg-white/90 text-black disabled:opacity-0"><ChevronRight size={20} /></button>
            </div>
            <div className="mt-2 flex gap-1.5">{slides.map((p, i) => <button key={p.file} type="button" aria-label={`Slide ${i + 1}`} aria-current={at === i + 1} onClick={() => setN(i + 1)} className={`min-w-0 flex-1 overflow-hidden rounded-lg border-2 ${at === i + 1 ? 'border-accent' : 'border-transparent'}`}><img src={fileUrl(p.file, true, v)} alt="" /></button>)}</div>
          </div>
          <div className="grid content-start gap-3">
            {c.care && <p className="rounded-xl bg-warn-bg px-3 py-2 text-[13px] text-warn-fg">Before you post it: {c.care}</p>}
            {c.weak && <p className="rounded-xl bg-warn-bg px-3 py-2 text-[13px] text-warn-fg">This topic may be weak as an explainer. {c.weak}</p>}
            {x.proof?.length > 0 && <div className="rounded-xl border border-line px-3 py-2" data-testid="proof"><p className="text-[12.5px] font-semibold">What was really said</p>{(x.proof as R[]).map((p) => (
              <blockquote key={p.from} className="mt-1.5 border-l-4 border-accent pl-3 text-[13.5px]">“{p.from}”{p.english && <span className="block text-muted">“{p.english}”</span>}<span className="block text-[12.5px] text-muted">{p.who === 'host' ? 'Himeesh' : s.guest || 'The guest'}</span></blockquote>))}</div>}
            {!c.compile && x.quote && x.story !== undefined && <div className="rounded-xl border border-line px-3 py-2" data-testid="proof"><p className="text-[12.5px] font-semibold">What was really said</p>
              <blockquote className="mt-1.5 border-l-4 border-accent pl-3 text-[13.5px]">“{x.quote.words}”{x.quote.english && <span className="block text-muted">“{x.quote.english}”</span>}<span className="block text-[12.5px] text-muted">{x.quote.who === 'host' ? 'Himeesh' : s.guest || 'The guest'}</span></blockquote></div>}
            {c.compile && x.quote && <div className="rounded-xl border border-line px-3 py-2" data-testid="proof"><p className="text-[12.5px] font-semibold">What was really said</p>
              <blockquote className="mt-1.5 border-l-4 border-accent pl-3 text-[13.5px]">“{x.quote.words}”{x.quote.english && <span className="block text-muted">“{x.quote.english}”</span>}<span className="block text-[12.5px] text-muted">{x.name || 'The guest'} · at {clock(x.at)} in {(c.podcasts as R[]).find((p) => p.id === x.sid)?.title}</span></blockquote></div>}
            {c.draft?.slides ? <Draft c={c} act={act} /> : atWork(c) ? null : x.end ? <p className="text-[13.5px] text-muted">Our logo and usernames. Every carousel ends with this slide.</p> : <>
              {edit === 'text' ? <EditText c={c} n={at} act={act} onClose={() => setEdit('')} />
                : <button type="button" onClick={() => setEdit('text')} className={`${primary} justify-self-start`}><Pencil size={15} aria-hidden />Edit text</button>}
              {c.compile ? null : edit === 'design' ? <EditDesign c={c} act={act} onClose={() => setEdit('')} />
                : <button type="button" disabled={act.busy} onClick={() => { setEdit('design'); if (!c.designs) void act.run(`${url}/design`, {}) }} className={`${primary} justify-self-start`}><Palette size={15} aria-hidden />Edit design</button>}
            </>}
            {!atWork(c) && !x.end && (c.compile ? <PodcastPictures key={at} c={c} n={at} act={act} /> : <Pictures c={c} s={s} n={at} act={act} />)}
            {c.versions.length > 1 && !atWork(c) && <Collapse summary={`Earlier versions (${c.versions.length})`}><ul className="space-y-1.5 text-[13.5px]">{[...(c.versions as R[])].reverse().map((w) => (
              <li key={w.n} className="flex items-center gap-2"><span className="min-w-0 flex-1">{w.why}{d.shared && w.by && <span className="text-muted"> · {w.by}</span>}</span>{w.n === c.shown ? <span className="text-muted">Shown now</span> : <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/version`, { n: w.n })} className={btn}><RotateCcw size={13} aria-hidden />Go back to this</button>}</li>
            ))}</ul></Collapse>}
          </div>
        </div>
      )}
    </article>
  )
}

export const count = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`

// Shashank, 2026-12-31: "There will be a lot of scrolling ... The button should name the guest ... If I click the button, it opens." So every guest is one closed
// button. It opens by itself only while something of theirs is being made, or when there is a question to answer.
function Guest({ name, about, live, open, onOpen, children }: { name: string; about: string; live: string; open: boolean; onOpen: (v: boolean) => void; children: ReactNode }) {
  useEffect(() => { if (live) onOpen(true) }, [live]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section className="mb-3" aria-label={name} data-testid="guest">
      <h3>
        <button type="button" aria-expanded={open} onClick={() => onOpen(!open)} className={`flex w-full items-center gap-3 rounded-2xl border bg-surface px-5 py-4 text-left hover:border-accent ${open ? 'border-accent' : 'border-line'}`}>
          <UserRound size={18} aria-hidden className="shrink-0 text-accent" />
          <span className="min-w-0 flex-1"><span className="block text-[17px] font-bold">{name}</span><span className="block text-[13px] text-muted">{about}</span></span>
          {live && <span className="flex shrink-0 items-center gap-1.5 text-[13px] font-semibold text-info-fg"><span aria-hidden className="h-2.5 w-2.5 rounded-full bg-wait pb-pulse" />{live}</span>}
          <ChevronDown size={20} aria-hidden className={`shrink-0 text-muted transition-transform ${open ? 'rotate-180' : ''}`} />
        </button>
      </h3>
      {open && <div className="mb-6 mt-3">{children}</div>}
    </section>
  )
}

const liveOf = (xs: R[]) => (xs.some(atWork) ? 'Working…' : xs.some((x) => x.status === 'asking') ? 'Needs an answer' : '')

type Opened = { is: (key: string) => boolean; set: (key: string, v: boolean) => void }

function Videos({ d, opened }: { d: R; opened: Opened }) {
  const by = new Map<string, R[]>()
  for (const s of d.sources as R[]) { const g = s.guest || d.unnamed; by.set(g, [...(by.get(g) || []), s]) }
  return <>{[...by].map(([g, videos]) => {
    const topics = videos.reduce((n, s) => n + (s.topics as R[]).filter((t) => !t.dropped).length, 0)
    return (
      <Guest key={g} name={g} about={`${count(videos.length, 'video')} · ${count(topics, 'topic')}`} live={liveOf(videos)} open={opened.is(`videos ${g}`)} onOpen={(v) => opened.set(`videos ${g}`, v)}>
        {videos.map((s) => <Video key={s.id} s={s} d={d} onNamed={(name) => opened.set(`videos ${name}`, true)} />)}
      </Guest>
    )
  })}</>
}

function Saved({ d, opened, children }: { d: R; opened: Opened; children?: ReactNode }) {
  const [open, setOpen] = useState('')
  const by = Object.fromEntries((d.sources as R[]).map((s) => [s.id, s]))
  const guests = d.guests as R[]
  if (!guests.length) return <Empty title="No carousels yet." next="Pick a topic above and press Make this carousel. Everything you make is kept here, by guest." />
  return <>{children}{guests.map((g) => (
    <Guest key={g.name} name={g.name} about={count(g.carousels.length, 'carousel')} live={liveOf(g.carousels)} open={opened.is(`saved ${g.name}`)} onOpen={(v) => opened.set(`saved ${g.name}`, v)}>
      <div className="grid gap-3">{(g.carousels as R[]).map((c) => <Carousel key={c.id} c={c} s={by[c.source] || {}} d={d} open={open === c.id} onOpen={(v) => setOpen(v ? c.id : '')} />)}</div>
    </Guest>
  ))}</>
}

// Shashank, 2026-12-31: "every month we post the best of the learnings we got ... So I think the preset thing should go in the main section". Everything else about compilations is on its own page.
function Compile({ d }: { d: R }) {
  return (
    <Card className="mb-5">
      <div className="flex flex-wrap items-center gap-3">
        <CalendarHeart size={22} aria-hidden className="shrink-0 text-accent" />
        <div className="min-w-[220px] flex-1"><p className="text-[15.5px] font-bold">Best learnings of the month</p><p className="text-[13px] text-muted">One carousel from all of the month's podcasts. You only add the links.</p></div>
        <Link to="/carousels/compilations?new=month" className={primary}><Sparkles size={15} aria-hidden />Make this month's</Link>
        <Link to="/carousels/compilations" className={btn}><Layers size={14} aria-hidden />{d.compiling ? 'Compilation carousels: working…' : 'Compilation carousels'}</Link>
      </div>
    </Card>
  )
}

export default function Carousels() {
  const [which, setWhich] = useState<Record<string, boolean>>({})
  const opened: Opened = { is: (k) => !!which[k], set: (k, v) => setWhich((w) => ({ ...w, [k]: v })) }
  const q = useQuery({ queryKey: KEY, queryFn: () => get<R>('/api/carousels'), refetchInterval: (x) => (x.state.data?.busy ? 2000 : false) })
  if (q.isLoading) return <Loading what="Reading the carousels" />
  if (q.error) return <ErrorBox error={q.error} what="the carousels" />
  const d = q.data as R
  const sources = d.sources as R[]
  return (
    <div>
      <PageHeader title="Carousel Engine" sub="Paste a link. You see every topic and the directions it could take, pick the ones you like, and get finished Instagram slides." />
      <div className="mb-4"><Link to="/carousels/learned" className={btn}><Brain size={14} aria-hidden />What it has learned</Link></div>
      <Setup />
      <Compile d={d} />
      <Add />
      {sources.length > 0 && <><H2>Videos and their topics</H2><Videos d={d} opened={opened} /></>}
      <H2>Saved carousels</H2>
      <Saved d={d} opened={opened}><p className="mb-3 text-[13px] text-muted">Also on this computer, one folder per guest: {d.saved}</p></Saved>
      <BringBack />
    </div>
  )
}
