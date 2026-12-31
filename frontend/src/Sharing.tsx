import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Download, RotateCcw, Users } from 'lucide-react'
import { get, post, type R } from './api'
import { Card, Collapse, H2 } from './ui'

// One shared Podcast Brain for the team's computers (backend app/shared.py). Shashank, 2026-12-31: "everything that [Sakshi] does, [Swaroop] does, or I do ...
// it appears in all three of us". Connecting is in Settings; what was deleted is on the Carousel Engine page; the others' finished thumbnails are on Clip covers.

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-[12.5px] font-semibold hover:border-accent disabled:opacity-50'
const primary = 'inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50'
const field = 'w-full rounded-lg border border-line bg-canvas px-2.5 py-2 text-[14px]'
const day = (at: string) => new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

/** How sharing stands. When something was taken in from the others, the open page reads its things again. */
function useShared() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['shared'], queryFn: () => get<R>('/api/shared'), refetchInterval: (x) => (x.state.data?.on ? 10_000 : false) })
  const at = q.data?.at as string | undefined
  useEffect(() => {
    if (!at) return
    void qc.invalidateQueries({ queryKey: ['carousels'] })
    void qc.invalidateQueries({ queryKey: ['clip-covers'] })
  }, [at, qc])
  return q
}

/** On every page (App.tsx): what the others did shows up by itself. */
export function SharingWatch() {
  useShared()
  return null
}

function useDo() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async (url: string, body?: unknown) => {
    setBusy(true)
    setErr('')
    try {
      qc.setQueryData(['shared'], await post<R>(url, body))
      void qc.invalidateQueries({ queryKey: ['carousels'] })
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return { busy, err, run }
}

const Problem = ({ text }: { text?: string }) => (text ? <p role="alert" className="mt-3 rounded-xl bg-bad-bg px-3 py-2 text-[14px] text-bad-fg">{text}</p> : null)

function Connect({ d, act }: { d: R; act: ReturnType<typeof useDo> }) {
  const [name, setName] = useState<string>(d.name)
  const [typed, setTyped] = useState('')
  const found = d.found as string[]
  const folder = typed || found[0] || d.folder
  return (
    <form onSubmit={(e) => { e.preventDefault(); void act.run('/api/shared/connect', { name, folder }) }}>
      <p className="text-[14px]">Connect this computer, and the carousels, what Podcast Brain has learned, the photos and the finished thumbnails are the same for the whole team. Your work on this computer is kept and joined with theirs.</p>
      <p className="mt-1.5 text-[13px] text-muted">Never shared: sign-ins, keys and the original videos. Episodes and reels stay on the computer they are made on.</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-[200px_minmax(0,1fr)]">
        <label className="text-[13px] font-semibold">Your name<input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} className={`${field} mt-1 font-normal`} /></label>
        {found.length ? (
          <div className="text-[13px]"><span className="font-semibold">Found in Google Drive</span><p className="mt-1 break-all rounded-lg bg-surface-2 px-2.5 py-2 text-[14px]">{folder}</p></div>
        ) : (
          <label className="text-[13px] font-semibold">The folder "{d.folder_name}" in Google Drive
            <input value={typed || d.folder} onChange={(e) => setTyped(e.target.value)} placeholder={`G:\\My Drive\\${d.folder_name}`} className={`${field} mt-1 font-normal`} />
          </label>
        )}
      </div>
      {!found.length && <p className="mt-2 text-[13px] text-muted">It isn't found on this computer yet. Open Google Drive for desktop and sign in with your office account. If the folder was shared with you, open it on drive.google.com and choose Organize, Add shortcut, My Drive. Then come back here.</p>}
      <Problem text={act.err} />
      <button type="submit" disabled={act.busy || !name.trim() || !folder} className={`${primary} mt-4`}><Users size={15} aria-hidden />{act.busy ? 'Connecting…' : 'Connect'}</button>
    </form>
  )
}

export function SharingSettings() {
  const { data: d } = useShared()
  const act = useDo()
  if (!d) return null
  const people = (d.people || []) as string[]
  return (
    <section aria-label="Share with the team">
      <H2>Share with the team</H2>
      <Card>
        {!d.on ? <Connect d={d} act={act} /> : <>
          <p className="flex items-center gap-2 text-[15px] font-semibold"><Users size={17} aria-hidden className="text-accent" />{people.length ? `Connected with ${people.join(' and ')}` : 'Connected. Nobody else is yet.'}</p>
          <p className="mt-1 text-[13.5px] text-muted">
            {d.problem ? '' : d.waiting ? `Google Drive is still bringing ${d.waiting} thing${d.waiting === 1 ? '' : 's'}. ` : d.at ? 'Everything is up to date. ' : 'Looking for the first time… '}
            You are {d.name} here. If two of you change the same carousel, both versions are kept.
          </p>
          <Problem text={d.problem || act.err} />
          <p className="mt-2 break-all text-[12.5px] text-muted">{d.folder}</p>
          <button type="button" disabled={act.busy} onClick={() => { if (window.confirm('Stop sharing on this computer? Everything stays here, but nothing new comes in or goes out until you connect again.')) void act.run('/api/shared/disconnect') }} className={`${btn} mt-3`}>Disconnect this computer</button>
        </>}
      </Card>
    </section>
  )
}

export function BringBack() {
  const { data: d } = useShared()
  const act = useDo()
  const some = (d?.deleted || []) as R[]
  if (!some.length) return null
  return (
    <div className="mt-6" data-testid="deleted">
      <Collapse summary={`Deleted in the last 30 days (${some.length})`}>
        <ul className="divide-y divide-line">{some.map((x) => (
          <li key={x.id} className="flex flex-wrap items-center gap-3 py-2">
            <span className="min-w-0 flex-1 text-[14px]">{x.title}<span className="block text-[12.5px] text-muted">{[x.what, x.guest, `deleted ${day(x.at)}`].filter(Boolean).join(' · ')}</span></span>
            <button type="button" disabled={act.busy} onClick={() => act.run('/api/shared/back', { kind: x.kind, id: x.id })} aria-label={`Bring back ${x.title}`} className={btn}><RotateCcw size={13} aria-hidden />Bring back</button>
          </li>
        ))}</ul>
      </Collapse>
      <Problem text={act.err} />
    </div>
  )
}

export function TeamThumbnails() {
  const { data: d } = useShared()
  const [all, setAll] = useState(false)
  const some = (d?.thumbnails || []) as R[]
  if (!some.length) return null
  const url = (x: R) => `/api/clip-covers/file?path=${encodeURIComponent(x.file)}`
  return (
    <Card className="mb-4" data-testid="team-thumbnails">
      <h3 className="font-display text-[16px] font-bold">Finished by the team ({some.length})</h3>
      <p className="mt-0.5 text-[13px] text-muted">To look at and download. Each can be changed on the computer it was made on, because the clip is there.</p>
      <ul className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">{(all ? some : some.slice(0, 8)).map((x) => (
        <li key={x.id} className="overflow-hidden rounded-xl border border-line">
          <img src={`${url(x)}&small=1`} alt={x.name} loading="lazy" className="h-32 w-full bg-black object-contain" />
          <div className="flex items-start justify-between gap-2 p-2">
            <p className="min-w-0 text-[12.5px]"><span className="block truncate font-semibold" title={x.name}>{x.name.replace(/\.jpg$/, '')}</span><span className="text-muted">{[x.made_by, x.guest, day(x.at)].filter(Boolean).join(' · ')}</span></p>
            <a href={url(x)} download={x.name} aria-label={`Download ${x.name}`} className={btn}><Download size={13} aria-hidden /></a>
          </div>
        </li>
      ))}</ul>
      {some.length > 8 && <button type="button" onClick={() => setAll(!all)} aria-expanded={all} className={`${btn} mt-3`}>{all ? 'Show fewer' : `Show all ${some.length}`}</button>}
    </Card>
  )
}
