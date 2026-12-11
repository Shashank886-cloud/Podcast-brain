import { useExpert } from '../mode'
import { useEffect, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { FileText, Film, FolderClosed, Image as ImageIcon, Music, Play, Upload } from 'lucide-react'
import { type R } from '../api'
import { Card, Empty, ErrorBox, H2, IdChip, Loading, PageHeader } from '../ui'
import { fmtBytes } from './Sources'

const src = (ep: string, path: string) => `/api/episodes/${ep}/media-file?path=${encodeURIComponent(path)}`

function Player({ ep, item }: { ep: string; item: R }) {
  const ref = useRef<HTMLVideoElement>(null)
  const [rate, setRate] = useState(1)
  useEffect(() => { if (ref.current) ref.current.playbackRate = rate }, [rate])
  const step = (s: number) => { if (ref.current) ref.current.currentTime = Math.max(0, ref.current.currentTime + s) }
  if (item.kind === 'image') return <img src={src(ep, item.path)} alt={item.name} className="max-h-[60vh] rounded-lg" />
  return (
    <div>
      {item.kind === 'audio'
        ? <audio controls src={src(ep, item.path)} className="w-full" ref={ref as unknown as React.RefObject<HTMLAudioElement>} />
        : <video controls ref={ref} src={src(ep, item.path)} className="max-h-[62vh] w-full rounded-lg bg-black" aria-label={`Player: ${item.name}`} />}
      <div className="mt-2 flex flex-wrap items-center gap-2 text-[12.5px]">
        <button onClick={() => step(-1 / 25)} className="rounded border border-line px-2 py-1" title="One frame back (25 fps)">◀ frame</button>
        <button onClick={() => step(1 / 25)} className="rounded border border-line px-2 py-1" title="One frame forward (25 fps)">frame ▶</button>
        <button onClick={() => step(-5)} className="rounded border border-line px-2 py-1">−5 s</button>
        <button onClick={() => step(5)} className="rounded border border-line px-2 py-1">+5 s</button>
        <label className="ml-2 flex items-center gap-1">Speed <select value={rate} onChange={(e) => setRate(Number(e.target.value))} className="rounded border border-line bg-surface px-1 py-0.5">{[0.5, 0.75, 1, 1.25, 1.5, 2].map((r) => <option key={r} value={r}>{r}×</option>)}</select></label>
      </div>
    </div>
  )
}

export default function Media() {
  const expert = useExpert()
  const { ep = '' } = useParams()
  const [sp, setSp] = useSearchParams()
  const q = useQuery({ queryKey: ['media', ep], queryFn: () => fetch(`/api/episodes/${ep}/media`).then((r) => r.json()) })
  const items = ((q.data as R | undefined)?.items ?? []) as R[]
  const playing = items.find((i) => i.path === sp.get('play')) ?? items.find((i) => i.kind === 'video' || i.kind === 'audio')
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState('VIDEO')
  const [busy, setBusy] = useState(false)
  const [pct, setPct] = useState(0)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const upload = () => {
    if (!file) return
    setBusy(true); setMsg(null); setPct(0)
    const x = new XMLHttpRequest()
    x.open('POST', `/api/episodes/${ep}/media?name=${encodeURIComponent(file.name)}&kind=${kind}`)
    x.upload.onprogress = (e) => { if (e.lengthComputable) setPct(Math.round((100 * e.loaded) / e.total)) }
    x.onload = () => {
      let d: R = {}
      try { d = JSON.parse(x.responseText) } catch { /* not JSON */ }
      setBusy(false)
      setMsg(x.status < 300 ? { ok: true, text: d.message ?? 'Uploaded.' } : { ok: false, text: d.detail ?? `Upload failed (${x.status}).` })
      q.refetch()
    }
    x.onerror = () => { setBusy(false); setMsg({ ok: false, text: 'The upload was cut off. Try again.' }) }
    x.send(file)
  }
  return (
    <div>
      <PageHeader eyebrow={expert ? <span><span className="font-mono">{ep}</span> › Media</span> : undefined} title="Media"
        sub={expert ? "Upload the episode's video or audio, and watch the media and the rendered outputs. An upload goes into Source Media; the Input Manager registers it as a source asset in its next task."
          : "Everything made for this episode, sorted by piece. Click any picture or video to see it large."} />
      <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,0.9fr)] gap-6">
        <div>
          <H2>{playing ? 'Now showing' : 'Player'}</H2>
          <Card>{playing ? <><div className="mb-2 text-[13.5px]" title={playing.path}>
            {expert ? <span className="font-mono text-[12.5px]">{playing.path}</span> : <><span className="font-semibold">{playing.group_title}</span> · {playing.style ? `${playing.style} look · ` : ''}{playing.label}</>}
          </div><Player key={playing.path} ep={ep} item={playing} /></> : <Empty title="No video or audio yet." next="Upload it on the right." />}</Card>
        </div>
        <div>
          <H2>Upload from this computer</H2>
          <Card className="space-y-3 text-[13.5px]" aria-label="Upload">
            <input type="file" aria-label="File to upload" accept="video/*,audio/*,.srt,.vtt,.txt,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <div className="flex gap-4">{[['VIDEO', 'Episode video'], ['AUDIO', 'Episode audio'], ['TRANSCRIPT', 'Transcript']].map(([k, l]) => (
              <label key={k} className="flex items-center gap-1.5"><input type="radio" checked={kind === k} onChange={() => setKind(k)} />{l}</label>))}</div>
            <button onClick={upload} disabled={!file || busy} className="inline-flex items-center gap-2 rounded-lg bg-accent-strong px-4 py-2 font-semibold text-on-accent disabled:opacity-40"><Upload size={16} aria-hidden /> {busy ? `Uploading… ${pct}%` : 'Upload and check'}</button>
            {msg && <p role={msg.ok ? 'status' : 'alert'} className={msg.ok ? 'text-ok-fg' : 'text-bad-fg'}>{msg.text}</p>}
            <p className="text-[12px] text-muted">The console checks the file with ffprobe and keeps its fingerprint. It does not send media anywhere.</p>
          </Card>
        </div>
      </div>
      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} what="the media" />}
      <Library ep={ep} items={items} playing={playing?.path} expert={expert} onPick={(i) => { setSp({ play: i.path }); window.scrollTo({ top: 0, behavior: 'smooth' }) }} />
    </div>
  )
}

const SECTIONS: [string, string, string][] = [
  ['recording', 'Episode recording', 'The video, audio and subtitles the episode was made from.'],
  ['reels', 'Reels', 'Short vertical videos, one card per reel.'],
  ['compilations', 'Compilations', 'Longer cuts that join several moments.'],
  ['carousels', 'Carousels', 'Slide images, in each look.'],
  ['quotes', 'Quote cards', 'Single images with a line from the episode.'],
  ['other', 'Other finished files', 'Files that don\'t belong to one piece.'],
]
const ASPECT: Record<string, string> = { recording: '16 / 9', reels: '9 / 16', compilations: '16 / 9', carousels: '4 / 5', quotes: '4 / 5', other: '1 / 1', working: '16 / 9' }

type Pick = (i: R) => void
interface Group { key: string; title: string; items: R[] }

function groupsOf(list: R[]): Group[] {
  const m = new Map<string, Group>()
  for (const i of list) {
    const k = i.group ?? 'other'
    if (!m.has(k)) m.set(k, { key: k, title: i.group_title ?? 'Other', items: [] })
    m.get(k)!.items.push(i)
  }
  return [...m.values()].sort((a, b) => a.title.localeCompare(b.title, undefined, { numeric: true }))
}

function Library({ ep, items, playing, expert, onPick }: { ep: string; items: R[]; playing?: string; expert: boolean; onPick: Pick }) {
  const [showWork, setShowWork] = useState(false)
  if (!items.length) return null
  const working = items.filter((i) => i.section === 'working')
  return (
    <div aria-label="Media library">
      {SECTIONS.map(([key, title, hint]) => {
        const list = items.filter((i) => (i.section ?? 'other') === key)
        if (!list.length) return null
        const gs = groupsOf(list)
        return (
          <section key={key} aria-label={title}>
            <H2 right={<span className="text-[12.5px] text-muted">{hint}</span>}>{title} <span className="ml-1 text-[13px] font-medium text-muted">{key === 'recording' ? list.length : gs.length}</span></H2>
            <div className="space-y-4">{gs.map((g) => <GroupCard key={g.key} ep={ep} g={g} section={key} playing={playing} expert={expert} onPick={onPick} />)}</div>
          </section>
        )
      })}
      {working.length > 0 && (
        <section aria-label="Working files" className="mt-8">
          <button aria-expanded={showWork} onClick={() => setShowWork(!showWork)} className="flex w-full items-center gap-2 rounded-xl border border-dashed border-line bg-surface-2 px-4 py-3 text-left text-[13.5px]">
            <span aria-hidden className={`inline-block transition-transform ${showWork ? 'rotate-90' : ''}`}>›</span>
            <FolderClosed size={16} aria-hidden className="text-muted" />
            <span className="font-semibold">Working files</span><span className="text-muted">({working.length})</span>
            <span className="ml-auto text-[12.5px] text-muted">Frames and drafts Claude used while cutting. Kept for checking; you don't need them.</span>
          </button>
          {showWork && <div className="mt-3 space-y-4">{groupsOf(working).map((g) => <GroupCard key={g.key} ep={ep} g={g} section="working" playing={playing} expert={expert} onPick={onPick} small />)}</div>}
        </section>
      )}
    </div>
  )
}

function GroupCard({ ep, g, section, playing, expert, onPick, small }: { ep: string; g: Group; section: string; playing?: string; expert: boolean; onPick: Pick; small?: boolean }) {
  const styles = [...new Set(g.items.map((i) => i.style).filter(Boolean))] as string[]
  const rows: [string | null, R[]][] = styles.length ? styles.map((s) => [s, g.items.filter((i) => i.style === s)]) : [[null, g.items]]
  const videos = g.items.filter((i) => i.kind === 'video').sort((a, b) => (b.modified ?? 0) - (a.modified ?? 0))
  const newest = section !== 'working' && section !== 'recording' && videos.length > 1 ? videos[0].path : null
  return (
    <Card className="p-4" aria-label={g.title}>
      {section !== 'recording' && <h3 className="mb-3 font-display text-[15px] font-bold">{g.title}</h3>}
      <div className="space-y-3">{rows.map(([style, list]) => (
        <div key={style ?? 'all'}>
          {style && <div className="mb-1.5 text-[12.5px] font-semibold text-muted">{style} look</div>}
          <div className={`grid gap-3 ${small ? 'grid-cols-[repeat(auto-fill,minmax(120px,1fr))]' : section === 'reels' || section === 'carousels' || section === 'quotes' ? 'grid-cols-[repeat(auto-fill,minmax(130px,1fr))]' : 'grid-cols-[repeat(auto-fill,minmax(180px,1fr))]'}`}>
            {[...list].sort((a, b) => (a.kind === 'video' && b.kind === 'video' ? (b.modified ?? 0) - (a.modified ?? 0) : 0)).map((i) => (
              <Tile key={i.path} ep={ep} i={i} section={section} on={playing === i.path} expert={expert} onPick={onPick}
                badge={newest === null ? undefined : i.path === newest ? 'Newest' : i.kind === 'video' ? 'Earlier cut' : undefined} />
            ))}
          </div>
        </div>
      ))}</div>
    </Card>
  )
}

function Tile({ ep, i, section, on, expert, onPick, badge }: { ep: string; i: R; section: string; on: boolean; expert: boolean; onPick: Pick; badge?: string }) {
  const w = i.summary?.width, h = i.summary?.height
  const aspect = w && h && i.kind !== 'audio' ? `${w} / ${h}` : ASPECT[section] ?? '16 / 9'
  const meta = [i.summary?.duration_seconds ? fmtDur(i.summary.duration_seconds) : null, fmtBytes(i.bytes)].filter(Boolean).join(' · ')
  return (
    <button onClick={() => onPick(i)} title={i.path} aria-label={`${i.group_title ?? ''} ${i.style ? i.style + ' ' : ''}${i.label ?? i.name}`.trim()}
      className={`group flex flex-col overflow-hidden rounded-xl border text-left ${on ? 'border-accent ring-2 ring-accent' : 'border-line hover:border-accent'}`}>
      <div className="relative flex w-full items-center justify-center overflow-hidden bg-[#15151c]" style={{ aspectRatio: aspect, maxHeight: 300 }}>
        {i.kind === 'image' ? <img src={src(ep, i.path)} alt="" loading="lazy" className="h-full w-full object-contain" />
          : i.kind === 'video' ? <>
            <video src={`${src(ep, i.path)}#t=0.5`} preload="metadata" muted playsInline className="h-full w-full object-contain" aria-hidden />
            <span className="absolute inset-0 flex items-center justify-center"><span className="rounded-full bg-black/55 p-3 text-white group-hover:bg-accent-strong"><Play size={20} aria-hidden fill="currentColor" /></span></span>
          </>
          : i.kind === 'audio' ? <Music size={32} className="text-white/70" aria-hidden />
          : <FileText size={32} className="text-white/70" aria-hidden />}
        {badge && <span className={`absolute left-2 top-2 rounded-full px-2 py-0.5 text-[11px] font-semibold ${badge === 'Newest' ? 'bg-accent-strong text-on-accent' : 'bg-black/60 text-white'}`}>{badge}</span>}
      </div>
      <div className="w-full bg-surface px-2.5 py-2">
        <div className="flex items-center gap-1.5 text-[13px] font-semibold">
          {i.kind === 'video' ? <Film size={13} aria-hidden className="shrink-0 text-muted" /> : i.kind === 'image' ? <ImageIcon size={13} aria-hidden className="shrink-0 text-muted" /> : <Music size={13} aria-hidden className="shrink-0 text-muted" />}
          <span className="truncate">{i.label ?? i.name}</span>
        </div>
        <div className="truncate text-[11.5px] text-muted">{meta}{i.note ? ` · ${i.note}` : ''}</div>
        {expert && <div className="mt-0.5 truncate font-mono text-[11px] text-muted">{i.path.replace(i.folder + '/', '')}</div>}
        {expert && <div className="text-[11px] text-muted">{i.registered ? <>registered as <IdChip id={i.asset_id} link={false} /></> : 'not registered yet'}</div>}
      </div>
    </button>
  )
}

function fmtDur(s: number) {
  const t = Math.round(s)
  return t < 60 ? `${t} s` : `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`
}
