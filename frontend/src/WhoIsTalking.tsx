import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { post, put, usePeople, type R } from './api'
import { TranscriptAcceptAction } from './actionForms'

// Simple mode's transcript step: one plain question. The host is always the same person (from Settings);
// the editor types the guest's name and says which voice is the host, and one click accepts the transcript.
const primary = 'pb-press inline-flex min-h-11 items-center gap-1.5 rounded-xl bg-accent-strong px-4 text-[14px] font-semibold text-on-accent disabled:opacity-50'

export default function WhoIsTalking({ ep }: { ep: string }) {
  const qc = useQueryClient()
  const people = usePeople(ep)
  const [guest, setGuest] = useState('')
  const [hostId, setHostId] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const d = people.data
  const speakers = (d?.speakers as R[] | undefined) ?? []
  useEffect(() => {
    if (!d) return
    setGuest((g) => g || (d.guest as string) || '')
    setHostId((h) => h || (speakers.find((s) => s.claude_thinks === 'host')?.speaker_id as string) || '')
  }, [d]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null
  // Not the plain two-person case: keep the full form.
  if (speakers.length !== 2) return <TranscriptAcceptAction ep={ep} />
  const host = d.host as string
  const accept = async () => {
    setBusy(true); setMsg(null)
    try {
      await post(`/api/episodes/${ep}/transcript-acceptance/simple`, { guest, host_speaker_id: hostId })
      setMsg({ ok: true, text: `Done. ${host} and ${guest.trim()} are named, and Claude moves on to finding post ideas.` })
      await qc.invalidateQueries()
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) })
    } finally { setBusy(false) }
  }
  return (
    <div className="mt-3 w-full space-y-3 text-[14px]" data-testid="who-is-talking">
      <label className="block">
        <span className="font-semibold">Who is the guest on this episode?</span>
        <input aria-label="Guest's name" className="mt-1 block w-full max-w-sm rounded-xl border border-line bg-surface-2 px-3 py-2"
          value={guest} placeholder="Guest's full name" onChange={(e) => setGuest(e.target.value)} />
      </label>
      {!hostId ? (
        <div>
          <p className="font-semibold">Which voice is {host}?</p>
          <p className="text-[13px] text-muted">Podcast Brain couldn't tell for sure who asks the questions, so please pick. Here is one line from each voice.</p>
          {speakers.map((s) => (
            <div key={s.speaker_id} className="mt-2 rounded-xl border border-line p-3" data-testid="voice">
              <span className="text-muted">Asks {s.questions} questions in {s.parts} parts</span>
              {s.sample && <span className="mt-1 block italic text-muted">“{s.sample}”</span>}
              <button type="button" className="mt-2 text-[13.5px] text-accent-strong underline" onClick={() => setHostId(s.speaker_id)}>This is {host}</button>
            </div>
          ))}
        </div>
      ) : (
        <div>
          <p className="font-semibold">Is this right?</p>
          <p className="text-[13px] text-muted">{host} asks the questions; the guest answers. Here is one line from each voice with the name it will get.</p>
          {[...speakers].sort((a) => (a.speaker_id === hostId ? -1 : 1)).map((s) => (
            <div key={s.speaker_id} className="mt-2 rounded-xl border border-line p-3" data-testid="voice">
              <span className="font-semibold">{s.speaker_id === hostId ? host : (guest.trim() || 'The guest')}</span>
              <span className="text-muted"> · asks {s.questions} questions in {s.parts} parts</span>
              {s.sample && <span className="mt-1 block italic text-muted">“{s.sample}”</span>}
            </div>
          ))}
          <button type="button" className="mt-2 text-[13.5px] text-accent-strong underline"
            onClick={() => setHostId(speakers.find((s) => s.speaker_id !== hostId)?.speaker_id as string)}>
            Wrong way round? Swap the names
          </button>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button className={primary} disabled={busy || !guest.trim() || !hostId} onClick={accept}>
          {busy ? 'Saving…' : 'Names are right, accept the transcript'}
        </button>
        <a className="text-[13px] text-muted underline" href={`/ep/${ep}/transcript`} target="_blank" rel="noreferrer">Read the transcript first</a>
      </div>
      {msg && <p className={msg.ok ? 'text-go' : 'text-stop'}>{msg.text}</p>}
    </div>
  )
}

/** Always on the to-do page: the guest's name for this episode, so Claude uses it from the transcript step on. */
export function GuestName({ ep }: { ep: string }) {
  const qc = useQueryClient()
  const people = usePeople(ep)
  const [guest, setGuest] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (people.data) setGuest((people.data.guest as string) || '') }, [people.data])
  if (!people.data) return null
  const named = ((people.data.speakers as R[]) ?? []).filter((s) => s.identified)
  const swap = async () => {
    setMsg(null)
    try {
      await post(`/api/episodes/${ep}/speakers/swap`)
      await qc.invalidateQueries()
      setMsg({ ok: true, text: 'Swapped. The transcript now shows the right names.' })
    } catch (e) { setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }) }
  }
  const save = async () => {
    setMsg(null)
    try {
      await put(`/api/episodes/${ep}/people`, { guest })
      await qc.invalidateQueries({ queryKey: ['people', ep] })
      setMsg({ ok: true, text: 'Saved. Claude will use this name.' })
    } catch (e) { setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }) }
  }
  return (
    <section className="pb-rise rounded-2xl border border-line bg-surface px-5 py-4 text-[14px]" data-testid="guest-name">
      <h3 className="font-display text-[17px] font-bold">Who's on this episode</h3>
      <p className="mt-1 text-muted">Host: <span className="font-semibold text-ink">{people.data.host as string}</span> (every episode)</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input aria-label="Guest's name" className="w-full max-w-sm rounded-xl border border-line bg-surface-2 px-3 py-2"
          value={guest} placeholder="Guest's full name" onChange={(e) => setGuest(e.target.value)} />
        <button className={primary} onClick={save}>Save</button>
      </div>
      {named.length === 2 && (
        <div className="mt-3 space-y-2" data-testid="named-voices">
          <p className="font-semibold">Names in the transcript</p>
          {named.map((s) => (
            <div key={s.speaker_id} className="rounded-xl border border-line p-3">
              <span className="font-semibold">{s.label}</span>
              {s.sample && <span className="mt-1 block italic text-muted">“{s.sample}”</span>}
            </div>
          ))}
          <button type="button" className={primary} onClick={swap}>These are the wrong way round, swap them</button>
        </div>
      )}
      {msg && <p className={'mt-2 ' + (msg.ok ? 'text-go' : 'text-stop')}>{msg.text}</p>}
    </section>
  )
}

/** One button: the two named speakers are the wrong way round. */
export function SwapSpeakers({ ep }: { ep: string }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const swap = async () => {
    setBusy(true); setErr('')
    try { await post(`/api/episodes/${ep}/speakers/swap`); await qc.invalidateQueries() }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <>
      <button className={primary} disabled={busy} onClick={swap}>{busy ? 'Swapping…' : 'Swap the names'}</button>
      {err && <p className="text-stop">{err}</p>}
    </>
  )
}
