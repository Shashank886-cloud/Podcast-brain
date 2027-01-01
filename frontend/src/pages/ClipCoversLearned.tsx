import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { ArrowLeft, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { get, post, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'

// What Podcast Brain learned from the team's choices on Clip covers (backend app/clip_covers_learning.py). Shashank, 2026-12-29: "there should
// be editable page if you retain anything wrong".

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-[12.5px] font-semibold hover:border-accent disabled:opacity-50'
const primary = 'inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50'
const field = 'rounded-lg border border-line bg-canvas px-2.5 py-1.5 text-[14px]'
type Send = (url: string, body?: unknown) => Promise<boolean>

function One({ p, d, send, busy, api }: { p: R; d: R; send: Send; busy: boolean; api: string }) {
  const [text, setText] = useState<string | null>(null)
  const url = `${api}/learned/${p.id}`
  return (
    <li className="rounded-xl border border-line p-3" data-testid="preference">
      {text !== null ? (
        <form className="flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); if (await send(url, { text })) setText(null) }}>
          <label className="sr-only" htmlFor={`p-${p.id}`}>Put it right</label>
          <input id={`p-${p.id}`} autoFocus value={text} maxLength={240} onChange={(e) => setText(e.target.value)} className={`${field} min-w-[240px] flex-1`} />
          <button type="submit" disabled={busy || !text.trim()} className={btn}>Save</button>
          <button type="button" onClick={() => setText(null)} className={btn}>Cancel</button>
        </form>
      ) : (
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0 flex-1">
            <p className={`text-[15px] font-semibold ${p.used ? '' : 'text-muted'}`}>{p.text}</p>
            <p className="mt-0.5 text-[12.5px] text-muted">
              {d.about[p.about]} · {p.by === 'team' ? 'Written by you' : `Seen in ${p.seen} choice${p.seen === 1 ? '' : 's'}`}
              {!p.used && (p.on === false ? ' · Switched off' : ` · Not used yet: it needs ${d.sure} choices, or switch it on`)}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <label className="mr-1 inline-flex cursor-pointer items-center gap-1.5 text-[12.5px] font-semibold">
              <input type="checkbox" role="switch" checked={!!p.used} disabled={busy} onChange={(e) => void send(url, { on: e.target.checked })} />Use it
            </label>
            <button type="button" disabled={busy} onClick={() => setText(p.text)} className={btn}><Pencil size={13} aria-hidden />Edit</button>
            <button type="button" disabled={busy} onClick={() => void send(url, { remove: true })} className={btn} title="It is never learned again"><Trash2 size={13} aria-hidden />Delete</button>
          </div>
        </div>
      )}
      {(p.because as string[]).length > 0 && <div className="mt-1.5"><Collapse summary="Why it thinks so">
        <ul className="list-disc space-y-1 pl-5 text-[13px] text-muted">{(p.because as string[]).map((x) => <li key={x}>{x}</li>)}</ul>
      </Collapse></div>}
    </li>
  )
}

// The Carousel Engine has the same page over what it learned itself (Shashank, 2026-12-30: "the learning section, same as the clip cover section").
const COVERS = { api: '/api/clip-covers', home: '/clip-covers', name: 'Clip covers', key: 'clip-covers', hint: 'Prefer questions that speak to the viewer',
  sub: 'It watches which texts, photos and thumbnails you choose, change and download, and uses what it learns for the next ones.', none: 'Keep choosing and changing thumbnails as you do now. After a few choices the first ones show up here.' }
const CAROUSELS: typeof COVERS = { api: '/api/carousels', home: '/carousels', name: 'Carousel Engine', key: 'carousels', hint: 'Prefer topics about daily habits',
  sub: 'It watches which topics and directions you pick, what you change and what you download, and uses what it learns for the next carousels.', none: 'Keep picking topics and changing carousels. After a few choices the first ones show up here.' }

const REELS: typeof COVERS = { api: '/api/reels-cutter', home: '/reels-cutter', name: 'Reels Cutter', key: 'reels-cutter', hint: 'Prefer moments with a number in them',
  sub: 'It watches which moments you pick, how you change a cut and what you download, and uses what it learns for the next podcast.', none: 'Keep picking moments and changing cuts. After a few choices the first ones show up here.' }

export default function ClipCoversLearned({ of = 'covers' }: { of?: 'covers' | 'carousels' | 'reels' }) {
  const at = { covers: COVERS, carousels: CAROUSELS, reels: REELS }[of]
  const qc = useQueryClient()
  const q = useQuery({ queryKey: [at.key, 'learned'], queryFn: () => get<R>(`${at.api}/learned`), refetchInterval: (x) => (x.state.data?.working ? 2500 : false) })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [text, setText] = useState('')
  const [about, setAbout] = useState('texts')
  const send: Send = async (url, body) => {
    setBusy(true); setErr('')
    try { qc.setQueryData([at.key, 'learned'], await post<R>(url, body)); return true } catch (e) { setErr(e instanceof Error ? e.message : String(e)); return false } finally { setBusy(false) }
  }
  if (q.isLoading) return <Loading what="Reading what was learned" />
  if (q.error) return <ErrorBox error={q.error} what="what was learned" />
  const d = q.data as R
  const list = d.preferences as R[]
  const choices = d.choices as R[]
  return (
    <div>
      <PageHeader eyebrow={<Link to={at.home} className="inline-flex items-center gap-1 hover:underline"><ArrowLeft size={13} aria-hidden />{at.name}</Link>} title="What Podcast Brain has learned"
        sub={`${at.sub} If something here is wrong, edit it, switch it off or delete it. What you delete is never learned again.`} />
      {err && <div role="alert" className="mb-4 rounded-xl bg-bad-bg px-3 py-2 text-[14px] text-bad-fg">{err}</div>}
      <Card>
        <form className="flex flex-wrap items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (await send(`${at.api}/learned`, { text, about })) setText('') }}>
          <div className="min-w-[260px] flex-1">
            <label htmlFor="teach" className="text-[14px] font-semibold">Tell it something yourself</label>
            <input id="teach" value={text} maxLength={240} onChange={(e) => setText(e.target.value)} placeholder={at.hint} className={`${field} mt-1 w-full`} />
          </div>
          <label className="text-[12.5px] font-semibold">About
            <select value={about} onChange={(e) => setAbout(e.target.value)} className={`${field} mt-1 block`}>{Object.entries(d.about as Record<string, string>).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </label>
          <button type="submit" disabled={busy || !text.trim()} className={primary}><Plus size={15} aria-hidden />Add</button>
        </form>
      </Card>
      <H2 right={<div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
        <span role="status">{d.working ? 'Learning from your latest choices…' : d.waiting ? `${d.waiting} new choice${d.waiting === 1 ? '' : 's'} not looked at yet` : 'Up to date'}</span>
        {d.waiting > 0 && !d.working && <button type="button" disabled={busy} onClick={() => void send(`${at.api}/learned/now`)} className={btn}><RefreshCw size={13} aria-hidden />Learn from them now</button>}
      </div>}>What it goes by</H2>
      {d.error && !d.working && <p className="mb-3 text-[13px] text-bad-fg">The last time it couldn't learn: {d.error}</p>}
      {list.length ? <ul className="grid gap-2">{list.map((p) => <One key={p.id} p={p} d={d} send={send} busy={busy} api={at.api} />)}</ul>
        : <Empty title="Nothing learned yet." next={at.none} />}
      {choices.length > 0 && <div className="mt-6"><Collapse summary={`Your latest choices (${choices.length})`}>
        <ul className="space-y-1.5 text-[13px]">{choices.map((x) => <li key={x.id}><span className="text-muted">{x.clip}: </span>{x.what}</li>)}</ul>
      </Collapse></div>}
    </div>
  )
}
