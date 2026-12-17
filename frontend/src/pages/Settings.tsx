import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type R } from '../api'
import { Card, ErrorBox, H2, Loading, PageHeader } from '../ui'
import ReelPlaybook from '../ReelPlaybook'
import ConnectedTools from '../ConnectedTools'

const KIND_LABEL: Record<string, string> = {
  IM: 'Register the files (Input Manager)', TI: 'Build the transcript (Transcript Intelligence)', DISCOVERY: 'Find ideas, claims and quotes (discovery)',
  STATUS_WRITE: 'Status changes the console makes itself', CLAIM_SWEEP: 'Check segments for unregistered claims', VERIFY: 'Fact-check claims',
  DEVELOP: 'Develop reels, carousels, compilations and quotes', QC: 'Quality checks', REVISION: 'Revise after QC',
  MERGE: 'Merge a finished task when every check passes', PRODUCTION: 'Production pass 1 (the script still waits for you)',
}
const MODEL_LABEL: Record<string, string> = { '': 'Claude Code default', 'claude-opus-5-5': 'Opus 5.5', 'claude-sonnet-5-5': 'Sonnet 5.5', 'claude-haiku-5-5': 'Haiku 5.5', opus: 'Opus (latest)', sonnet: 'Sonnet (latest)', haiku: 'Haiku (latest)' }

export default function Settings() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['settings'], queryFn: () => fetch('/api/settings').then((r) => r.json()) })
  const [s, setS] = useState<R | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const tq = useQuery({ queryKey: ['transcription'], queryFn: () => fetch('/api/transcription').then((r) => r.json()) })
  const tx = tq.data as R | undefined
  const d = q.data as R | undefined
  useEffect(() => { if (d && !s) setS(JSON.parse(JSON.stringify(d.settings))) }, [d, s])
  const save = async (next?: R) => {
    setMsg(null)
    const res = await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next ?? s) })
    const out = await res.json()
    setMsg(res.ok ? { ok: true, text: 'Saved. Auto-run uses these from its next step.' } : { ok: false, text: out.detail })
    if (res.ok) { setS(out.settings); qc.invalidateQueries({ queryKey: ['settings'] }) }
  }
  return (
    <div>
      <PageHeader title="Settings" sub="How the engine runs. Kept on this computer only (not in the workspace, not in git)." />
      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} what="the settings" />}
      {d && s && (
        <div className="max-w-[820px] space-y-6">
          <ReelPlaybook />
          <section aria-label="Auto-run">
            <H2>Auto-run: which steps run by themselves</H2>
            <Card>
              <p className="mb-3 text-[13px] text-muted">Each switch saves as soon as you flip it. <strong>Off does not skip a step</strong>: the step still has to happen, and Podcast Brain waits for you to start it. When auto-run is started on an episode's Run page, it runs the next step only if its kind is switched on here. It never decides anything that is yours: transcript acceptance, the shortlist, flag reviews, quote picks, approvals, reading a production script, a 20-point score disagreement, validator errors or a failed proposal check.</p>
              <div className="divide-y divide-line">{(d.kinds as string[]).map((k) => (
                <label key={k} className="flex items-center justify-between gap-3 py-2 text-[13.5px]">
                  <span>{KIND_LABEL[k] ?? k}</span>
                  <input type="checkbox" role="switch" aria-label={KIND_LABEL[k] ?? k} checked={!!s.auto_run[k]} onChange={() => { const next = { ...s, auto_run: { ...s.auto_run, [k]: !s.auto_run[k] } }; setS(next); save(next) }} className="h-4 w-4" />
                </label>
              ))}</div>
              <label className="mt-3 flex items-center justify-between gap-3 border-t border-line pt-3 text-[13.5px]">
                <span>Resume by itself after your Claude plan's usage limit resets</span>
                <input type="checkbox" role="switch" aria-label="Resume after the plan limit resets" checked={!!s.auto_resume_after_limit} onChange={() => { const next = { ...s, auto_resume_after_limit: !s.auto_resume_after_limit }; setS(next); save(next) }} className="h-4 w-4" />
              </label>
              <label className="mt-3 flex items-center justify-between gap-3 border-t border-line pt-3 text-[13.5px]">
                <span>Fact-checking<span className="block text-[12.5px] text-muted">Off: nothing is fact-checked. Claims are used as said in the episode, and the quality check still makes sure captions and on-screen text match what was said.</span></span>
                <select aria-label="Fact-checking" value={s.fact_check || 'all'} className="rounded-lg border border-line bg-surface px-2 py-1"
                  onChange={(e) => { const next = { ...s, fact_check: e.target.value }; setS(next); save(next) }}>
                  <option value="off">Off</option>
                  <option value="not_guest">Only what the host says</option>
                  <option value="all">Everything</option>
                </select>
              </label>
            </Card>
          </section>
          <section aria-label="Models">
            <H2>Model for each component</H2>
            <Card>
              <p className="mb-3 text-[13px] text-muted">All of them use your Claude plan through Claude Code. Larger models use more of the plan's limit.</p>
              <div className="divide-y divide-line">{(d.components as string[]).map((c) => (
                <label key={c} className="flex items-center justify-between gap-3 py-2 text-[13.5px]">
                  <span>{c}</span>
                  <select aria-label={`Model for ${c}`} value={s.models[c] ?? ''} onChange={(e) => setS({ ...s, models: { ...s.models, [c]: e.target.value } })} className="rounded-lg border border-line bg-surface px-2 py-1.5 text-[13px]">
                    {(d.models as string[]).map((m) => <option key={m} value={m}>{MODEL_LABEL[m] ?? m}</option>)}
                  </select>
                </label>
              ))}</div>
            </Card>
          </section>
          <section aria-label="Caption look">
            <H2>Caption look for reels and compilations</H2>
            <Card>
              <p className="mb-3 text-[13px] text-muted">
                {d.captions_available
                  ? 'Podcast Brain puts these captions on every finished video by itself. Your choice is used from the next video it makes. Pick one to save it.'
                  : "This computer's FFmpeg can't draw captions, so videos keep the captions Claude adds in the cut. Ask Claude to fix it."}
                {d.captions_available && s.reel_style?.on && ' While "Edit reels the way the show does" is on (below), reels always get Our reels (two lines).'}
              </p>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-5" role="radiogroup" aria-label="Caption look">
                {((d.caption_looks as R[]) ?? []).map((l) => {
                  const on = (s.captions?.look ?? 'pop') === l.key
                  return (
                    <button key={l.key} type="button" role="radio" aria-checked={on} title={l.says}
                      onClick={() => { const next = { ...s, captions: { ...(s.captions ?? {}), look: l.key } }; setS(next); save(next) }}
                      className={`flex flex-col justify-start overflow-hidden rounded-xl border bg-surface p-0 text-left ${on ? 'border-accent ring-2 ring-accent' : 'border-line'}`}>
                      {d.captions_available && <img src={`/api/captions/sample/${l.key}?shape=reel`} alt={`${l.name} sample`} className="block aspect-[9/16] w-full object-cover" />}
                      <span className="block px-2 py-1.5 text-[13px] font-semibold">{l.name}{on ? ' (chosen)' : ''}</span>
                      <span className="block px-2 pb-2 text-[12px] text-muted">{l.says}</span>
                    </button>
                  )
                })}
              </div>
            </Card>
          </section>
          <ReelStyle s={s} d={d} save={(next) => { setS(next); save(next) }} refresh={() => qc.invalidateQueries({ queryKey: ['settings'] })} />
          <ConnectedTools />
          <section aria-label="Automatic transcription">
            <H2>Automatic transcription</H2>
            <Card>
              {tx && (tx.available
                ? <p className="mb-3 text-[13px] text-muted" title={`Engine: ${tx.engine} · Model: ${tx.model}`}>Ready. It runs on {tx.where}, offline, with no cost and none of your Claude plan. The first time, it downloads the speech model once ({tx.model_size}).</p>
                : <p role="status" className="mb-3 text-[13px] text-warn-fg">Not ready on this computer. {tx.reason}</p>)}
              <label className="flex items-center justify-between gap-3 text-[13.5px]">
                <span>For new episodes, write the transcript automatically from the video or audio (each episode's Sources page can change this)</span>
                <input type="checkbox" role="switch" aria-label="Transcribe by itself" checked={!!s.transcription.auto} onChange={() => setS({ ...s, transcription: { ...s.transcription, auto: !s.transcription.auto } })} className="h-4 w-4" />
              </label>
              <label className="mt-3 flex items-center justify-between gap-3 border-t border-line pt-3 text-[13.5px]">
                <span>Accuracy or speed</span>
                <select aria-label="Transcription accuracy" value={s.transcription.quality} onChange={(e) => setS({ ...s, transcription: { ...s.transcription, quality: e.target.value } })} className="rounded-lg border border-line bg-surface px-2 py-1.5 text-[13px]">
                  <option value="best" title="Whisper large-v3">Best accuracy (slower)</option>
                  <option value="fast" title="Whisper large-v3 turbo">Faster (a little less accurate)</option>
                </select>
              </label>
              <label className="mt-3 block border-t border-line pt-3 text-[13.5px]">
                <span>Names and words it should know</span>
                <textarea aria-label="Names and words it should know" rows={2} value={s.transcription.names} onChange={(e) => setS({ ...s, transcription: { ...s.transcription, names: e.target.value } })}
                  placeholder="For example: the host's and guests' names, your brand, words you often use" className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2 text-[13px]" />
                <span className="text-[12.5px] text-muted">Write them the way they should appear in the transcript. This helps it spell names right; it can't guarantee it.</span>
              </label>
            </Card>
          </section>
          <section aria-label="Cap">
            <H2>Usage cap</H2>
            <Card>
              <label className="flex items-center justify-between gap-3 text-[13.5px]">
                <span>Stop starting new tasks on an episode after this many tokens (0 means no cap)</span>
                <input type="number" min={0} step={100000} aria-label="Token cap per episode" value={s.token_cap_per_episode} onChange={(e) => setS({ ...s, token_cap_per_episode: Number(e.target.value) || 0 })} className="w-40 rounded-lg border border-line bg-surface px-2 py-1.5 text-right font-mono text-[13px]" />
              </label>
              <p className="mt-2 text-[12.5px] text-muted">Counts tokens read and written in every task of the episode. A full episode was about 13 million tokens read in the estimate; one real Input Manager task used about 107 thousand.</p>
            </Card>
          </section>
          <div className="flex items-center gap-3">
            <button onClick={() => save()} className="rounded-lg bg-accent-strong px-4 py-2 text-[13.5px] font-semibold text-on-accent">Save settings</button>
            {msg && <span role={msg.ok ? 'status' : 'alert'} className={`text-[13px] ${msg.ok ? 'text-ok-fg' : 'text-bad-fg'}`}>{msg.text}</span>}
          </div>
        </div>
      )}
    </div>
  )
}

function ReelStyle({ s, d, save, refresh }: { s: R; d: R; save: (next: R) => void; refresh: () => void }) {
  const rs = (s.reel_style ?? {}) as R
  const a = (d.reel_style_assets ?? {}) as R
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [draft, setDraft] = useState<R>({ handle: rs.handle ?? '', logo_text: rs.logo_text ?? '' })
  const set = (patch: R) => save({ ...s, reel_style: { ...rs, ...patch } })
  const upload = async (kind: string, f: File | undefined) => {
    if (!f) return
    setNote(null)
    const r = await fetch(`/api/reel-style/${kind}?name=${encodeURIComponent(f.name)}`, { method: 'POST', body: f })
    const out = await r.json()
    setNote(r.ok ? { ok: true, text: kind === 'logo' ? 'Logo added. The next reel ends with it.' : 'End-card sound added.' } : { ok: false, text: out.detail })
    if (r.ok) refresh()
  }
  const row = 'flex items-center justify-between gap-3 border-t border-line pt-3 mt-3 text-[13.5px]'
  return (
    <section aria-label="Reel editing style">
      <H2>Reel editing style</H2>
      <Card>
        <label className="flex items-center justify-between gap-3 text-[13.5px]">
          <span>Edit reels the way the show does
            <span className="block text-[12.5px] text-muted">The speaker fills the frame, a closer shot every few seconds, pauses tightened, a two-second opener with the hook title and the guest's name, captions in the show's two-line look, and an end card with your logo. Off: the whole wide picture over a blurred copy, as before.</span>
          </span>
          <input type="checkbox" role="switch" aria-label="Edit reels the way the show does" checked={!!rs.on} onChange={() => set({ on: !rs.on })} className="h-4 w-4" />
        </label>
        {rs.on && (<>
          <label className={row}>
            <span>Big words behind the speaker
              <span className="block text-[12.5px] text-muted">A few key words appear big and high in the frame, with the speaker's head in front of the lower part. In a close-up the word moves up, and if the head would still hide most of it, it goes in front. The important words are in the title colour. The captions stay as they are.{a.big_words_ready === false && ' This computer can\'t cut out the speaker yet, so reels are made without them.'}</span>
            </span>
            <input type="checkbox" role="switch" aria-label="Big words behind the speaker" checked={rs.big_words !== false} onChange={() => set({ big_words: rs.big_words === false })} className="h-4 w-4" />
          </label>
          <label className={row}>
            <span>Colour of the title's second line, the name tag and the big words</span>
            <input type="color" aria-label="Title colour" value={rs.accent ?? '#F5C518'} onChange={(e) => set({ accent: e.target.value })} className="h-8 w-14 rounded border border-line bg-surface" />
          </label>
          <label className={row}>
            <span>Where the host sits in the two-person shot</span>
            <select aria-label="Where the host sits" value={rs.host_side ?? 'left'} onChange={(e) => set({ host_side: e.target.value })} className="rounded-lg border border-line bg-surface px-2 py-1.5 text-[13px]">
              <option value="left">On the left</option>
              <option value="right">On the right</option>
            </select>
          </label>
          <div className={row}>
            <span>End card logo
              <span className="block text-[12.5px] text-muted">{a.logo ? `Using ${a.logo}.` : `No logo yet, so the end card shows the letters "${rs.logo_text || 'HM'}". A PNG with a see-through background works best.`}</span>
            </span>
            <label className="cursor-pointer rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-semibold">
              {a.logo ? 'Replace logo' : 'Add logo'}
              <input type="file" accept=".png,.jpg,.jpeg,.webp" className="sr-only" aria-label="Add logo" onChange={(e) => upload('logo', e.target.files?.[0])} />
            </label>
          </div>
          <div className={row}>
            <span>End card sound
              <span className="block text-[12.5px] text-muted">{a.end_sound ? `Using ${a.end_sound}.` : 'None yet: the music fades out under the end card.'}</span>
            </span>
            <label className="cursor-pointer rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-semibold">
              {a.end_sound ? 'Replace sound' : 'Add sound'}
              <input type="file" accept=".mp3,.wav,.m4a,.aac" className="sr-only" aria-label="Add end card sound" onChange={(e) => upload('end_sound', e.target.files?.[0])} />
            </label>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-3 border-t border-line pt-3 sm:grid-cols-2">
            <label className="text-[13.5px]">Handle on the end card
              <input aria-label="Handle on the end card" value={draft.handle} onChange={(e) => setDraft({ ...draft, handle: e.target.value })} onBlur={() => set({ handle: draft.handle })}
                className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px]" />
            </label>
            <label className="text-[13.5px]">Letters shown when there's no logo
              <input aria-label="Letters shown when there's no logo" value={draft.logo_text} maxLength={6} onChange={(e) => setDraft({ ...draft, logo_text: e.target.value })} onBlur={() => set({ logo_text: draft.logo_text })}
                className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px]" />
            </label>
          </div>
          {!a.faces && <p role="status" className="mt-3 text-[12.5px] text-warn-fg">The face finder isn't installed on this computer yet, so reels are cropped to the middle of each shot. Restarting Podcast Brain installs it.</p>}
          {note && <p role={note.ok ? 'status' : 'alert'} className={`mt-3 text-[13px] ${note.ok ? 'text-ok-fg' : 'text-bad-fg'}`}>{note.text}</p>}
        </>)}
      </Card>
    </section>
  )
}
