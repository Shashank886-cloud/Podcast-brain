import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type R } from './api'
import { Card, H2 } from './ui'

/** The show's reel playbook: the editor's rules for which moments become reels and how they are cut.
 *  Claude reads it on every episode, with the editor's earlier reel decisions underneath. */
export default function ReelPlaybook() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['playbook'], queryFn: () => fetch('/api/playbook').then((r) => r.json()) })
  const d = q.data as R | undefined
  const [text, setText] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [showLearned, setShowLearned] = useState(false)
  useEffect(() => { if (d && text === null) setText(d.text) }, [d, text])
  const changed = d && text !== null && text !== d.text
  const done = async (res: Response, ok: string) => {
    const out = await res.json()
    setMsg(res.ok ? { ok: true, text: ok } : { ok: false, text: out.detail })
    if (res.ok) { setText(out.text); qc.setQueryData(['playbook'], out) }
  }
  const save = async () => done(await fetch('/api/playbook', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) }),
    'Saved. Claude follows it from the next idea search or reel plan.')
  const reset = async () => done(await fetch('/api/playbook/reset', { method: 'POST' }), 'Back to the starting version.')
  const learned = (d?.learned as R[] | undefined) ?? []
  return (
    <section aria-label="Reel playbook">
      <H2>Our reel playbook</H2>
      <Card>
        <p className="mb-3 text-[13px] text-muted">
          What kind of moments make our reels, which hooks we use, and how we cut them. Claude reads this every time it looks for reel ideas
          in an episode, plans a reel or checks one. Change anything you like in plain words.
          {d && (d.edited ? ` Your own version, saved ${String(d.saved_at).replace('T', ' at ')}.` : ' This is the starting version you approved.')}
        </p>
        {d && text !== null && (
          <textarea aria-label="Reel playbook" value={text} onChange={(e) => { setText(e.target.value); setMsg(null) }} rows={22}
            className="w-full rounded-lg border border-line bg-surface px-3 py-2 font-mono text-[12.5px] leading-relaxed" />
        )}
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button onClick={save} disabled={!changed} className="rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent disabled:opacity-50">Save playbook</button>
          {changed && <button onClick={() => { setText(d!.text); setMsg(null) }} className="rounded-lg border border-line px-3 py-2 text-[13px]">Undo my changes</button>}
          {d?.edited && !changed && <button onClick={reset} className="rounded-lg border border-line px-3 py-2 text-[13px]">Go back to the starting version</button>}
          {msg && <span role={msg.ok ? 'status' : 'alert'} className={`text-[13px] ${msg.ok ? 'text-ok-fg' : 'text-bad-fg'}`}>{msg.text}</span>}
        </div>
        <div className="mt-4 border-t border-line pt-3">
          <button onClick={() => setShowLearned(!showLearned)} aria-expanded={showLearned} className="text-[13px] font-semibold text-accent-strong">
            {showLearned ? 'Hide' : 'Show'} what Claude learns from your decisions ({learned.length})
          </button>
          {showLearned && (learned.length
            ? <ul className="mt-2 space-y-1 text-[13px]">{learned.slice(0, 30).map((x, i) => <li key={i}><span className="text-muted">{x.episode_name}:</span> {x.text}</li>)}</ul>
            : <p className="mt-2 text-[13px] text-muted">Nothing yet. Ideas you pick or turn down, reels you approve and changes you ask for show up here.</p>)}
          <p className="mt-2 text-[12.5px] text-muted">Claude reads the newest 30 of these with the playbook, so it picks up your taste as you work.</p>
        </div>
      </Card>
    </section>
  )
}
