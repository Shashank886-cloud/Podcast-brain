import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Brain, Captions, Check, Download, HardDrive, Pencil, RefreshCw, RotateCcw, Scissors, Sparkles, Square, Trash2, UserRound, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { get, post, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'
import { atWork, btn, Choice, field, primary, Problem } from './Carousels'

// The Reels Cutter (backend app/reels_cutter.py). Shashank, 2027-01-01: a separate, fast section "just like we did for carousels, where we cut reels". A podcast in, its
// strongest moments with their text out; what the team picks is cut as raw vertical video, for a person to edit.

const KEY = ['reels-cutter']
const API = '/api/reels-cutter'
const clock = (s: number) => `${s >= 3600 ? `${Math.floor(s / 3600)}:` : ''}${String(Math.floor(s / 60) % 60).padStart(s >= 3600 ? 2 : 1, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const many = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`

function useAct() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async (url: string, body?: unknown) => {
    setBusy(true); setErr('')
    try { qc.setQueryData(KEY, await post<R>(API + url, body)); return true } catch (e) { setErr(e instanceof Error ? e.message : String(e)); return false } finally { setBusy(false) }
  }
  return { busy, err, run }
}

function Working({ x, lane, stopping }: { x: R; lane: 'read' | 'cut'; stopping: boolean }) {
  const act = useAct()
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="working">
      <div role="status" className="flex min-w-0 flex-1 items-center gap-2 rounded-xl bg-info-bg px-3 py-2 text-[14px] text-info-fg">
        <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full bg-wait pb-pulse" />{stopping ? 'Stopping… this can take a few seconds.' : x.message}
      </div>
      <button type="button" disabled={act.busy || stopping} onClick={() => act.run(`/stop/${lane}`)} className={btn}><Square size={12} aria-hidden />{lane === 'cut' ? 'Stop cutting' : 'Stop'}</button>
      <Problem text={act.err} />
    </div>
  )
}

function Add() {
  const act = useAct()
  const [from, setFrom] = useState('drive')
  const [size, setSize] = useState('clip')
  const [link, setLink] = useState('')
  const [episode, setEpisode] = useState('')
  const [guest, setGuest] = useState('')
  const [direction, setDirection] = useState('')
  const eps = useQuery({ queryKey: [...KEY, 'episodes'], queryFn: () => get<R[]>(`${API}/episodes`), enabled: from === 'episode' })
  const here = from === 'episode'
  return (
    <Card className="mb-6">
      <form onSubmit={async (e) => { e.preventDefault(); if (await act.run('/videos', here ? { episode, direction } : { link, size, guest, direction })) { setLink(''); setGuest(''); setDirection(''); setEpisode('') } }}>
        <div className="flex flex-wrap gap-3">
          <Choice label="Where the video is" value={from} onPick={setFrom} options={[['drive', 'Google Drive link'], ['episode', 'Already in Podcast Brain']]} />
          {!here && <Choice label="What it is" value={size} onPick={setSize} options={[['clip', 'Clip'], ['whole', 'Whole podcast']]} />}
        </div>
        {here ? (
          <div className="mt-3">
            {eps.isLoading ? <p className="text-[13.5px] text-muted">Looking at the episodes…</p> : eps.error ? <ErrorBox error={eps.error} what="the episodes" /> : eps.data?.length
              ? <label className="text-[12.5px] font-semibold">Episode<select value={episode} onChange={(e) => setEpisode(e.target.value)} className={`${field} mt-1 block w-full font-normal`}><option value="">Choose one</option>{eps.data.map((e) => <option key={e.id} value={e.id}>{e.guest}</option>)}</select></label>
              : <p className="text-[13.5px] text-muted">No episode here has both its video and a transcript with times. Use a Google Drive link.</p>}
          </div>
        ) : <>
          <label htmlFor="reel-link" className="sr-only">Google Drive link</label>
          <input id="reel-link" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://drive.google.com/file/d/…" className={`${field} mt-3 w-full`} />
        </>}
        <div className="mt-3 flex flex-wrap gap-3">
          {!here && <label className="min-w-[200px] flex-1 text-[12.5px] font-semibold">Guest's name<input value={guest} maxLength={60} onChange={(e) => setGuest(e.target.value)} className={`${field} mt-1 w-full font-normal`} /></label>}
          <label className="min-w-[260px] flex-[2] text-[12.5px] font-semibold">A direction, if you have one<input value={direction} maxLength={300} onChange={(e) => setDirection(e.target.value)} placeholder="Moments about money" className={`${field} mt-1 w-full font-normal`} /></label>
        </div>
        <button type="submit" disabled={act.busy || (here ? !episode : !link.trim())} className={`${primary} mt-4`}><Sparkles size={15} aria-hidden />Find moments</button>
        <Problem text={act.err} />
      </form>
    </Card>
  )
}

function CaptionSwitch({ label, on, disabled, onChange }: { label: string; on: boolean; disabled?: boolean; onChange: (on: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} disabled={disabled} onClick={() => onChange(!on)} className="flex items-center gap-2 text-[13.5px] font-semibold disabled:opacity-60">
      <span aria-hidden className={`relative h-5 w-9 shrink-0 rounded-full border transition-colors ${on ? 'border-accent bg-accent' : 'border-line bg-muted/40'}`}><span className={`absolute left-0.5 top-0.5 h-3.5 w-3.5 rounded-full bg-white shadow transition-transform ${on ? 'translate-x-4' : ''}`} /></span>
      <Captions size={14} aria-hidden />{label}
    </button>
  )
}

function CaptionLines({ m, act, onClose }: { m: R; act: ReturnType<typeof useAct>; onClose: () => void }) {
  const [lines, setLines] = useState<string[]>((m.cut.captions as R[]).map((c) => c.text))
  const over = (m.cut.screen || []) as R[]
  const [screen, setScreen] = useState<string[]>(over.map((c) => c.text))
  return (
    <form className="mt-2 rounded-xl border border-line p-3" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`/moments/${m.id}/captions`, { lines, screen })) onClose() }}>
      <ol className="grid max-h-80 gap-1 overflow-y-auto pr-1">{lines.map((t, i) => (
        <li key={i} className="flex items-center gap-2" title={m.cut.captions[i].other ? `Translated. Heard: ${m.cut.captions[i].heard}` : undefined}><span className="w-9 shrink-0 text-right text-[12px] text-muted">{clock(m.cut.captions[i].start)}</span>
          <input aria-label={`Caption ${i + 1}`} value={t} maxLength={200} onChange={(e) => setLines(lines.map((o, k) => (k === i ? e.target.value : o)))} className={`${field} min-w-0 flex-1 py-1`} /></li>
      ))}</ol>
      {over.length > 0 && <><p className="mt-3 text-[13px] text-muted">Short texts on the screen, where another language is spoken. Empty one to leave it out.</p>
        <ol className="mt-1 grid gap-1 pr-1">{screen.map((t, i) => (
          <li key={i} className="flex items-center gap-2"><span className="w-9 shrink-0 text-right text-[12px] text-muted">{clock(over[i].start)}</span>
            <input aria-label={`Text on the screen ${i + 1}`} value={t} maxLength={80} onChange={(e) => setScreen(screen.map((o, k) => (k === i ? e.target.value : o)))} className={`${field} min-w-0 flex-1 py-1`} /></li>
        ))}</ol></>}
      <div className="mt-2 flex gap-1.5"><button type="submit" disabled={act.busy} className={btn}><Check size={13} aria-hidden />Save captions</button><button type="button" onClick={onClose} className={btn}>Cancel</button></div>
    </form>
  )
}

function Made({ m, act }: { m: R; act: ReturnType<typeof useAct> }) {
  const [edit, setEdit] = useState(false)
  const c = m.cut as R
  const shown = !!m.captioned && c.drawn
  const busy = act.busy || atWork(m)
  const url = `${API}/moments/${m.id}/video`
  const q = shown ? '&captions=true' : ''
  return (
    <div data-testid="made">
      <video key={`${c.v}${shown}`} src={`${url}?v=${c.v}${q}`} controls muted playsInline preload="metadata" className="aspect-[9/16] w-full max-w-[300px] rounded-2xl bg-black" />
      <p className="mt-1.5 text-[12.5px] text-muted">{Math.round(c.seconds)} seconds. It starts without sound.</p>
      {(c.notes as string[]).map((n) => <p key={n} className="mt-1.5 rounded-xl bg-warn-bg px-3 py-2 text-[13px] text-warn-fg">{n}</p>)}
      {c.captions?.length > 0 && <div className="mt-2"><CaptionSwitch label="Captions on the video" on={!!m.captioned} disabled={busy} onChange={(on) => act.run(`/moments/${m.id}/captions`, { on })} /></div>}
      <div className="mt-2 flex flex-wrap gap-1.5">
        <a href={`${url}?download=true${q}`} className={primary}><Download size={15} aria-hidden />Download{shown ? ' with captions' : ' raw'}</a>
        {c.captions?.length > 0 && !edit && !atWork(m) && <button type="button" onClick={() => setEdit(true)} className={btn}><Pencil size={13} aria-hidden />Edit captions</button>}
        {c.captions?.length > 0 && <a href={`${API}/moments/${m.id}/captions`} className={btn} title="A subtitle file for your editing program"><Download size={13} aria-hidden />Captions file (.srt)</a>}
        {c.screen?.length > 0 && <a href={`${API}/moments/${m.id}/captions?screen=true`} className={btn} title="The short Hinglish texts, as a subtitle file"><Download size={13} aria-hidden />Hinglish texts (.srt)</a>}
      </div>
      {edit && <CaptionLines key={c.v} m={m} act={act} onClose={() => setEdit(false)} />}
    </div>
  )
}

function Moment({ m, s, d, picked, onPick }: { m: R; s: R; d: R; picked: boolean; onPick: (v: boolean) => void }) {
  const act = useAct()
  const [own, setOwn] = useState('')
  const url = `/moments/${m.id}`
  const guest = s.guest || 'the guest'
  const busy = act.busy || atWork(m)
  const turn = m.opens === 'host' ? 'guest' : 'host'
  const nudge = (edge: string, by: number, label: string) => <button type="button" disabled={busy} onClick={() => act.run(`${url}/nudge`, { edge, by })} className={btn}>{label}</button>
  return (
    <li className={`rounded-2xl border bg-surface p-4 ${picked ? 'border-accent' : 'border-line'}`} data-testid="moment">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[12.5px] font-semibold text-muted">{m.name} · {clock(m.parts[0].start)} · {Math.round(m.seconds)} seconds · {m.score}/10</p>
          <p className="mt-1 text-[20px] font-extrabold leading-tight" data-testid="hook">{m.hooks[0]?.text || m.takeaway}</p>
          {m.hooks[0]?.english && <p className="text-[13.5px] text-muted">{m.hooks[0].english}</p>}
        </div>
        <div className="flex gap-1.5">
          {!m.cut && !atWork(m) && <button type="button" aria-pressed={picked} onClick={() => onPick(!picked)} className={picked ? primary : btn}>{picked ? <><Check size={14} aria-hidden />Picked</> : 'Pick'}</button>}
          {!atWork(m) && !m.cut && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/drop`, {})} className={btn} title="It learns from this"><X size={13} aria-hidden />Not for us</button>}
        </div>
      </div>
      <div className={m.cut ? 'mt-3 grid gap-5 md:grid-cols-[300px_minmax(0,1fr)]' : 'mt-3'}>
        {m.cut && <Made m={m} act={act} />}
        <div className="grid content-start gap-2.5 text-[14px]">
          {m.brief && <p data-testid="brief"><span className="font-semibold">What it talks about:</span> {m.brief}</p>}
          <p><span className="font-semibold">Opens with {m.opens === 'host' ? d.host : guest}:</span> {m.opens_why}</p>
          <p><span className="font-semibold">What people take away:</span> {m.takeaway}</p>
          <p><span className="font-semibold">Ends on:</span> {m.ends_on}</p>
          {atWork(m) && <Working x={m} lane="cut" stopping={d.stopping.cut} />}
          {!atWork(m) && m.message && <p className={`text-[13.5px] ${m.trouble ? 'text-bad-fg' : 'text-muted'}`}>{m.message}</p>}
          {m.hooks.length > 1 && <Collapse summary={`More text for the start (${m.hooks.length - 1})`}><ul className="space-y-2">{(m.hooks as R[]).slice(1).map((h) => <li key={h.text}><p className="text-[12.5px] font-semibold text-muted">{h.angle}</p><p className="font-bold">{h.text}</p><p className="text-[13px] text-muted">{h.english}</p></li>)}</ul></Collapse>}
          <Collapse summary="What is said"><ul className="space-y-1.5 text-[13.5px]">{(m.said as R[]).map((x, i) => <li key={i}><span className="font-semibold">{x.who === 'host' ? d.host : guest}</span> <span className="text-muted">{clock(x.at)}</span><br />{x.text}</li>)}</ul></Collapse>
          <Collapse summary="Change the cut">
            <div className="grid gap-2.5">
              <div className="flex flex-wrap gap-1.5">
                <button type="button" disabled={busy} onClick={() => act.run(`${url}/change`, { direction: turn === 'host' ? `Open with ${d.host} asking or discussing, and let the guest carry the rest.` : `Open with the guest's most interesting line, then ${d.host} asks for more.` })} className={btn}><RefreshCw size={13} aria-hidden />Open with {turn === 'host' ? d.host : guest}</button>
                {nudge('start', -1, 'Start a little earlier')}{nudge('start', 1, 'Start a little later')}{nudge('end', -1, 'End a little earlier')}{nudge('end', 1, 'End a little later')}
                {m.undo && <button type="button" disabled={busy} onClick={() => act.run(`${url}/undo`)} className={btn}><RotateCcw size={13} aria-hidden />Undo the last change</button>}
              </div>
              <label className="inline-flex items-center gap-2 text-[13.5px]"><input type="checkbox" checked={!!m.reactions} disabled={busy} onChange={(e) => void act.run(`${url}/reactions`, { on: e.target.checked })} />Shots of {d.host} listening</label>
              <form className="flex gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`${url}/change`, { direction: own })) setOwn('') }}>
                <input aria-label="What should be different" value={own} maxLength={500} onChange={(e) => setOwn(e.target.value)} placeholder="Say what should be different: leave out the story about the car" className={`${field} min-w-0 flex-1 py-1.5`} />
                <button type="submit" disabled={busy || !own.trim()} className={btn}><Sparkles size={13} aria-hidden />Change it</button>
              </form>
            </div>
          </Collapse>
          <Problem text={act.err} />
        </div>
      </div>
    </li>
  )
}

function Video({ s, d }: { s: R; d: R }) {
  const act = useAct()
  const [captions, setCaptions] = useState(!!d.captions)
  const [picked, setPicked] = useState<string[]>([])
  const [more, setMore] = useState('')
  const [name, setName] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const url = `/videos/${s.id}`
  const ms = s.moments as R[]
  const live = ms.filter((m) => !m.dropped && !m.weak)
  const made = live.filter((m) => m.cut || atWork(m)), open = live.filter((m) => !m.cut && !atWork(m))
  const weak = ms.filter((m) => m.weak && !m.dropped), away = ms.filter((m) => m.dropped)
  const shown = all ? open : open.slice(0, 6)
  const chosen = picked.filter((id) => open.some((m) => m.id === id))
  const card = (m: R) => <Moment key={m.id} m={m} s={s} d={d} picked={chosen.includes(m.id)} onPick={(v) => setPicked(v ? [...picked, m.id] : picked.filter((x) => x !== m.id))} />
  const back = (some: R[]) => <ul className="space-y-1.5 text-[13.5px]">{some.map((m) => <li key={m.id}>{m.name}: {m.takeaway} <button type="button" disabled={act.busy} onClick={() => act.run(`/moments/${m.id}/drop`, { back: true })} className={`${btn} ml-1`}>Bring back</button></li>)}</ul>
  return (
    <Card className="mb-5">
      <div data-testid="video">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0"><h3 className="text-[16px] font-bold">{s.title || 'New video'}</h3>
            <p className="text-[12.5px] text-muted">{s.kind === 'episode' ? 'Episode' : s.size === 'clip' ? 'Clip' : 'Whole podcast'}{s.seconds ? ` · ${clock(s.seconds)}` : ''}</p></div>
          <div className="flex flex-wrap items-center gap-1.5">
            {name === null ? <button type="button" onClick={() => setName(s.guest || '')} className={btn}><UserRound size={13} aria-hidden />{s.guest || 'Add the guest’s name'}</button>
              : <form className="flex gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`${url}/guest`, { name })) setName(null) }}>
                <input autoFocus aria-label="Guest's name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} className={`${field} py-1`} /><button type="submit" disabled={act.busy || !name.trim()} className={btn}>Save</button></form>}
            {s.bytes > 0 && !atWork(s) && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/free`)} className={btn} title="Deletes the downloaded video on this computer. It is downloaded again when you cut something."><HardDrive size={13} aria-hidden />Free {(s.bytes / 1e9).toFixed(1)} GB</button>}
            {!atWork(s) && <button type="button" disabled={act.busy} onClick={() => { if (window.confirm('Take this podcast off the page? Reels that were cut stay in the Saved Reels folder.')) void act.run(`${url}/remove`) }} className={btn} aria-label={`Remove ${s.title || 'this video'}`}><Trash2 size={13} aria-hidden /></button>}
          </div>
        </div>
        <Problem text={act.err} />
        <div className="mt-3">{atWork(s) ? <Working x={s} lane="read" stopping={d.stopping.read} /> : <p className={`text-[13.5px] ${s.trouble ? 'text-bad-fg' : 'text-muted'}`}>{s.message}{(s.status === 'failed' || s.trouble) && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/again`)} className={`${btn} ml-2`}><RefreshCw size={13} aria-hidden />Try again</button>}</p>}</div>
        {made.length > 0 && <><p className="mb-2 mt-4 text-[14px] font-bold">Cut</p><ul className="grid gap-3">{made.map(card)}</ul></>}
        {open.length > 0 && <>
          <p className="mb-2 mt-4 text-[14px] font-bold">Moments, strongest first</p>
          <ul className="grid gap-3">{shown.map(card)}</ul>
          {open.length > 6 && <button type="button" onClick={() => setAll(!all)} className={`${btn} mt-3`}>{all ? 'Show fewer' : `Show all ${open.length} moments`}</button>}
          {chosen.length > 0 && <div className="sticky bottom-3 mt-3 flex w-fit flex-wrap items-center gap-4 rounded-2xl border border-line bg-surface p-3 shadow-lg"><CaptionSwitch label="Also make a copy with captions" on={captions} disabled={act.busy} onChange={setCaptions} /><button type="button" disabled={act.busy} onClick={async () => { if (await act.run('/cut', { moments: chosen, captions })) setPicked([]) }} className={`${primary} shadow-lg`}><Scissors size={15} aria-hidden />Cut {many(chosen.length, 'reel')}</button></div>}
        </>}
        {ms.length > 0 && !atWork(s) && <form className="mt-3 flex gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`${url}/more`, { direction: more })) setMore('') }}>
          <input aria-label="A direction for more moments" value={more} maxLength={400} onChange={(e) => setMore(e.target.value)} placeholder="More moments, for example: about his father" className={`${field} min-w-0 flex-1 py-1.5`} />
          <button type="submit" disabled={act.busy} className={btn}><Sparkles size={13} aria-hidden />Find more</button></form>}
        {weak.length > 0 && <div className="mt-3"><Collapse summary={`Weaker next to the others (${weak.length})`}>{back(weak)}</Collapse></div>}
        {away.length > 0 && <div className="mt-3"><Collapse summary={`Not for us (${away.length})`}>{back(away)}</Collapse></div>}
      </div>
    </Card>
  )
}

export default function ReelsCutter() {
  const q = useQuery({ queryKey: KEY, queryFn: () => get<R>(API), refetchInterval: (x) => (x.state.data?.busy ? 2000 : false) })
  if (q.isLoading) return <Loading what="Reading the reels" />
  if (q.error) return <ErrorBox error={q.error} what="the reels" />
  const d = q.data as R
  const sources = d.sources as R[]
  return (
    <div>
      <PageHeader title="Reels Cutter" sub="Add a podcast. You see its strongest moments with text for the start, pick the ones you like, and get them as raw vertical videos to edit." />
      <div className="mb-4"><Link to="/reels-cutter/learned" className={btn}><Brain size={14} aria-hidden />What it has learned</Link></div>
      <Add />
      {!d.knows_host && sources.length > 0 && <p className="mb-4 rounded-xl bg-warn-bg px-3 py-2 text-[13.5px] text-warn-fg">This computer doesn't know {d.host}'s face yet, so reels get no extra shots of {d.host} listening. Make one clip in Clip covers or the Carousel Engine first: it asks once which face it is.</p>}
      <H2>Podcasts</H2>
      {sources.length ? sources.map((s) => <Video key={s.id} s={s} d={d} />) : <Empty title="No podcasts yet." next="Paste a Google Drive link above and press Find moments." />}
      <p className="mt-4 text-[13px] text-muted">Every reel is also on this computer, with its text and captions beside it: {d.saved}</p>
    </div>
  )
}
