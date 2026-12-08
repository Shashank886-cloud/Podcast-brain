import { useExpert } from '../mode'
import { useEffect, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Film, Image as ImageIcon, Music, Upload } from 'lucide-react'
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
  const groups = [['Source Media', 'Episode media'], ['Final Deliverables', 'Rendered outputs and frame grabs']] as const
  return (
    <div>
      <PageHeader eyebrow={expert ? <span><span className="font-mono">{ep}</span> › Media</span> : undefined} title={expert ? 'Media' : 'Media'}
        sub="Upload the episode's video or audio, and watch the media and the rendered outputs. An upload goes into Source Media; the Input Manager registers it as a source asset in its next task." />
      <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,0.9fr)] gap-6">
        <div>
          <H2>Player</H2>
          <Card>{playing ? <><div className="mb-2 font-mono text-[12.5px]">{playing.path}</div><Player key={playing.path} ep={ep} item={playing} /></> : <Empty title="No video or audio yet." next="Upload it on the right." />}</Card>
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
          {q.isLoading && <Loading />}
          {q.error && <ErrorBox error={q.error} what="the media" />}
          {groups.map(([folder, label]) => {
            const list = items.filter((i) => i.folder === folder)
            return (
              <div key={folder}>
                <H2>{label}</H2>
                {list.length === 0 ? <p className="text-[13px] text-muted">None.</p> : (
                  <div className="space-y-1.5">{list.map((i) => (
                    <button key={i.path} onClick={() => setSp({ play: i.path })} className={`flex w-full items-start gap-2 rounded-lg border px-3 py-2 text-left text-[13px] ${playing?.path === i.path ? 'border-accent bg-accent-soft' : 'border-line bg-surface hover:border-accent'}`}>
                      {i.kind === 'video' ? <Film size={15} className="mt-0.5 shrink-0" aria-hidden /> : i.kind === 'image' ? <ImageIcon size={15} className="mt-0.5 shrink-0" aria-hidden /> : <Music size={15} className="mt-0.5 shrink-0" aria-hidden />}
                      <span className="min-w-0 flex-1"><span className="block truncate font-mono text-[12px]">{i.path.replace(folder + '/', '')}</span>
                        <span className="text-[12px] text-muted">{fmtBytes(i.bytes)}{i.summary?.duration_seconds ? ` · ${Math.round(i.summary.duration_seconds)} s` : ''}{i.summary?.width ? ` · ${i.summary.width}×${i.summary.height}` : ''} · {i.registered ? <>registered as <IdChip id={i.asset_id} link={false} /></> : 'not registered yet'}</span></span>
                    </button>
                  ))}</div>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
