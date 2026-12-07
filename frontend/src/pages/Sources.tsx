import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CloudDownload, FileAudio, FileText, FileVideo, ShieldAlert } from 'lucide-react'
import { post, useImports, type R } from '../api'
import { Card, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'

export function fmtBytes(n?: number | null) {
  if (n == null) return '?'
  const u = ['bytes', 'KB', 'MB', 'GB']
  let i = 0, v = n
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++ }
  return `${i ? v.toFixed(1) : v} ${u[i]}`
}

function fmtDur(s?: number | null) {
  if (!s) return null
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.round(s % 60)
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`
}

const KINDS = [
  { key: 'VIDEO', label: 'Episode video', icon: FileVideo },
  { key: 'AUDIO', label: 'Episode audio', icon: FileAudio },
  { key: 'TRANSCRIPT', label: 'Transcript', icon: FileText },
]

/** "Add from Google Drive": paste a public link, pick the file type, watch it download and get checked. */
export function DriveImport({ ep }: { ep: string }) {
  const qc = useQueryClient()
  const [url, setUrl] = useState('')
  const [kind, setKind] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr(null)
    if (!kind) { setErr('Pick what the file is: episode video, episode audio or transcript.'); return }
    setBusy(true)
    try {
      await post(`/api/episodes/${ep}/imports`, { url, kind })
      setUrl('')
      qc.invalidateQueries({ queryKey: ['imports', ep] })
    } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  return (
    <Card>
      <form onSubmit={submit} aria-label="Add from Google Drive">
        <div className="mb-1 flex items-center gap-2 font-display text-[16px] font-bold"><CloudDownload size={18} aria-hidden /> Add from Google Drive</div>
        <p className="mb-4 text-[13px] text-muted">In Drive, set the file's sharing to “Anyone with the link”, copy the link and paste it here. Share the file itself, not its folder.</p>
        <label className="block text-[12.5px] font-semibold" htmlFor="drive-link">Google Drive link</label>
        <input id="drive-link" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://drive.google.com/file/d/…/view?usp=sharing"
          className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 font-mono text-[13px]" />
        <fieldset className="mt-3">
          <legend className="text-[12.5px] font-semibold">What is this file?</legend>
          <div className="mt-1 flex flex-wrap gap-2">
            {KINDS.map((k) => (
              <label key={k.key} className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-[13px] ${kind === k.key ? 'border-accent-strong bg-accent-soft' : 'border-line'}`}>
                <input type="radio" name="kind" value={k.key} checked={kind === k.key} onChange={() => setKind(k.key)} className="sr-only" />
                <k.icon size={15} aria-hidden /> {k.label}
              </label>
            ))}
          </div>
        </fieldset>
        {err && <div role="alert" className="mt-3 flex gap-2 rounded-lg bg-bad-bg px-3 py-2 text-[13px] text-bad-fg"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />{err}</div>}
        <button disabled={busy || !url.trim()} className="mt-4 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-white hover:opacity-90 disabled:opacity-40">
          {busy ? 'Starting…' : 'Import'}
        </button>
      </form>
    </Card>
  )
}

function Job({ j }: { j: R }) {
  const pct = j.total ? Math.min(100, Math.round((100 * j.bytes) / j.total)) : null
  const live = j.status === 'downloading' || j.status === 'checking'
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-3" data-testid={`import-${j.status}`}>
      <div className="flex items-center justify-between gap-3 text-[13px]">
        <span className="font-semibold">{KINDS.find((k) => k.key === j.kind)?.label}{j.result?.file_name ? `: ${j.result.file_name}` : ''}</span>
        <span className="text-muted">{j.status === 'done' ? 'Done' : j.status === 'failed' ? 'Stopped' : j.status === 'checking' ? 'Checking' : `${fmtBytes(j.bytes)}${j.total ? ` of ${fmtBytes(j.total)}` : ''}`}</span>
      </div>
      {live && (
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-none-bg" role="progressbar" aria-label="Download progress" aria-valuenow={pct ?? undefined} aria-valuemin={0} aria-valuemax={100}>
          <div className={`h-full bg-accent-strong transition-all ${pct == null ? 'w-1/3 animate-pulse' : ''}`} style={pct != null ? { width: `${pct}%` } : undefined} />
        </div>
      )}
      <div className={`mt-2 text-[13px] ${j.status === 'failed' ? 'text-bad-fg' : 'text-muted'}`} aria-live="polite">{j.message}</div>
      {j.status === 'done' && !j.result?.duplicate && (
        <div className="mt-2 flex gap-2 rounded-lg bg-warn-bg px-3 py-2 text-[12.5px] text-warn-fg"><ShieldAlert size={15} className="mt-0.5 shrink-0" aria-hidden />
          Anyone with the link can still open this file in Drive. If you want, switch it back to “Restricted” in Drive; the console keeps its own copy.</div>
      )}
    </div>
  )
}

export default function Sources() {
  const { ep = '' } = useParams()
  const q = useImports(ep)
  const jobs = ((q.data?.jobs || []) as R[]).slice().reverse()
  const files = (q.data?.files || []) as R[]
  return (
    <div>
      <PageHeader eyebrow={<span><span className="font-mono">{ep}</span> › Sources</span>} title="Sources"
        sub="The episode's video, audio and transcript files. Files stay on this computer; they are never sent to Claude." />
      {q.data && !q.data.has_transcript && (
        <div className="mb-5 flex gap-2 rounded-xl border border-warn-fg/30 bg-warn-bg px-4 py-3 text-[13.5px] text-warn-fg" role="status">
          <CircleAlert size={17} className="mt-0.5 shrink-0" aria-hidden />
          <div><b>Waiting for a transcript.</b> Video or audio alone can't start the episode, because the console doesn't transcribe. Add the transcript as a file, for example through a Google Drive link.</div>
        </div>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-6">
        <div>
          <DriveImport ep={ep} />
          {jobs.length > 0 && <div className="mt-4 space-y-2">{jobs.map((j) => <Job key={j.job_id} j={j} />)}</div>}
        </div>
        <div>
          <H2>Files in this episode</H2>
          {q.isLoading && <Loading />}
          {q.error && <ErrorBox error={q.error} what="the episode's files" />}
          {q.data && files.length === 0 && <Empty title="No files yet." next="Add the episode's video or audio, and its transcript, from Google Drive." />}
          <div className="space-y-2">
            {files.map((f) => {
              const t = f.import?.technical_metadata
              return (
                <Card key={f.folder + f.file_name} className="p-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0 truncate text-[14px] font-semibold" title={f.file_name}>{f.file_name}</div>
                    <div className="shrink-0 text-[12.5px] text-muted">{fmtBytes(f.size_bytes)}</div>
                  </div>
                  <div className="mt-1 text-[12.5px] text-muted">
                    {f.folder}
                    {t && <> · {[fmtDur(t.duration_seconds), t.width && `${t.width}×${t.height}`, t.frame_rate && `${t.frame_rate} fps`, t.video_codec, t.audio_codec].filter(Boolean).join(' · ')}</>}
                  </div>
                  {f.import ? (
                    <div className="mt-2 text-[12.5px]">
                      <div>Imported from Google Drive on {new Date(f.import.imported_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' })}</div>
                      <div className="font-mono text-[11.5px] text-muted" title="sha256 checksum">sha256 {f.import.sha256.slice(0, 16)}…</div>
                      <div className="mt-1 text-muted">Not registered in the dossier yet: the Input Manager task does that when the engine runs.</div>
                    </div>
                  ) : <div className="mt-2 text-[12.5px] text-muted">Added to the folder directly.</div>}
                </Card>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}
