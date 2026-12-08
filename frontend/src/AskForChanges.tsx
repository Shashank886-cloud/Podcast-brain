import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { post } from './api'

/** "Ask for changes": the editor's own words go to the decision log, and the engine plans a revision with them. */
export default function AskForChanges({ ep, objectId, name, big }: { ep: string; objectId: string; name: string; big?: boolean }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const send = async () => {
    setBusy(true); setErr(null)
    try { await post(`/api/episodes/${ep}/change-requests`, { object_id: objectId, text }); setOpen(false); setText(''); await qc.invalidateQueries() }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const cls = big
    ? 'pb-press min-h-14 flex-1 rounded-2xl border border-line bg-surface px-5 text-[16px] font-bold'
    : 'pb-press min-h-10 rounded-xl border border-line bg-surface px-4 text-[13.5px] font-semibold'
  if (!open) return <button type="button" className={cls} onClick={() => setOpen(true)}>Ask for changes</button>
  return (
    <div className="pb-rise w-full basis-full space-y-2" data-testid="ask-for-changes">
      <label className="block text-[14px] font-semibold" htmlFor={`ask-${objectId}`}>What should change in {name.toLowerCase()}? Say it in your own words.</label>
      <textarea id={`ask-${objectId}`} rows={3} value={text} onChange={(e) => setText(e.target.value)} autoFocus
        placeholder="For example: start two seconds later, she is still mid-sentence"
        className="w-full rounded-xl border border-line bg-surface px-3 py-2.5 text-[16px] outline-none focus:border-accent-strong" />
      {err && <p role="alert" className="text-[13px] text-bad-fg">{err}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy || text.trim().length < 5} onClick={send}
          className="pb-press min-h-10 rounded-xl bg-ink px-4 text-[13.5px] font-semibold text-canvas disabled:opacity-50">{busy ? 'Sending…' : 'Send to Claude'}</button>
        <button type="button" onClick={() => setOpen(false)} className="min-h-10 px-3 text-[13.5px] text-muted">Cancel</button>
      </div>
      <p className="text-[12.5px] text-muted">Claude revises it on the next run, checks it again, and brings it back to your to-do list.</p>
    </div>
  )
}
