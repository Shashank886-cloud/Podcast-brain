import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { CircleAlert } from 'lucide-react'
import { post, type R } from '../api'
import { Card, PageHeader } from '../ui'

export default function NewEpisode() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const [title, setTitle] = useState('')
  const [podcast, setPodcast] = useState('')
  const [pv, setPv] = useState<R | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const preview = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true)
    try { setPv(await post<R>('/api/new-episode/preview', { title, podcast })) } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  const confirm = async () => {
    setErr(null); setBusy(true)
    try {
      const r = await post<R>('/api/new-episode/confirm', { preview_id: pv!.preview_id })
      if (!r.ok) { setErr(r.message); return }
      await qc.invalidateQueries()
      nav(`/ep/${r.episode_id}/sources`)
    } catch (x) { setErr((x as Error).message); setPv(null) } finally { setBusy(false) }
  }
  return (
    <div className="max-w-[720px]">
      <PageHeader eyebrow="Episodes" title="Start a new episode" sub="Give it a working title. Next you add its video or audio and its transcript from Google Drive." />
      <Card>
        <form onSubmit={preview}>
          <label className="block text-[12.5px] font-semibold" htmlFor="ne-title">Working title</label>
          <input id="ne-title" value={title} onChange={(e) => { setTitle(e.target.value); setPv(null) }} className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-[14px]" />
          <label className="mt-3 block text-[12.5px] font-semibold" htmlFor="ne-podcast">Podcast name <span className="font-normal text-muted">(optional)</span></label>
          <input id="ne-podcast" value={podcast} onChange={(e) => { setPodcast(e.target.value); setPv(null) }} className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-[14px]" />
          {!pv && <button disabled={busy || !title.trim()} className="mt-4 rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40">Preview</button>}
        </form>
        {pv && (
          <div className="mt-5 border-t border-line pt-4" aria-label="Preview">
            <div className="font-display text-[15px] font-bold">{pv.summary}</div>
            <p className="mt-1 text-[13px] text-muted">Nothing has been written yet. Confirming will:</p>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-[13.5px]">{(pv.steps as string[]).map((s) => <li key={s}>{s}</li>)}</ol>
            <p className="mt-3 text-[12.5px] text-muted">{pv.note}</p>
            <div className="mt-4 flex gap-2">
              <button onClick={confirm} disabled={busy} className="rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-40">{busy ? 'Creating…' : `Create ${pv.episode_id}`}</button>
              <button onClick={() => setPv(null)} className="rounded-lg border border-line px-4 py-2 text-[13.5px]">Change</button>
            </div>
          </div>
        )}
        {err && <div role="alert" className="mt-3 flex gap-2 rounded-lg bg-bad-bg px-3 py-2 text-[13px] text-bad-fg"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />{err}</div>}
      </Card>
    </div>
  )
}
