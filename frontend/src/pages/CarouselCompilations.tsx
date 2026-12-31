import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { ArrowLeft, Check, ChevronDown, Layers, Minus, Plus, RefreshCw, Search, Trash2, UserRound, Wand2, X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { get, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'
import { atWork, btn, Carousel, Choice, count, field, fileUrl, KEY, OwnPicture, primary, Problem, useAct, Working } from './Carousels'

// One carousel from several podcasts (backend app/carousels_compile.py). Shashank, 2026-12-31: "with the number of podcasts you give me spaces to put the links ... you pull the best learnings. I should be
// able to tell you what I want". Two people run it, so: links, one box, one choice of pictures; tick the moments; done.

/** The month people mean by "this month's best": in its first week it is still the one before. */
function month(): string {
  const d = new Date()
  if (d.getDate() <= 7) d.setDate(0)
  return d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
}

const PRESETS: { key: string; name: string; brief: () => string; look: string }[] = [
  { key: 'month', name: 'Best learnings of the month', brief: () => `The best learnings from our podcasts in ${month()}`, look: 'guest' },
  { key: 'topic', name: 'One topic, many guests', brief: () => 'What each of these guests says about money', look: 'guest' },
  { key: 'year', name: 'Best of the year', brief: () => `The best learning from each of our podcasts in ${new Date().getFullYear()}`, look: 'trio' },
]

function New({ most, onDone }: { most: number; onDone: () => void }) {
  const [asked] = useSearchParams()
  const first = PRESETS.find((p) => p.key === asked.get('new'))
  const act = useAct()
  const [rows, setRows] = useState(() => Array.from({ length: 4 }, () => ({ link: '', guest: '' })))
  const [brief, setBrief] = useState(first?.brief() || '')
  const [look, setLook] = useState(first?.look || 'guest')
  const put = (i: number, v: Partial<{ link: string; guest: string }>) => {
    const several = (v.link || '').split(/\s+/).filter(Boolean)       // a list of links pasted into one space fills the next ones
    if (several.length < 2) return setRows(rows.map((r, k) => (k === i ? { ...r, ...v } : r)))
    const free = [i, ...rows.flatMap((r, k) => (k !== i && !r.link ? [k] : [])), ...several.map((_, k) => rows.length + k)]
    const next = [...rows]
    several.slice(0, most).forEach((link, k) => { next[free[k]] = { link, guest: next[free[k]]?.guest || '' } })
    setRows(Array.from(next.slice(0, most), (r) => r || { link: '', guest: '' }))
  }
  const full = rows.filter((r) => r.link.trim())
  const folder = full.some((r) => r.link.includes('/folders/'))
  return (
    <Card className="mb-6">
      <form data-testid="new-compilation" onSubmit={async (e) => { e.preventDefault(); if (await act.run('/api/carousels/compilations', { links: full, brief, look })) { setRows(rows.map(() => ({ link: '', guest: '' }))); onDone() } }}>
        <h2 className="text-[17px] font-bold">{first?.key === 'month' ? 'Best learnings of the month' : 'New compilation'}</h2>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-[13.5px] font-semibold">How many podcasts?</span>
          <button type="button" aria-label="One podcast less" disabled={rows.length <= 2} onClick={() => setRows(rows.slice(0, -1))} className={btn}><Minus size={13} /></button>
          <output className="w-7 text-center text-[16px] font-bold">{rows.length}</output>
          <button type="button" aria-label="One podcast more" disabled={rows.length >= most} onClick={() => setRows([...rows, { link: '', guest: '' }])} className={btn}><Plus size={13} /></button>
        </div>
        <ol className="mt-3 grid gap-2">{rows.map((r, i) => (
          <li key={i} className="flex flex-wrap items-center gap-2">
            <span aria-hidden className="w-5 text-right text-[13px] font-semibold text-muted">{i + 1}</span>
            <input aria-label={`Link of podcast ${i + 1}`} value={r.link} onChange={(e) => put(i, { link: e.target.value })} placeholder="YouTube or Google Drive link" className={`${field} min-w-[240px] flex-[3]`} />
            <input aria-label={`Guest of podcast ${i + 1}`} value={r.guest} maxLength={60} onChange={(e) => put(i, { guest: e.target.value })} placeholder="Guest (optional)" className={`${field} min-w-[160px] flex-1`} />
          </li>
        ))}</ol>
        <p className="mt-1.5 pl-7 text-[12.5px] text-muted">A Google Drive folder counts as one link: every video in it is used.</p>
        <label className="mt-4 block text-[13.5px] font-semibold">What do you want?
          <textarea rows={2} value={brief} maxLength={600} onChange={(e) => setBrief(e.target.value)} placeholder="The top 5 learnings about money, for people in their 20s" className={`${field} mt-1 w-full font-normal`} /></label>
        <div className="mt-1.5 flex flex-wrap gap-1.5">{PRESETS.map((p) => <button key={p.key} type="button" onClick={() => { setBrief(p.brief()); setLook(p.look) }} className="rounded-full border border-line px-3 py-1 text-[13px] font-semibold hover:border-accent">{p.name}</button>)}</div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <span className="text-[13.5px] font-semibold">Pictures</span>
          <Choice label="Pictures" value={look} onPick={setLook} options={[['guest', 'Guest photos'], ['thumb', 'Episode thumbnails'], ['trio', 'Guest, Himeesh and thumbnail']]} />
          <span className="text-[13px] text-muted">{look === 'guest' ? 'Taken from the videos.' : look === 'trio' ? 'The guest on the left, Himeesh on the right, the thumbnail between them. For a Google Drive video you add the thumbnail yourself.' : 'From YouTube. For a Google Drive video you add the thumbnail yourself.'} You can change each one later.</span>
        </div>
        <button type="submit" disabled={act.busy || (full.length < 2 && !folder)} className={`${primary} mt-4`}><Search size={15} aria-hidden />Find the best moments</button>
        <Problem text={act.err} />
      </form>
    </Card>
  )
}

function Podcast({ k, p, busy }: { k: R; p: R; busy: boolean }) {
  const act = useAct()
  const [name, setName] = useState<string | null>(null)
  const url = `/api/carousels/compilations/${k.id}/podcasts/${p.id}`
  const pic = (p.pictures as R[]).find((q) => (k.look !== 'guest' ? q.kind === 'thumb' || q.kind === 'own' : q.kind === 'guest')) || (p.pictures as R[])[0]
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-xl border border-line px-3 py-2" data-testid="podcast">
      <span className="grid h-12 w-20 shrink-0 place-items-center overflow-hidden rounded-lg bg-none-bg text-muted">{pic ? <img src={fileUrl(pic.file, true)} alt="" className="h-full w-full object-cover" /> : <UserRound size={18} aria-hidden />}</span>
      <div className="min-w-[180px] flex-1">
        {name === null ? <p className="text-[14px] font-semibold">{p.guest || 'Guest not named yet'} {!busy && <button type="button" onClick={() => setName(p.guest)} className="ml-1 text-[12.5px] font-semibold text-accent underline underline-offset-2">Change the name</button>}</p>
          : <form className="flex gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`${url}/guest`, { name })) setName(null) }}>
            <input autoFocus aria-label="Guest's name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} className={`${field} min-w-0 py-1`} /><button type="submit" disabled={act.busy || !name.trim()} className={btn}>Save</button></form>}
        <p className="truncate text-[12.5px] text-muted">{p.title || (p.kind === 'youtube' ? `youtube.com/watch?v=${p.video}` : 'Google Drive video')}</p>
        {p.trouble && <p className="text-[13px] text-bad-fg">{p.trouble}</p>}
        <Problem text={act.err} />
      </div>
      {!busy && p.read && k.look !== 'guest' && <OwnPicture label={pic ? 'Another picture' : 'Add a picture'} busy={act.busy} onPick={(f) => f && act.run(`${url}/picture`, f)} />}
      {!busy && k.podcasts.length > 2 && <button type="button" disabled={act.busy} aria-label={`Leave out ${p.guest || p.title}`} onClick={() => act.run(`${url}/remove`)} className={btn}><X size={13} aria-hidden /></button>}
    </li>
  )
}

function Moments({ k, d }: { k: R; d: R }) {
  const act = useAct()
  const all = k.moments as R[]
  const ids = all.map((m) => m.id).join()
  const [on, setOn] = useState<string[]>([])
  const [brief, setBrief] = useState(k.brief as string)
  useEffect(() => { setOn(all.filter((m) => m.on).map((m) => m.id)); setBrief(k.brief) }, [ids]) // eslint-disable-line react-hooks/exhaustive-deps
  const by = Object.fromEntries((k.podcasts as R[]).map((p) => [p.id, p]))
  const other = (m: R) => (m.quote.who === 'host' ? 'guest' : 'host')
  const name = (m: R, who: string) => (who === 'host' ? d.host : by[m.sid]?.guest || 'the guest')
  const right = on.length >= d.fewest && on.length <= d.most
  return (
    <div className="mt-4">
      <p className="text-[14.5px] font-bold">Tick the moments for the carousel</p>
      {k.note && <p className="mt-1 text-[13px] text-muted">{k.note}</p>}
      <ul className="mt-2 grid gap-2">{all.map((m) => {
        const yes = on.includes(m.id)
        return (
          <li key={m.id}><label className={`flex cursor-pointer gap-3 rounded-xl border px-3 py-2.5 ${yes ? 'border-accent bg-accent/5' : 'border-line hover:border-accent'}`} data-testid="moment">
            <input type="checkbox" checked={yes} onChange={() => setOn(yes ? on.filter((i) => i !== m.id) : [...on, m.id])} className="mt-1 h-4 w-4 accent-[#5B53D6]" />
            <span className="min-w-0"><span className="block text-[15px] font-bold leading-snug">{m.learning}</span>
              <span className="block text-[13.5px]">“{m.quote.words}”</span>{m.quote.english && <span className="block text-[13px] text-muted">“{m.quote.english}”</span>}
              <span className="block text-[12.5px] text-muted">Said by {name(m, m.quote.who)} · {m.score}/10</span></span>
          </label>
            <button type="button" disabled={act.busy} onClick={() => act.run(`/api/carousels/compilations/${k.id}/moments/${m.id}/who`, { who: other(m) })} className="ml-10 mt-0.5 text-[12.5px] font-semibold text-accent underline underline-offset-2">{name(m, other(m))} said this</button></li>
        )
      })}</ul>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" disabled={act.busy || !right} onClick={() => act.run(`/api/carousels/compilations/${k.id}/make`, { moments: on })} className={primary}><Wand2 size={15} aria-hidden />Make the carousel</button>
        <span className={`text-[13px] ${right ? 'text-muted' : 'text-bad-fg'}`}>{on.length} ticked{right ? '' : `. Tick ${d.fewest} to ${d.most}.`}</span>
      </div>
      <form className="mt-3 flex flex-wrap gap-1.5" onSubmit={(e) => { e.preventDefault(); void act.run(`/api/carousels/compilations/${k.id}/again`, { brief }) }}>
        <input aria-label="What you want" value={brief} maxLength={600} onChange={(e) => setBrief(e.target.value)} className={`${field} min-w-[260px] flex-1 py-1.5`} />
        <button type="submit" disabled={act.busy} className={btn}><RefreshCw size={13} aria-hidden />Look for other moments</button>
      </form>
      <Problem text={act.err} />
    </div>
  )
}

function Compilation({ k, d, first }: { k: R; d: R; first: boolean }) {
  const act = useAct()
  const [show, setShow] = useState(first)
  const [open, setOpen] = useState('')
  const made = k.carousels as R[]
  const live = atWork(k) || made.some(atWork)
  useEffect(() => { if (live || k.status === 'asking') setShow(true) }, [live, k.status])
  const url = `/api/carousels/compilations/${k.id}`
  const some = (k.podcasts as R[]).some((p) => p.trouble)
  const pods = <ul className="grid gap-2">{(k.podcasts as R[]).map((p) => <Podcast key={p.id} k={k} p={p} busy={live} />)}</ul>
  return (
    <section className="mb-3" data-testid="compilation" aria-label={k.title || k.brief}>
      <h3><button type="button" aria-expanded={show} onClick={() => setShow(!show)} className={`flex w-full items-center gap-3 rounded-2xl border bg-surface px-5 py-4 text-left hover:border-accent ${show ? 'border-accent' : 'border-line'}`}>
        <Layers size={18} aria-hidden className="shrink-0 text-accent" />
        <span className="min-w-0 flex-1"><span className="block text-[17px] font-bold">{k.title || k.brief}</span><span className="block text-[13px] text-muted">{count(k.podcasts.length, 'podcast')} · {count(made.length, 'carousel')} · {k.look === 'thumb' ? 'episode thumbnails' : k.look === 'trio' ? 'guest, Himeesh and thumbnail' : 'guest photos'}</span></span>
        {live && <span className="flex shrink-0 items-center gap-1.5 text-[13px] font-semibold text-info-fg"><span aria-hidden className="h-2.5 w-2.5 rounded-full bg-wait pb-pulse" />Working…</span>}
        <ChevronDown size={20} aria-hidden className={`shrink-0 text-muted transition-transform ${show ? 'rotate-180' : ''}`} />
      </button></h3>
      {show && (
        <div className="mb-6 mt-3">
          {made.length > 0 && <div className="mb-4 grid gap-3">{made.map((c) => <Carousel key={c.id} c={c} s={{}} d={d} open={open === c.id} onOpen={(v) => setOpen(v ? c.id : '')} />)}</div>}
          <Card>
            {atWork(k) ? <><Working x={k} d={d} />{(k.podcasts as R[]).filter((p) => !p.read && p.message).slice(0, 1).map((p) => <p key={p.id} className="mt-1.5 text-[13px] text-muted">{p.guest || p.title || 'This podcast'}: {p.message}</p>)}</>
              : k.status === 'asking' ? (
                <div>
                  <p className="text-[14px] font-semibold">{k.message} Click on the face. It asks only once.</p>
                  <div className="mt-2 flex flex-wrap gap-3">
                    {(k.faces as string[]).map((f, i) => <button key={f} type="button" disabled={act.busy} onClick={() => act.run(`${url}/host`, { face: i })} aria-label={`Face ${i + 1}`} className="overflow-hidden rounded-2xl border-2 border-line hover:border-accent"><img src={fileUrl(f)} alt="" className="h-32 w-32 object-cover" /></button>)}
                    <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/host`, {})} className={btn}>{d.host} isn't in this video</button>
                  </div>
                </div>
              ) : <p className={`text-[13.5px] ${k.trouble ? 'text-bad-fg' : 'text-muted'}`}>{k.message}{(k.trouble || some || k.status === 'failed') && <button type="button" disabled={act.busy} onClick={() => act.run(`${url}/again`)} className={`${btn} ml-2`}><RefreshCw size={13} aria-hidden />Try again</button>}</p>}
            <Problem text={act.err} />
            <div className="mt-3">{k.moments.length > 0 && !some && !(k.look === 'thumb' && (k.podcasts as R[]).some((p) => !p.pictures.length)) ? <Collapse summary={<span className="inline-flex items-center gap-1.5"><Check size={14} aria-hidden />{count(k.podcasts.length, 'podcast')} read</span>}>{pods}</Collapse> : pods}</div>
            {!atWork(k) && k.moments.length > 0 && <Moments k={k} d={d} />}
            {!live && !made.length && <button type="button" disabled={act.busy} onClick={() => { if (window.confirm('Delete this compilation?')) void act.run(`/api/carousels/remove/${k.id}`) }} className={`${btn} mt-4`}><Trash2 size={13} aria-hidden />Delete this compilation</button>}
          </Card>
        </div>
      )}
    </section>
  )
}

export default function CarouselCompilations() {
  const [asked] = useSearchParams()
  const [adding, setAdding] = useState(asked.has('new'))
  const q = useQuery({ queryKey: [...KEY, 'compilations'], queryFn: () => get<R>('/api/carousels/compilations'), refetchInterval: (x) => (x.state.data?.busy ? 2000 : false) })
  if (q.isLoading) return <Loading what="Reading the compilations" />
  if (q.error) return <ErrorBox error={q.error} what="the compilation carousels" />
  const d = q.data as R
  const all = d.compilations as R[]
  return (
    <div>
      <PageHeader title="Compilation carousels" sub="One carousel from several podcasts. Add the links, say what you want, tick the moments you like, and get finished Instagram slides." />
      <div className="mb-4 flex flex-wrap gap-2"><Link to="/carousels" className={btn}><ArrowLeft size={14} aria-hidden />Carousel Engine</Link>
        {all.length > 0 && !adding && <button type="button" onClick={() => setAdding(true)} className={btn}><Plus size={14} aria-hidden />New compilation</button>}</div>
      {(adding || !all.length) && <New most={d.podcasts} onDone={() => setAdding(false)} />}
      {all.length > 0 ? <><H2>Made so far</H2><p className="mb-3 text-[13px] text-muted">Finished slides are also on this computer: {d.saved}</p>{all.map((k, i) => <Compilation key={k.id} k={k} d={d} first={i === 0} />)}</> : <Empty title="No compilations yet." next="Everything you make from several podcasts is kept here." />}
    </div>
  )
}
