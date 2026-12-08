import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { RotateCcw, Trash2 } from 'lucide-react'
import { get, post, type R } from './api'

const useDeleted = () => useQuery({ queryKey: ['deleted-episodes'], queryFn: () => get<R[]>('/api/deleted-episodes') })

/** The trash button on an episode card. */
export function DeleteEpisodeButton({ name, onClick }: { name: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-label={`Delete ${name}`} title="Delete this episode"
      className="pb-press grid h-9 w-9 shrink-0 place-items-center rounded-lg text-muted ring-1 ring-line hover:text-bad-fg hover:ring-bad-fg">
      <Trash2 size={16} aria-hidden />
    </button>
  )
}

/** The plain confirm step under the card. */
export function DeleteConfirm({ ep, name, onCancel, onDone }: { ep: string; name: string; onCancel: () => void; onDone: (msg: string, ep: string) => void }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const go = async () => {
    setBusy(true); setErr(null)
    try {
      const r = await post<R>(`/api/episodes/${ep}/delete`)
      await qc.invalidateQueries()
      onDone(r.message, ep)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="pb-rise mt-4 space-y-2 rounded-xl bg-bad-bg px-4 py-3 text-bad-fg" role="alertdialog" aria-label={`Delete ${name}?`} data-testid="delete-confirm">
      <p className="text-[14.5px] font-semibold">Delete {name}?</p>
      <p className="text-[13.5px]">It disappears from the console and moves to Recently deleted, at the bottom of this page. You can restore it from there.</p>
      {err && <p role="alert" className="text-[13.5px] font-semibold">{err}</p>}
      <div className="flex gap-2">
        <button type="button" disabled={busy} onClick={go} className="pb-press min-h-10 rounded-xl bg-stop px-4 text-[13.5px] font-bold text-white disabled:opacity-50">{busy ? 'Deleting…' : 'Delete episode'}</button>
        <button type="button" onClick={onCancel} className="min-h-10 px-3 text-[13.5px] font-semibold">Cancel</button>
      </div>
    </div>
  )
}

/** "Deleted X. Undo" right after a delete. */
export function DeletedNotice({ msg, ep, onClose }: { msg: string; ep: string; onClose: () => void }) {
  const qc = useQueryClient()
  const undo = async () => { await post(`/api/deleted-episodes/${ep}/restore`); await qc.invalidateQueries(); onClose() }
  return (
    <div className="pb-pop mb-4 flex flex-wrap items-center gap-3 rounded-2xl bg-ink px-4 py-3 text-[14.5px] text-canvas" role="status" data-testid="deleted-notice">
      <span className="flex-1">{msg}</span>
      <button type="button" onClick={undo} className="inline-flex items-center gap-1.5 font-bold underline underline-offset-4"><RotateCcw size={15} aria-hidden />Undo</button>
      <button type="button" onClick={onClose} className="text-[13px] opacity-80">Dismiss</button>
    </div>
  )
}

function DeletedRow({ d }: { d: R }) {
  const qc = useQueryClient()
  const [sure, setSure] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const act = async (url: string, body?: unknown) => {
    setErr(null)
    try { await post(url, body); await qc.invalidateQueries() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-xl bg-surface px-4 py-3 ring-1 ring-line" data-testid="deleted-row">
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{d.name}</div>
        {d.deleted_at && <div className="text-[12.5px] text-muted">Deleted {new Date(d.deleted_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })}</div>}
        {err && <p role="alert" className="text-[13px] text-bad-fg">{err}</p>}
      </div>
      <button type="button" onClick={() => act(`/api/deleted-episodes/${d.episode_id}/restore`)} className="pb-press inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 text-[13.5px] font-semibold text-on-accent">
        <RotateCcw size={14} aria-hidden />Restore
      </button>
      {!sure
        ? <button type="button" onClick={() => setSure(true)} className="min-h-9 px-2 text-[13.5px] font-semibold text-bad-fg">Delete for good</button>
        : <span className="inline-flex items-center gap-2 text-[13.5px] text-bad-fg">This can’t be undone.
            <button type="button" onClick={() => act(`/api/deleted-episodes/${d.episode_id}/erase`, { confirm: d.episode_id })} className="pb-press min-h-9 rounded-lg bg-stop px-3 font-bold text-white">Yes, delete for good</button>
            <button type="button" onClick={() => setSure(false)} className="font-semibold text-ink">Keep it</button>
          </span>}
    </li>
  )
}

/** Recently deleted episodes, at the bottom of the home page. Hidden when there are none. */
export function RecentlyDeleted() {
  const q = useDeleted()
  if (!q.data?.length) return null
  return (
    <details className="mt-8" data-testid="recently-deleted">
      <summary className="cursor-pointer font-display text-[15px] font-bold text-muted">Recently deleted ({q.data.length})</summary>
      <ul className="mt-3 space-y-2">{q.data.map((d) => <DeletedRow key={d.episode_id} d={d} />)}</ul>
    </details>
  )
}
