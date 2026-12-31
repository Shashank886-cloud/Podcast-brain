import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Archive, Brain, Check, Download, FolderOpen, FolderSearch, ImagePlus, Pencil, RefreshCw, Shuffle, Sparkles, Square, Trash2, Upload, Wand2, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { get, post, type R } from '../api'
import { Card, Collapse, Empty, ErrorBox, H2, Loading, PageHeader } from '../ui'
import { TeamThumbnails } from '../Sharing'

// Reel covers and YouTube thumbnails for the show's clips (backend app/clip_covers.py). Shashank, 2026-12-15: give the
// bot a clip, it reads what is said, works out the mood, and makes covers with Himeesh's and the guest's real expressions to
// match, a few words that make people feel something and want to watch, and one look across the whole clips page. The YouTube thumbnail follows
// the designer's master prompt (2026-12-22): a finished cover is a design file, so every button here changes one thing only.

const useCovers = () => useQuery({
  queryKey: ['clip-covers'], queryFn: () => get<R>('/api/clip-covers'),
  refetchInterval: (q) => (q.state.data?.busy || q.state.data?.cutouts?.status === 'downloading' || q.state.data?.drive?.status === 'working' || q.state.data?.photo_drive?.status === 'working' ? 3000 : false),
})

const fileUrl = (rel: string, small = false) => `/api/clip-covers/file?path=${encodeURIComponent(rel)}${small ? '&small=1' : ''}`

function useAct() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const run = async (url: string, body?: unknown) => {
    setBusy(true); setErr(null)
    try { const got = await post<R>(url, body); await qc.invalidateQueries({ queryKey: ['clip-covers'] }); return got ?? {} } catch (e) { setErr(e instanceof Error ? e.message : String(e)); return null } finally { setBusy(false) }
  }
  /** Send one of the editor's own pictures: the file itself is the request's body. */
  const send = async (url: string, file: File) => {
    setBusy(true); setErr(null)
    try {
      const r = await fetch(`${url}${url.includes('?') ? '&' : '?'}name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file })
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail || 'The picture could not be added.')
      await qc.invalidateQueries({ queryKey: ['clip-covers'] }); return true
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); return false } finally { setBusy(false) }
  }
  return { busy, err, run, send }
}

/** Seconds as a person would say them. */
const timeLeft = (s: number) => {
  if (s < 45) return 'less than a minute left'
  if (s < 90) return 'about a minute left'
  return s < 3600 ? `about ${Math.round(s / 60)} minutes left` : `about ${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min left`
}

/** What is being done now and, when the bot can tell, how far the whole job is and how long is left. */
/** Stops the job that is running. Shashank, 2026-12-29: "stop whatever thimbnail bot is doing". */
function WorkingOn({ c, d }: { c: R; d: R }) {
  const act = useAct()
  return (
    <div data-testid="working-on">
      <Working text={d.stopping ? 'Stopping… this can take a few seconds.' : c.message} progress={d.stopping ? null : c.progress} />
      <button type="button" disabled={act.busy || d.stopping} onClick={() => act.run('/api/clip-covers/stop')} className={`${btn} mt-2`}><Square size={12} aria-hidden />Stop</button>
      <Problem text={act.err} />
    </div>
  )
}

function Working({ text, progress }: { text: string; progress?: R | null }) {
  const pct = progress ? Math.floor(100 * progress.share) : 0
  return (
    <div className="rounded-xl bg-info-bg px-3 py-2 text-[14px] text-info-fg">
      <div role="status" className="flex items-center gap-2"><span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full bg-wait pb-pulse" />{text}</div>
      {progress && (
        <div className="mb-1 mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          <div role="progressbar" aria-label="Making the covers" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-valuetext={`${pct}%, ${timeLeft(progress.left)}`}
            className="h-2 min-w-[140px] flex-1 overflow-hidden rounded-full bg-track">
            <div className="h-full rounded-full bg-accent-strong transition-[width] duration-1000" style={{ width: `${Math.max(1, pct)}%` }} />
          </div>
          <span className="text-[13px] font-semibold">{pct}% done, {timeLeft(progress.left)}</span>
        </div>
      )}
    </div>
  )
}

function Problem({ text }: { text?: string | null }) {
  return text ? <div role="alert" className="rounded-xl bg-bad-bg px-3 py-2 text-[14px] text-bad-fg">{text}</div> : null
}

/** Google Flow failed the last time a picture was asked of it: why, and what to do. Shashank only noticed by looking at the thumbnails (2026-12-29). */
function FlowTrouble({ d }: { d: R }) {
  const act = useAct()
  const bad = d.flow_trouble as R | null
  if (!bad) return null
  return (
    <div role="alert" className="mb-4 rounded-2xl border border-line bg-bad-bg px-4 py-3 text-[14px] text-bad-fg">
      <p className="font-semibold">Google Flow didn't make the last picture</p>
      <p className="mt-0.5">{bad.text}</p>
      <p className="mt-0.5">Until it works, thumbnails get free library photos, or no picture.</p>
      <button disabled={act.busy || d.busy} onClick={() => act.run('/api/tools/flow/test')} className={`${btn} mt-2.5`}><RefreshCw size={14} aria-hidden />{act.busy ? 'Checking Flow…' : 'I fixed it, check Flow again'}</button>
      <Problem text={act.err} />
    </div>
  )
}

/** Hand a finished file to the browser's downloads without leaving the page. */
const download = (url: string) => {
  const a = document.createElement('a')
  a.href = url
  a.download = ''
  document.body.appendChild(a)
  a.click()
  a.remove()
}

/** Bring one cover on the page into view, and light it up for a moment. */
const showCover = (cid: string, n: number) => window.setTimeout(() => {
  const el = document.getElementById(`cover-${cid}-${n}`)
  el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el?.animate([{ boxShadow: '0 0 0 5px #F0C02F' }, { boxShadow: '0 0 0 5px #F0C02F', offset: 0.7 }, { boxShadow: '0 0 0 5px transparent' }], { duration: 2600 })
}, 80)

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-[12.5px] font-semibold hover:border-accent disabled:opacity-50'

const MAKES_ORDER = ['reel', 'youtube', 'both']
const shows = (c: R, fmt: 'reel' | 'youtube') => (c.makes || 'both') === 'both' || c.makes === fmt

/** Reel cover / YouTube thumbnail / Both: what a clip's covers are for. Only that format is drawn and saved. */
function MakesToggle({ value, labels, disabled, onPick, label }: { value: string; labels: Record<string, string>; disabled?: boolean; onPick: (v: string) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-xl border border-line bg-canvas p-0.5">
      {MAKES_ORDER.map((k) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} disabled={disabled} onClick={() => value !== k && onPick(k)}
          className={`rounded-lg px-3 py-1.5 text-[12.5px] font-semibold disabled:opacity-50 ${value === k ? 'bg-accent text-white shadow-sm' : 'text-muted hover:text-ink'}`}>
          {labels?.[k] || k}
        </button>
      ))}
    </div>
  )
}
const primary = 'inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90 disabled:opacity-50'

/** What a cover is called, with a pencil to call it something else. Without a name of its own it goes by its headline. */
function Named({ id, name, shown, url, act }: { id: string; name: string; shown?: string; url: string; act: ReturnType<typeof useAct> }) {
  const [typing, setTyping] = useState(false)
  const [text, setText] = useState('')
  const field = useRef<HTMLInputElement>(null)
  useEffect(() => { if (typing) field.current?.select() }, [typing])      // the old name is marked, so typing replaces it
  if (typing) {
    return (
      <form className="flex items-center gap-1.5" onSubmit={async (e) => { e.preventDefault(); if (await act.run(url, { name: text })) setTyping(false) }}>
        <label className="sr-only" htmlFor={id}>Name of this thumbnail</label>
        <input id={id} ref={field} value={text} maxLength={60} disabled={act.busy} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Escape') setTyping(false) }} className="min-w-0 flex-1 rounded-lg border border-line bg-canvas px-2 py-1 text-[13.5px] font-semibold" />
        <button type="submit" disabled={act.busy} className={btn}>Save</button>
      </form>
    )
  }
  return (
    <div className="flex items-start gap-1">
      <span className="min-w-0 break-words text-[14px] font-semibold">{shown || name}</span>
      <button type="button" aria-label={`Rename ${name}`} title="Rename" onClick={() => { setText(name); setTyping(true) }} className="mt-0.5 shrink-0 rounded p-0.5 text-muted hover:text-ink"><Pencil size={13} aria-hidden /></button>
    </div>
  )
}

function Path({ p }: { p: string }) {
  return <code className="break-all rounded bg-surface-2 px-1.5 py-0.5 text-[12.5px]">{p}</code>
}

function Folders({ d }: { d: R }) {
  const act = useAct()
  const [inbox, setInbox] = useState<string>(d.inbox_custom ? d.inbox : '')
  const [brand, setBrand] = useState<string>(d.settings.brand || '')
  return (
    <Card>
      <h2 className="font-display text-[17px] font-bold">Folders</h2>
      <ul className="mt-2 space-y-2 text-[14px]">
        <li><span className="font-semibold">Clips go in:</span> <Path p={d.inbox} /></li>
        <li><span className="font-semibold">Photos of {d.host} and the guests:</span> you don't have to add any. The bot knows {d.host}'s face and takes its own stills of both from every clip. Your own photos look sharper and are used first: put them in <Path p={d.photos_folder} />, one folder per person, named after them. Photos of famous people a clip talks about go here too.</li>
        <li><span className="font-semibold">Finished covers are saved in:</span> <Path p={d.final_folder} /></li>
      </ul>
      {(d.people as R[]).length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-2 text-[13px]" aria-label="People with photos">
          {(d.people as R[]).map((p) => (
            <li key={p.name} className="rounded-full border border-line px-3 py-1">
              <span className="font-semibold">{p.name}</span>: {[p.photos || !p.stills ? `${p.photos} photo${p.photos === 1 ? '' : 's'}` : '', p.stills ? `${p.stills} still${p.stills === 1 ? '' : 's'} from clips` : ''].filter(Boolean).join(', ')}{p.photos + p.stills > p.tagged ? `, ${p.photos + p.stills - p.tagged} not looked at yet` : ''}
            </li>
          ))}
        </ul>
      )}
      <Collapse summary="Change the clips folder or the name on the covers">
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label htmlFor="inbox" className="text-[13px] font-semibold">Clips folder (for example a Google Drive folder synced to this Mac). Leave empty for the default.</label>
            <input id="inbox" value={inbox} onChange={(e) => setInbox(e.target.value)} placeholder="/Users/…/Google Drive/Clips"
              className="mt-1 w-full rounded-xl border border-line bg-canvas p-2 text-[13.5px]" />
          </div>
          <div>
            <label htmlFor="brand" className="text-[13px] font-semibold">Name at the top of every cover</label>
            <input id="brand" value={brand} onChange={(e) => setBrand(e.target.value)} maxLength={24}
              className="mt-1 w-full rounded-xl border border-line bg-canvas p-2 text-[13.5px]" />
          </div>
        </div>
        <button disabled={act.busy} onClick={() => act.run('/api/clip-covers/settings', { inbox, brand })} className={`${primary} mt-2`}>Save</button>
        <div className="mt-2"><Problem text={act.err} /></div>
      </Collapse>
    </Card>
  )
}

function Look({ d }: { d: R }) {
  const samples = useQuery({ queryKey: ['clip-covers-samples', (d.clips as R[]).filter((c) => !c.loaded).length], queryFn: () => get<R>('/api/clip-covers/samples') })
  const s = samples.data as R | undefined
  const pillars = d.pillars as Record<string, R>
  return (
    <Card>
      <h2 className="font-display text-[17px] font-bold">The look: Blueprint</h2>
      <p className="mt-1 text-[14px] text-muted">
        Taken from Himeesh's book The Manifestation Blueprint: black, the book's yellow and clean tall capitals, with "{d.settings.brand}" at the
        top and the yellow band on every reel cover. On reel covers, only the highlight box behind the main words changes colour, by what the clip is
        about. Claude picks the topic; you can change it on each clip. YouTube thumbnails have templates of their own instead: choose one under Clips, below.
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-4">
        {Object.entries(pillars).map(([key, p]) => (
          <div key={key} className="rounded-2xl border border-line p-3">
            {s?.[key] ? <img src={fileUrl(s[key])} alt={`${p.label} sample cover`} className="mb-2 w-full rounded-lg" /> : null}
            <div className="flex items-center gap-2 text-[14.5px] font-semibold"><span aria-hidden className="h-3 w-3 rounded-full" style={{ background: p.colour }} />{p.label}</div>
            <div className="mt-0.5 text-[13px] text-muted">{p.about}</div>
          </div>
        ))}
      </div>
      {!s || Object.keys(s).length === 0 ? <p className="mt-2 text-[13px] text-muted">Samples appear here once the first clip has covers.</p> : null}
    </Card>
  )
}

function Fonts({ d }: { d: R }) {
  // Shashank, 2026-12-15: "font options in the console which allows the user to choose them with an example of how
  // they would look". Each font is shown on the newest clip's first cover; the main words sit on a highlight box.
  const act = useAct()
  const qc = useQueryClient()
  const samples = useQuery({ queryKey: ['clip-covers-font-samples', (d.clips as R[]).filter((c) => !c.loaded).length], queryFn: () => get<R>('/api/clip-covers/font-samples') })
  const s = samples.data as R | undefined
  const faces = d.typefaces as Record<string, R>
  const current = d.settings.typeface as string
  const choose = async (key: string) => {
    if (await act.run('/api/clip-covers/settings', { typeface: key })) qc.invalidateQueries({ queryKey: ['clip-covers-samples'] })
  }
  return (
    <Card>
      <h2 className="font-display text-[17px] font-bold">Font for the cover words</h2>
      <p className="mt-1 text-[14px] text-muted">
        For the reel covers: the main words sit on a highlight box in the topic colour so they pop. Pick the font; every
        reel cover is drawn again in it. YouTube thumbnails always use the tall, narrow font, with the main word huge.
      </p>
      <div role="radiogroup" aria-label="Font for the cover words" className="mt-3 grid gap-3 md:grid-cols-3">
        {Object.entries(faces).map(([key, f]) => {
          const on = key === current
          return (
            <button key={key} role="radio" aria-checked={on} disabled={act.busy} onClick={() => !on && choose(key)}
              className={`rounded-2xl border-2 p-3 text-left disabled:opacity-60 ${on ? 'border-accent' : 'border-line hover:border-accent'}`}>
              {s?.[key] ? <img src={fileUrl(s[key])} alt={`A cover in ${f.label}`} className="mb-2 w-full rounded-lg" /> : null}
              <div className="flex items-center gap-2 text-[14.5px] font-semibold">
                {on ? <Check size={16} aria-hidden /> : null}{f.label}{on ? <span className="text-[12.5px] font-normal text-muted">(in use)</span> : null}
              </div>
              <div className="mt-0.5 text-[13px] text-muted">{f.about}</div>
            </button>
          )
        })}
      </div>
      {!s || Object.keys(s).length === 0 ? <p className="mt-2 text-[13px] text-muted">Examples appear here once the first clip has covers.</p> : null}
      {act.busy ? <div className="mt-2"><Working text="Drawing every cover again in the new font…" /></div> : null}
      <div className="mt-2"><Problem text={act.err} /></div>
    </Card>
  )
}

/** Which template new YouTube thumbnails get. Shashank, 2026-12-23: "in the menu where the user chooses the template before generation,
 *  there should be stand ins for the guest and himeesh, like crash testing dummies and "TEXT GOES HERE" for text and a random stock image". */
function Templates({ d }: { d: R }) {
  const act = useAct()
  // asked once per visit, so the stock picture doesn't change while someone is choosing
  const menu = useQuery({ queryKey: ['clip-covers-templates'], queryFn: () => get<R>('/api/clip-covers/templates'), staleTime: Infinity, refetchOnWindowFocus: false })
  const shown = menu.data as R | undefined
  const current = d.settings.template as string
  return (
    <div className="mb-4 rounded-2xl border border-line bg-surface p-4" data-testid="templates">
      <h3 className="text-[14.5px] font-semibold">Template for new YouTube thumbnails</h3>
      <p className="mt-0.5 text-[13px] text-muted">Choose one before you look at mockups. The dummies, the words and the pictures are only stand-ins. You can still pick another template for one clip, or change it on a finished thumbnail: its text stays the same.</p>
      <div role="radiogroup" aria-label="Template for new YouTube thumbnails" className="mt-3 grid gap-3 md:grid-cols-3">
        {Object.entries(d.templates as Record<string, R>).map(([key, t]) => {
          const on = key === current
          return (
            <button key={key} type="button" role="radio" aria-checked={on} disabled={act.busy} onClick={() => !on && act.run('/api/clip-covers/settings', { template: key })}
              className={`flex flex-col rounded-2xl border-2 p-2.5 text-left disabled:opacity-60 ${on ? 'border-accent bg-canvas' : 'border-line hover:border-accent'}`}>
              {shown?.[key] ? <img src={fileUrl(shown[key].sample)} alt={`The ${t.label} template with stand-ins`} className="aspect-video w-full rounded-lg bg-black" />
                : <div className="grid aspect-video w-full place-items-center rounded-lg bg-surface-2 text-[13px] text-muted">{menu.isLoading ? 'Drawing it…' : ''}</div>}
              <div className="mt-2 flex items-center gap-2 text-[14.5px] font-semibold">
                <span aria-hidden className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border-2 ${on ? 'border-accent bg-accent text-white' : 'border-line'}`}>{on && <Check size={12} strokeWidth={3} />}</span>
                {t.label}{on ? <span className="text-[12.5px] font-normal text-muted">(chosen)</span> : null}
              </div>
              <div className="mt-0.5 text-[13px] text-muted">{t.about}</div>
            </button>
          )
        })}
      </div>
      <div className="mt-2"><Problem text={act.err || (menu.error ? 'The pictures of the templates could not be drawn. Choosing one still works.' : null)} /></div>
    </div>
  )
}

/** The templates as a drop-down: for a clip's next covers, or to change one finished thumbnail. */
function TemplatePick({ d, value, label, disabled, onPick }: { d: R; value: string; label: string; disabled?: boolean; onPick: (v: string) => void }) {
  return (
    <label className="inline-flex items-center gap-1.5 text-[12.5px] text-muted">{label}
      <select value={value} disabled={disabled} onChange={(e) => onPick(e.target.value)} className="rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold text-ink disabled:opacity-60">
        {Object.entries(d.templates as Record<string, R>).map(([k, t]) => <option key={k} value={k}>{t.label}</option>)}
      </select>
    </label>
  )
}

function Cutouts({ d }: { d: R }) {
  const act = useAct()
  const c = d.cutouts as R
  if (c.status === 'on') return null
  return (
    <Card>
      <div className="flex items-start justify-between gap-6">
        <div>
          <h2 className="font-display text-[17px] font-bold">Cut people out of their photos</h2>
          <p className="mt-1 text-[14px] text-muted">
            The covers look best with people cut out of their background. This needs a free cut-out model ({c.size}), downloaded once
            from the rembg project and run on this Mac. Until then, photos are faded in softly. Photos that are already cut out (PNG with a
            see-through background) work without it.
          </p>
        </div>
        <button disabled={act.busy || c.status === 'downloading'} onClick={() => act.run('/api/clip-covers/cutouts')} className={`${primary} shrink-0`}>
          <Download size={15} aria-hidden />Download it ({c.size})
        </button>
      </div>
      <div className="mt-2">
        {c.status === 'downloading' ? <Working text={c.message} /> : c.status === 'failed' ? <Problem text={c.message} /> : null}
        <Problem text={act.err} />
      </div>
    </Card>
  )
}

const CHECKS: [string, string][] = [['leading', 'Leading'], ['alignment', 'Alignment'], ['contrast', 'Contrast'],
  ['hierarchy', 'Hierarchy'], ['tracking', 'Tracking'], ['spacing', 'Spacing'], ['faces', 'Faces'], ['pictures', 'Pictures'], ['mobile', 'Mobile test']]

/** The text checklist for both formats: a tick per check, with what was measured on hover and for screen readers. */
function TextChecks({ checks }: { checks: R }) {
  const fmts: [string, string][] = [['instagram', 'Instagram'], ['youtube', 'YouTube']]
  return (
    <ul className="mt-1.5 space-y-0.5 text-[12px]" aria-label="Text checks">
      {fmts.filter(([k]) => checks[k]).map(([k, label]) => (
        <li key={k} className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className="font-semibold text-muted">{label}:</span>
          {CHECKS.map(([key, name]) => {
            const r = checks[k][key] as R | undefined
            if (!r) return null
            return <span key={key} title={r.note} className={r.ok ? 'text-ok-fg' : 'font-semibold text-bad-fg'}>{r.ok ? '✓' : '✗'} {name}<span className="sr-only"> ({r.note})</span></span>
          })}
        </li>
      ))}
    </ul>
  )
}

/** What is wrong with the faces or the pictures of a thumbnail, in words: those two can't be told from a cross alone. */
function Wrong({ checks }: { checks: R }) {
  const said = ['faces', 'pictures'].map((k) => checks[k] as R | undefined).filter((r) => r && !r.ok) as R[]
  return said.length === 0 ? null : (
    <div className="mt-1.5 space-y-1 text-[12.5px] font-semibold text-bad-fg">
      {said.map((r) => <p key={r.note}>{`${r.note.charAt(0).toUpperCase()}${r.note.slice(1)}.`}</p>)}
    </div>
  )
}

/** What someone who knew nothing about the clip took the thumbnail for at first sight (backend: clip_covers_viewer.py). */
function FirstSight({ v }: { v: R }) {
  return (
    <div className={`mt-2 rounded-lg border px-2.5 py-2 text-[12.5px] ${v.got ? 'border-line' : 'border-bad-fg'}`}>
      <span className="font-semibold">A stranger’s first guess:</span> “{v.about}” <span className="text-muted">{v.sure} of 5 sure{v.got ? '' : ', and not what this is about'}.</span>
      {v.unclear && <div className="text-muted">Unclear to them: {v.unclear}</div>}
    </div>
  )
}

/** How many words a headline has, as the bot counts them: a name in quote marks (“3 Peg”) is one. */
const wordCount = (s: string) =>
  (s.trim().replace(/[“"]([^“”"]+)[”"]/g, (m, name: string) => (name.trim().split(/\s+/).length <= 4 ? ' name ' : m)).match(/\S+/g) || []).filter((w) => /\w/.test(w)).length

/** A button that opens the file chooser for one picture. */
function OwnPicture({ label, disabled, onFile }: { label: string; disabled?: boolean; onFile: (f: File) => void }) {
  return (
    <label className={`${btn} ${disabled ? 'pointer-events-none opacity-50' : 'cursor-pointer'} focus-within:border-accent`}>
      <Upload size={13} aria-hidden />{label}
      <input type="file" accept="image/jpeg,image/png,image/webp" disabled={disabled} className="sr-only"
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onFile(f) }} />
    </label>
  )
}

/** Every photo of the guest or Himeesh, to put exactly that one on the cover, or a new one from this computer. */
function Photos({ who, person, c, o, d, base, act }: { who: 'guest' | 'host'; person: string; c: R; o: R; d: R; base: string; act: ReturnType<typeof useAct> }) {
  const from = (p: R) => (!p.still ? 0 : p.clip === c.sha ? 1 : 2)
  const list = (((d.photos || {})[person] || []) as R[]).filter((p) => (from(p) < 2 || (c.guest && p.with === c.guest))).sort((a, b) => from(a) - from(b))
  const now = who === 'host' ? o.host_photo : o.guest_photo
  const groups = ([['Photos you gave', list.filter((p) => !p.still)], ['Taken from the clips', list.filter((p) => p.still)]] as [string, R[]][]).filter(([, x]) => x.length)
  return (
    <div className="mt-2 rounded-xl border border-line bg-canvas p-2">
      <div className="text-[12.5px] font-semibold">Choose the photo of {person}</div>
      <div className="mt-1.5 max-h-[340px] overflow-y-auto">
        {groups.map(([title, photos]) => (
          <div key={title} className="mb-2">
            <div className="mb-1 text-[12px] text-muted">{title} ({photos.length})</div>
            <ul className="grid grid-cols-3 gap-1.5">
              {photos.map((p) => (
                <li key={p.key}>
                  <button type="button" disabled={act.busy} aria-pressed={p.key === now} title={p.expression}
                    onClick={() => p.key !== now && act.run(`${base}/photo`, { who, key: p.key })}
                    className={`w-full rounded-lg border-2 p-0.5 disabled:opacity-60 ${p.key === now ? 'border-accent' : 'border-transparent hover:border-line'}`}>
                    <img src={fileUrl(p.file, true)} loading="lazy" alt={`${person}, ${p.expression || 'not looked at yet'}`} className="aspect-video w-full rounded object-cover" />
                    <span className="block truncate text-[11.5px] text-muted" title={p.bad || undefined}>{p.bad || `${p.expression || 'new photo'}${p.talking ? ', talking' : ''}`}</span>
                    {from(p) === 2 && <span className="block truncate text-[11px] text-muted">another clip</span>}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="mt-2"><OwnPicture label="Use my own photo" disabled={act.busy} onFile={(f) => act.send(`${base}/photo-file?who=${who}`, f)} /></div>
    </div>
  )
}

/** One of the pictures on the YouTube thumbnail: the left or right print, or the one behind them both. Changing it changes nothing else. */
function Support({ side, o, base, act }: { side: 'left' | 'right' | 'full'; o: R; base: string; act: ReturnType<typeof useAct> }) {
  const pic = o[side] as R | null
  const label = { left: 'Left picture', right: 'Right picture', full: 'Picture behind them' }[side]
  const shape = side === 'full' ? 'aspect-video' : 'aspect-[246/172]'
  const found = (o[`${side}_found`] || 0) as number
  return (
    <div className="min-w-0 flex-1 rounded-xl border border-line p-2">
      <div className="text-[12.5px] font-semibold">{label}</div>
      {pic ? <img src={fileUrl(pic.file, true)} alt={pic.show || label} className={`mt-1 ${shape} w-full rounded object-cover`} />
        : <div className={`mt-1 grid ${shape} w-full place-items-center rounded bg-surface-2 px-1 text-center text-[11.5px] text-muted`}>{o.wanted?.[side]?.show ? `None. Wanted: ${o.wanted[side].show}` : 'None'}</div>}
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {found > 0 && <button className={btn} disabled={act.busy} onClick={() => act.run(`${base}/support`, { side })}><Shuffle size={13} aria-hidden />{found > 1 || !pic ? 'Next' : 'Take off'}</button>}
        <OwnPicture label="Use my own" disabled={act.busy} onFile={(f) => act.send(`${base}/support-file?side=${side}`, f)} />
      </div>
    </div>
  )
}

/** New words in the direction the editor gives. Shashank, 2026-12-29: "it asks the user the direction they want to take the text ... and presents them with option of what we can use". */
function Direction({ c, o, d, base, act, onUsed }: { c: R; o: R; d: R; base: string; act: ReturnType<typeof useAct>; onUsed: () => void }) {
  const got = c.directed?.[o.n] as R | undefined
  const [text, setText] = useState<string>(got?.asked || '')
  const working = c.status === 'working'
  return (
    <div>
      <form onSubmit={(e) => { e.preventDefault(); void act.run(`${base}/direction`, { text }) }}>
        <label className="text-[12.5px] font-semibold" htmlFor={`dir-${c.id}-${o.n}`}>Which direction should the words take?</label>
        <textarea id={`dir-${c.id}-${o.n}`} value={text} rows={2} maxLength={600} onChange={(e) => setText(e.target.value)} placeholder="Use the word mindset here. Or: make it a question about their own life."
          className="mt-1 w-full rounded-lg border border-line bg-canvas p-1.5 text-[13.5px]" />
        <button type="submit" disabled={act.busy || d.busy || !text.trim()} className={`${got ? btn : primary} mt-1`}><Sparkles size={13} aria-hidden />{got ? 'Write others' : 'Write options'}</button>
        {d.busy && !working && <span className="ml-2 text-[12.5px] text-muted">Claude is working on another clip first.</span>}
      </form>
      {working && <div className="mt-2"><WorkingOn c={c} d={d} /></div>}
      {got && !working && <>
        <p className="mt-2.5 text-[12.5px] font-semibold">Pick one for “{got.asked}”</p>
        {got.cannot && <p className="mt-0.5 text-[12.5px] text-warn-fg">{got.cannot}</p>}
        <ul className="mt-1.5 space-y-1.5" data-testid="directed">
          {(got.texts as R[]).map((x) => {
            const on = x.hook === o.hook
            return (
              <li key={x.id}>
                <button type="button" disabled={act.busy || on} aria-pressed={on} onClick={async () => { if (await act.run(`${base}/direction/use`, { id: x.id })) onUsed() }}
                  className={`w-full rounded-lg border-2 px-2.5 py-2 text-left ${on ? 'border-accent' : 'border-line hover:border-accent'} disabled:opacity-70`}>
                  <span className="block break-words font-display text-[15.5px] font-bold leading-tight">{x.hook}</span>
                  {x.why && <span className="mt-0.5 block text-[12.5px] text-muted">{x.why}</span>}
                  {x.against && <span className="mt-0.5 block text-[12.5px] font-semibold text-warn-fg">Note: {x.against}</span>}
                </button>
              </li>
            )
          })}
        </ul>
        <p className="mt-1.5 text-[12px] text-muted">Only the words change. The photos, the pictures and the design stay.</p>
      </>}
    </div>
  )
}

function Option({ c, o, d }: { c: R; o: R; d: R }) {
  const act = useAct()
  const reel = shows(c, 'reel'), tube = shows(c, 'youtube')
  const template = tube ? (o.template as string) : ''
  const [open, setOpen] = useState<'' | 'words' | 'host' | 'guest'>('')
  const [hook, setHook] = useState<string>(o.hook)
  const [accent, setAccent] = useState<string>(o.accent || '')
  const [how, setHow] = useState<'type' | 'direct'>(c.directed?.[o.n] ? 'direct' : 'type')
  const n = wordCount(hook)
  const [saving, setSaving] = useState(false)
  const saved = !!o.is_saved
  const get4k = async () => {
    setSaving(true)
    try { if (saved || await act.run(`${base}/pick`)) download(`/api/clip-covers/${c.id}/download?n=${o.n}`) } finally { setSaving(false) }
  }
  const bd = { scene: [], famous: [], ...(c.backdrop || {}) } as R
  const base = `/api/clip-covers/${c.id}/${o.n}`
  const toggle = (k: 'words' | 'host' | 'guest') => setOpen(open === k ? '' : k)
  return (
    <div id={`cover-${c.id}-${o.n}`} className={`rounded-2xl border p-3 ${saved ? 'border-go ring-2 ring-go/30' : 'border-line'}`} data-testid={`cover-${c.number}-${o.n}`}>
      {tube && <>
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
          <div className="text-[12px] font-semibold uppercase tracking-wide text-muted">YouTube thumbnail</div>
          <TemplatePick d={d} label="Template" value={template} disabled={act.busy || c.status === 'working'} onPick={(v) => act.run(`${base}/template`, { template: v })} />
        </div>
        {o.youtube_draft ? <a href={fileUrl(o.youtube_draft)} target="_blank" rel="noreferrer"><img src={fileUrl(o.youtube_draft)} alt={`YouTube thumbnail ${o.n}: ${o.hook}`} className="mt-1 w-full rounded-lg bg-black" /></a> : <div className="mt-1 aspect-video rounded-lg bg-surface-2" />}
      </>}
      {reel && <>
        <div className={`${tube ? 'mt-2 ' : ''}text-[12px] font-semibold uppercase tracking-wide text-muted`}>Reel cover</div>
        {o.draft ? <img src={fileUrl(o.draft)} alt={`Instagram cover ${o.n}: ${o.hook}`} className="mt-1 w-full rounded-lg bg-black" /> : <div className="mt-1 aspect-[9/16] rounded-lg bg-surface-2" />}
      </>}
      <div className="mt-2"><Named id={`name-${c.id}-${o.n}`} name={o.name || o.hook} shown={o.name || `“${o.hook}”`} url={`${base}/name`} act={act} /></div>
      {o.name && <div className="text-[13px]">“{o.hook}”</div>}
      {template === 'quote' && o.says?.from && <div className="text-[12.5px] text-muted">Said in the clip: “{o.says.from}”</div>}
      {template === 'quote' && o.says?.checked && !o.says.quote && <div className="text-[12.5px] text-muted">These aren't the guest's exact words in the clip.</div>}
      {o.rule_note && <div className="text-[12.5px] font-semibold text-warn-fg">Note: {o.rule_note}</div>}
      {o.name_it && <div className="text-[12.5px] font-semibold text-warn-fg">{o.name_it}</div>}
      {tube && o.viewer && <FirstSight v={o.viewer} />}
      {tube && o.checks?.youtube && <Wrong checks={o.checks.youtube} />}
      {o.checks && <TextChecks checks={Object.fromEntries(Object.entries(o.checks as R).filter(([f]) => shows(c, f === 'instagram' ? 'reel' : 'youtube')))} />}
      {o.why && <div className="text-[12.5px] text-muted">{o.why}</div>}
      <div className="mt-2 flex flex-wrap gap-1.5">
        <button className={btn} aria-expanded={open === 'words'} onClick={() => toggle('words')}>Edit words</button>
        {c.guest && <button className={btn} aria-expanded={open === 'guest'} onClick={() => toggle('guest')}>{c.guest}'s photo</button>}
        {((tube && template !== 'quote') || (reel && o.layout !== 'solo')) && <button className={btn} aria-expanded={open === 'host'} onClick={() => toggle('host')}>{d.host}'s photo</button>}
        {reel && (bd.scene as R[]).length > 0 && <button className={btn} disabled={act.busy} onClick={() => act.run(`${base}/backdrop`, { which: 'scene' })}><Shuffle size={13} aria-hidden />Reel scene{o.scene === null ? ' (off)' : ''}</button>}
        {reel && (bd.famous as R[]).map((f, i) => f.pictures.length > 0 && (
          <button key={i} className={btn} disabled={act.busy} onClick={() => act.run(`${base}/backdrop`, { which: `famous-${i}` })}><Shuffle size={13} aria-hidden />{f.name}{o.famous?.[i] === null ? ' (off)' : ''}</button>
        ))}
        {reel && <>
          <label className="sr-only" htmlFor={`lay-${c.id}-${o.n}`}>Reel cover layout</label>
          <select id={`lay-${c.id}-${o.n}`} value={o.layout} disabled={act.busy} onChange={(e) => act.run(`${base}/layout`, { layout: e.target.value })}
            className="rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold">
            <option value="duo">Reel: both together</option><option value="solo">Reel: guest alone</option><option value="scene">Reel: picture leads</option>
          </select>
        </>}
      </div>
      {open === 'words' && (
        <div className="mt-2 space-y-1.5 rounded-xl border border-line bg-canvas p-2.5">
          <div role="radiogroup" aria-label="How to change the words" className="inline-flex flex-wrap rounded-xl border border-line p-0.5">
            {([['type', 'Type the words'], ['direct', 'Give a direction']] as const).map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={how === k} onClick={() => setHow(k)}
                className={`rounded-lg px-3 py-1.5 text-[12.5px] font-semibold ${how === k ? 'bg-accent text-white shadow-sm' : 'text-muted hover:text-ink'}`}>{l}</button>
            ))}
          </div>
          {how === 'direct' ? <Direction c={c} o={o} d={d} base={base} act={act} onUsed={() => setOpen('')} /> : <div className="space-y-1.5">
          <label className="text-[12.5px] font-semibold" htmlFor={`hook-${c.id}-${o.n}`}>Words ({n} of {d.max_words})</label>
          <input id={`hook-${c.id}-${o.n}`} value={hook} onChange={(e) => setHook(e.target.value)} className="w-full rounded-lg border border-line bg-canvas p-1.5 text-[13.5px]" />
          <label className="text-[12.5px] font-semibold" htmlFor={`acc-${c.id}-${o.n}`}>{template === 'quote' ? 'The main word, in yellow' : template === 'full' ? 'The main word' : 'The main word, drawn biggest'}</label>
          <input id={`acc-${c.id}-${o.n}`} value={accent} onChange={(e) => setAccent(e.target.value)} className="w-full rounded-lg border border-line bg-canvas p-1.5 text-[13.5px]" />
          {n > d.max_words && <p className="text-[12.5px] text-bad-fg">At most {d.max_words} words.</p>}
          <p className="text-[12px] text-muted">The name of a song or a film in quote marks, like “3 Peg”, counts as one word. {template === 'quote' ? 'They stand in double quotes, with the guest\'s name under them. ' : ''}Words you type are used exactly as they are, in every template and also when you make new covers.</p>
          <button disabled={act.busy || n === 0 || n > d.max_words} onClick={async () => { if (await act.run(`${base}/words`, { hook, accent })) setOpen('') }} className={primary}>Save words</button>
          </div>}
        </div>
      )}
      {open === 'guest' && c.guest && <Photos c={c} who="guest" person={c.guest} o={o} d={d} base={base} act={act} />}
      {open === 'host' && <Photos c={c} who="host" person={d.host} o={o} d={d} base={base} act={act} />}
      {template === 'full' && <div className="mt-2"><Support side="full" o={o} base={base} act={act} /></div>}
      {template === 'prints' && (
        <div className="mt-2">
          <div className="flex gap-2"><Support side="left" o={o} base={base} act={act} /><Support side="right" o={o} base={base} act={act} /></div>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[12.5px]">
            <label className="inline-flex items-center gap-1.5 font-semibold">
              <input type="checkbox" checked={!!o.arrow} disabled={act.busy || !o.left || !o.right} onChange={(e) => act.run(`${base}/look`, { arrow: e.target.checked })} />Before and after: arrow, left one in black and white
            </label>
            <label className="inline-flex max-w-full items-center gap-1.5 text-muted">Word colours
              <select value={o.colours || Object.keys(d.word_colours || {})[0]} disabled={act.busy} onChange={(e) => act.run(`${base}/look`, { colours: e.target.value })}
                className="min-w-0 rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold text-ink">
                {Object.entries((d.word_colours || {}) as Record<string, string>).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
            <label className="inline-flex items-center gap-1.5 text-muted">Box behind
              <select value={o.box || 'main'} disabled={act.busy} onChange={(e) => act.run(`${base}/look`, { box: e.target.value })}
                className="rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold text-ink">
                {Object.entries((d.boxes || {}) as Record<string, string>).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          </div>
        </div>
      )}
      {act.busy && <div className="mt-2"><Working text={saving ? 'Drawing it in 4K…' : 'Changing this cover…'} /></div>}
      <button disabled={act.busy || c.status === 'working'} onClick={() => void get4k()} className={`${primary} mt-3 w-full justify-center`}>
        <Download size={15} aria-hidden />Download in 4K
      </button>
      {saved && <p className="mt-1.5 flex items-center gap-1 text-[12.5px] text-muted"><Check size={13} aria-hidden />Also saved in Final Covers</p>}
      <div className="mt-2"><Problem text={act.err} /></div>
    </div>
  )
}

/** Paste a Google Drive link to the photos taken during the podcast. Shashank, 2026-12-29: "another drive link for the expressions images of guest and himeesh". */
function PhotoDrive({ d }: { d: R }) {
  const act = useAct()
  const [link, setLink] = useState('')
  const [guest, setGuest] = useState('')
  const s = (d.photo_drive || {}) as R
  const working = s.status === 'working'
  const names = (d.people as R[]).filter((x) => !x.host && !x.unknown).map((x) => x.name as string)
  return (
    <div className="rounded-2xl border border-line bg-surface p-4" data-testid="photo-drive">
      <h3 className="text-[14.5px] font-semibold">Add photos of {d.host} and the guest from Google Drive</h3>
      <p className="mt-0.5 text-[13px] text-muted">Paste a link to a folder with their expressions, shared with Anyone with the link. It tells {d.host} and the guest apart by their faces, and still takes its own stills from every clip.</p>
      <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (await act.run('/api/clip-covers/photo-drive', { link, guest })) setLink('') }}>
        <label className="min-w-[220px] flex-[2] text-[12.5px] font-semibold">Drive link
          <input value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://drive.google.com/drive/folders/…" disabled={working}
            className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-1.5 text-[13.5px] font-normal" />
        </label>
        <label className="min-w-[150px] flex-1 text-[12.5px] font-semibold">Guest's name
          <input value={guest} onChange={(e) => setGuest(e.target.value)} list="guest-names" maxLength={60} placeholder="Sharry Mann" disabled={working}
            className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-1.5 text-[13.5px] font-normal" />
        </label>
        <datalist id="guest-names">{names.map((n) => <option key={n} value={n} />)}</datalist>
        <button type="submit" disabled={act.busy || working || !link.trim() || !guest.trim()} className={primary}><Download size={15} aria-hidden />Add photos</button>
      </form>
      <div className="mt-2">
        <Problem text={act.err || (s.status === 'failed' ? s.message : null)} />
        {working && (
          <div className="flex flex-wrap items-center gap-3">
            <Working text={s.message} />
            <button type="button" disabled={act.busy || s.cancelling} onClick={() => act.run('/api/clip-covers/photo-drive/cancel')} className={btn}><X size={14} aria-hidden />Cancel</button>
          </div>
        )}
        {s.status === 'cancelled' && <div className="text-[13.5px] text-muted">{s.message}</div>}
        {s.status === 'done' && <div className="text-[13.5px] text-go">{s.message}</div>}
      </div>
    </div>
  )
}

/** The photos the team gave, each person's on their own: the host's are used with every guest, a guest's only with that guest. */
function PeoplePhotos({ d }: { d: R }) {
  const act = useAct()
  const people = (d.people as R[]).filter((p) => !p.unknown).map((p) => ({ ...p, given: (((d.photos || {})[p.name] || []) as R[]).filter((x) => !x.still) }) as R)
    .filter((p) => p.given.length)
  const names = (d.people as R[]).filter((p) => !p.unknown).map((p) => p.name as string)
  const check = people.reduce((n, p) => n + (p.given as R[]).filter((x) => x.unsure).length, 0)
  if (!people.length) return null
  return (
    <Card className="mb-4" data-testid="people-photos">
      <h3 className="font-display text-[16px] font-bold">Your photos, by person</h3>
      <p className="mt-0.5 text-[13px] text-muted">{d.host}'s photos are used with every guest. A guest's photos are only used on that guest's clips.{check ? ` ${check} ${check === 1 ? 'needs' : 'need'} a check: is it filed under the right person?` : ''}</p>
      <div className="mt-3 space-y-2">
        {people.map((p) => (
          <Collapse key={p.name} defaultOpen={(p.given as R[]).some((x) => x.unsure)} summary={<span className="text-[14px] font-semibold">{p.name} ({p.given.length})</span>}>
            <ul className="grid grid-cols-3 gap-2 sm:grid-cols-5 lg:grid-cols-7">
              {(p.given as R[]).map((x) => (
                <li key={x.key} className={`min-w-0 rounded-xl border p-1 ${x.unsure ? 'border-warn-fg' : 'border-line'}`}>
                  <img src={fileUrl(x.file, true)} loading="lazy" alt={`${p.name}, ${x.expression || 'not looked at yet'}`} className="aspect-square w-full rounded-lg object-cover object-top" />
                  <div className="mt-0.5 truncate px-0.5 text-[12px]" title={x.bad || x.expression}>{x.bad ? `Not used: ${x.bad}` : x.expression || 'new photo'}</div>
                  <div className="flex items-center gap-1">
                    <label className="min-w-0 flex-1"><span className="sr-only">Who is this?</span>
                      <select value={x.unsure ? '' : p.name} disabled={act.busy} onChange={(e) => act.run('/api/clip-covers/people-photo', { key: x.key, person: e.target.value })}
                        className="w-full rounded border border-line bg-canvas px-1 py-0.5 text-[11.5px]">
                        {x.unsure && <option value="" disabled>Who is this?</option>}
                        {names.map((n) => <option key={n} value={n}>{n}</option>)}
                      </select>
                    </label>
                    <button type="button" disabled={act.busy} aria-label={`Remove this photo of ${p.name}`} title="Remove. The file is kept in Removed Photos" onClick={() => act.run('/api/clip-covers/people-photo', { key: x.key, remove: true })}
                      className="shrink-0 rounded p-1 text-muted hover:text-ink"><Trash2 size={13} aria-hidden /></button>
                  </div>
                </li>
              ))}
            </ul>
          </Collapse>
        ))}
      </div>
      <div className="mt-2"><Problem text={act.err} /></div>
    </Card>
  )
}

/** Paste a Google Drive link to one clip or a shared folder: the clips are downloaded into the clips folder and added. */
function DriveLink({ d }: { d: R }) {
  const act = useAct()
  const [link, setLink] = useState('')
  const s = (d.drive || {}) as R
  const working = s.status === 'working'
  const mb = (b: number) => `${Math.round(b / 1e6).toLocaleString()} MB`
  return (
    <div className="rounded-2xl border border-line bg-surface p-4" data-testid="drive-link">
      <label htmlFor="drive-link" className="text-[14.5px] font-semibold">Add clips from Google Drive</label>
      <p className="mt-0.5 text-[13px] text-muted">Paste a link to one clip or to a folder of clips, shared with Anyone with the link. They download into the clips folder and appear below. Clips already brought in are skipped.</p>
      <form className="mt-2 flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); if (await act.run('/api/clip-covers/drive', { link })) setLink('') }}>
        <input id="drive-link" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://drive.google.com/drive/folders/…"
          disabled={working} className="min-w-[260px] flex-1 rounded-lg border border-line bg-canvas px-3 py-1.5 text-[13.5px]" />
        <button type="submit" disabled={act.busy || working || !link.trim()} className={primary}><Download size={15} aria-hidden />Add clips</button>
      </form>
      <div className="mt-2">
        <Problem text={act.err || (s.status === 'failed' ? s.message : null)} />
        {working && (
          <div className="flex flex-wrap items-center gap-3">
            <Working text={`${s.message}${s.size && !s.cancelling ? ` ${mb(s.bytes || 0)} of ${mb(s.size)}.` : ''}`} />
            <button type="button" disabled={act.busy || s.cancelling} onClick={() => act.run('/api/clip-covers/drive/cancel')} className={btn}><X size={14} aria-hidden />Cancel</button>
          </div>
        )}
        {s.status === 'cancelled' && <div className="text-[13.5px] text-muted">{s.message}</div>}
        {s.status === 'done' && <div className="text-[13.5px] text-go">{s.message}</div>}
      </div>
    </div>
  )
}

/** Who the guest is: someone the bot knows, or a new name typed in. */
function Guest({ c, guests, act, working }: { c: R; guests: string[]; act: ReturnType<typeof useAct>; working: boolean }) {
  const unknown = !!c.guest && !guests.includes(c.guest)         // stills were taken, but the name wasn't in the clip
  const [typing, setTyping] = useState(false)
  const [name, setName] = useState('')
  const save = async () => { if (await act.run(`/api/clip-covers/${c.id}/guest`, { guest: name })) { setName(''); setTyping(false) } }
  if (typing || unknown || !guests.length) {
    return (
      <form className="flex items-center gap-1.5 text-[12.5px] text-muted" onSubmit={(e) => { e.preventDefault(); if (name.trim()) void save() }}>
        <label htmlFor={`guest-${c.id}`}>Guest</label>
        <input id={`guest-${c.id}`} value={name} onChange={(e) => setName(e.target.value)} maxLength={60} disabled={act.busy || working}
          placeholder={unknown ? 'Type the name' : 'Found by itself, or type it'} className="w-[190px] rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold text-ink" />
        {name.trim() && <button type="submit" disabled={act.busy || working} className={btn}>Save</button>}
        {typing && !unknown && <button type="button" onClick={() => setTyping(false)} className={btn}>Cancel</button>}
      </form>
    )
  }
  return (
    <label className="text-[12.5px] text-muted">Guest{' '}
      <select value={c.guest || ''} disabled={act.busy || working}
        onChange={(e) => (e.target.value === '+' ? setTyping(true) : act.run(`/api/clip-covers/${c.id}/guest`, { guest: e.target.value }))}
        className="rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold text-ink">
        <option value="">Found by itself</option>{guests.map((g) => <option key={g} value={g}>{g}</option>)}<option value="+">Type another name…</option>
      </select>
    </label>
  )
}

/** Asked once, on a computer that doesn't know the host yet: which of these faces is it? */
function WhoIsHost({ c, d, act }: { c: R; d: R; act: ReturnType<typeof useAct> }) {
  return (
    <ul className="mt-3 flex flex-wrap gap-3">
      {(c.faces as string[]).map((f, i) => (
        <li key={f}>
          <button type="button" disabled={act.busy} onClick={() => act.run(`/api/clip-covers/${c.id}/host-face`, { face: i })}
            className="overflow-hidden rounded-xl border-2 border-line hover:border-accent disabled:opacity-60">
            <img src={fileUrl(f)} alt={`Person ${i + 1} in the clip`} className="h-[150px] w-[150px] object-cover" />
            <span className="block bg-canvas px-2 py-1.5 text-[13px] font-semibold">This is {d.host}</span>
          </button>
        </li>
      ))}
      <li className="self-end"><button type="button" disabled={act.busy} onClick={() => act.run(`/api/clip-covers/${c.id}/host-face`, { face: null })} className={btn}>{d.host} isn't in this clip</button></li>
    </ul>
  )
}

/** What should change, in the editor's own words: on all the covers here or on one. children: the other buttons in the same row. */
function Ask({ c, d, act, children }: { c: R; d: R; act: ReturnType<typeof useAct>; children?: ReactNode }) {
  const [asking, setAsking] = useState(false)
  const [words, setWords] = useState('')
  const [which, setWhich] = useState<number>(0)          // 0: all of them
  const covers = (c.options || []) as R[]
  return (
    <>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {covers.length > 0 && <button disabled={act.busy || d.busy} onClick={() => setAsking(!asking)} className={btn}>Ask for changes</button>}
        {children}
      </div>
      {asking && (
        <div className="mt-3">
          <label className="text-[13px] font-semibold" htmlFor={`ch-${c.id}`}>What should change? Only what you ask for changes; everything else stays as it is.</label>
          <textarea id={`ch-${c.id}`} value={words} onChange={(e) => setWords(e.target.value)} rows={3}
            className="mt-1 w-full rounded-xl border border-line bg-canvas p-2 text-[14px]" placeholder="For example: change only the bottom right picture to a full stadium. Hinglish is fine too." />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {covers.length > 1 && <label className="text-[12.5px] text-muted">On{' '}
              <select value={which} onChange={(e) => setWhich(Number(e.target.value))} className="rounded-lg border border-line bg-canvas px-2 py-1.5 text-[12.5px] font-semibold text-ink">
                <option value={0}>all three covers</option>{covers.map((o) => <option key={o.n} value={o.n}>cover {o.n}: {o.hook}</option>)}
              </select>
            </label>}
            <button disabled={act.busy || !words.trim()} onClick={async () => { if (await act.run(`/api/clip-covers/${c.id}/changes`, which ? { text: words, n: which } : { text: words })) { setWords(''); setAsking(false) } }}
              className={primary}>Send to Claude</button>
          </div>
        </div>
      )}
    </>
  )
}

const TRIES = 6      // mockups drawn at a time (backend: clip_covers_texts.py)
const FINAL = 3

/** One text on the menu: a tick box, why someone would click, and what it rests on. */
function TextChoice({ x, story, on, full, onTick }: { x: R; story: R; on: boolean; full: boolean; onTick: () => void }) {
  const at = story.moment ? `${Math.floor(story.moment.start / 60)}:${String(Math.floor(story.moment.start % 60)).padStart(2, '0')}` : ''
  return (
    <li className={`rounded-xl border-2 ${on ? 'border-accent bg-canvas' : 'border-line'} ${full && !on ? 'opacity-60' : ''}`}>
      <label className="flex cursor-pointer gap-3 p-3">
        <input type="checkbox" checked={on} disabled={full && !on} onChange={onTick} className="mt-1 h-4 w-4 shrink-0 accent-[var(--color-accent-strong)]" />
        <span className="min-w-0">
          <span className="block break-words font-display text-[17px] font-bold leading-tight">{x.hook}</span>
          {x.change && <span className="mt-1.5 block" data-testid="fits-change">
            <span className="inline-flex items-center gap-1 rounded-full border border-accent bg-canvas px-2 py-0.5 text-[12px] font-semibold"><Check size={12} aria-hidden />Fits the transformation template</span>
            <span className="mt-1 block text-[12.5px]">{story.left && story.right ? `From ${story.left} to ${story.right}. ` : ''}<span className="text-muted">This is the “Two photos” template.</span></span>
          </span>}
          <span className="mt-1 block text-[12.5px] text-muted">
            <span className="font-semibold text-ink">{x.typed ? 'Your text' : <span className="inline-block first-letter:uppercase">{story.emotion}</span>}</span>{x.score ? <span title="Claude's own opinion out of 100, not a prediction of views"> · Claude's score {x.score}</span> : ''}
          </span>
          {x.reason && <span className="mt-0.5 block text-[13px]">{x.reason}</span>}
          {x.question && <span className="mt-0.5 block text-[12.5px] text-muted">They wonder: {x.question}</span>}
          {x.listen && <span className="mt-1 block text-[12.5px] font-semibold text-warn-fg">Listen{at ? ` from ${at}` : ''} before you use it: the words there were hard to hear.</span>}
        </span>
      </label>
    </li>
  )
}

/** The texts to choose from, then the mockups, then the finished thumbnails. Shashank, 2026-12-28: "present it to me as a menu in the main
 *  window allowing me to choose ... you give a mockup of how the thumbnail will look and then, we make the final 3 thumbnails". */
function TextMenu({ c, d, act }: { c: R; d: R; act: ReturnType<typeof useAct> }) {
  const t = c.texts as R
  const stories = t.directions as R[]
  const mockups = (c.mockups || []) as R[]
  const all = stories.flatMap((s) => (s.texts as R[]).map((x) => ({ x, story: s })))
  const best = all.filter(({ x }) => x.best).sort((a, b) => a.x.best - b.x.best)
  const [ticked, setTicked] = useState<string[]>([])
  const [picked, setPicked] = useState<string[]>([])
  const [feedback, setFeedback] = useState('')
  const [mine, setMine] = useState('')
  const [goes, setGoes] = useState('')
  const there = ticked.filter((id) => all.some(({ x }) => x.id === id))
  const chosen = picked.filter((id) => mockups.some((m) => m.id === id))
  const flip = (list: string[], id: string) => (list.includes(id) ? list.filter((i) => i !== id) : [...list, id])
  const off = act.busy || d.busy
  const n = wordCount(mine)
  const choice = ({ x, story }: { x: R; story: R }) => <TextChoice key={x.id} x={x} story={story} on={there.includes(x.id)} full={there.length >= TRIES} onTick={() => setTicked(flip(there, x.id))} />
  const menu = (
    <>
      <h4 className="font-display text-[17px] font-bold">1. Choose the texts</h4>
      <p className="mt-1 text-[14px]"><span className="font-semibold">What this clip makes people feel: {t.emotion}.</span> {t.belief}</p>
      <p className="mt-0.5 text-[13px] text-muted">Tick up to {TRIES}. Each one is drawn as a mockup next.</p>
      {best.length > 0 && <>
        <h5 className="mt-3 text-[13.5px] font-semibold">The strongest</h5>
        <ul className="mt-1.5 grid gap-2 md:grid-cols-2">{best.map(choice)}</ul>
      </>}
      <Collapse summary={`All ${all.length} texts, by story`}>
        {stories.map((s) => (
          <div key={s.id} className="mt-3 first:mt-0">
            <h5 className="text-[14.5px] font-semibold">{s.name}: {s.emotion}</h5>
            <p className="text-[13px] text-muted">{s.belief} {s.why}</p>
            <ul className="mt-1.5 grid gap-2 md:grid-cols-2">{(s.texts as R[]).map((x) => choice({ x, story: s }))}</ul>
          </div>
        ))}
      </Collapse>
      <Collapse summary="Type your own text, or ask for more">
        <form className="flex flex-wrap items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (await act.run(`/api/clip-covers/${c.id}/texts/add`, { text: mine, direction: goes })) setMine('') }}>
          <div className="min-w-[220px] flex-1">
            <label htmlFor={`own-${c.id}`} className="text-[12.5px] font-semibold">Your own text ({n} of {d.max_words} words)</label>
            <input id={`own-${c.id}`} value={mine} onChange={(e) => setMine(e.target.value)} className="mt-1 w-full rounded-lg border border-line bg-canvas p-1.5 text-[13.5px]" />
          </div>
          <label className="text-[12.5px] font-semibold">Goes with the story{' '}
            <select value={goes} onChange={(e) => setGoes(e.target.value)} className="mt-1 block rounded-lg border border-line bg-canvas px-2 py-1.5 text-[13px]">
              {stories.map((s, i) => <option key={s.id} value={i ? s.id : ''}>{s.name}</option>)}
            </select>
          </label>
          <button type="submit" disabled={act.busy || !n || n > d.max_words} className={btn}>Add it</button>
        </form>
        <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void act.run(`/api/clip-covers/${c.id}/texts`, { feedback }) }}>
          <div className="min-w-[220px] flex-1">
            <label htmlFor={`more-${c.id}`} className="text-[12.5px] font-semibold">What should be different? You can leave this empty.</label>
            <input id={`more-${c.id}`} value={feedback} maxLength={600} onChange={(e) => setFeedback(e.target.value)} placeholder="More about his mother, less about the song"
              className="mt-1 w-full rounded-lg border border-line bg-canvas p-1.5 text-[13.5px]" />
          </div>
          <button type="submit" disabled={off} className={btn}><Sparkles size={13} aria-hidden />Write more texts</button>
        </form>
      </Collapse>
      {(t.titles as string[])?.length > 0 && (
        <Collapse summary="A YouTube title that goes with them"><ul className="list-disc space-y-1 pl-5 text-[13.5px]">{(t.titles as string[]).map((x) => <li key={x}>{x}</li>)}</ul></Collapse>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button disabled={off || !there.length} onClick={() => act.run(`/api/clip-covers/${c.id}/mockups`, { ids: there })} className={primary}><Wand2 size={15} aria-hidden />{there.length ? `Show ${there.length} mockup${there.length === 1 ? '' : 's'}` : 'Show mockups'}</button>
        <span className="text-[13px] text-muted">{there.length} of {TRIES} ticked</span>
      </div>
    </>
  )
  return (
    <section className="mt-4 rounded-2xl border border-line bg-surface-2 p-4" aria-label={`Texts for clip ${c.number}`} data-testid={`texts-${c.number}`}>
      {mockups.length > 0 && (
        <div>
          <h4 className="font-display text-[17px] font-bold">2. Choose the mockups</h4>
          <p className="mt-0.5 text-[13px] text-muted">{shows(c, 'reel') && shows(c, 'youtube') ? 'YouTube thumbnail and reel cover' : shows(c, 'youtube') ? 'YouTube thumbnails only' : 'Reel covers only'}, as chosen for this clip. The words, faces and layout are real. The grey cards say which pictures come there: finding or making those takes a few minutes, so it happens for the ones you choose. Pick up to {FINAL}.</p>
          <ul className="mt-3 grid gap-3 md:grid-cols-3">
            {mockups.map((m) => {
              const on = chosen.includes(m.id)
              return (
                <li key={m.id} className={`rounded-2xl border-2 p-2.5 ${on ? 'border-accent bg-canvas' : 'border-line'}`} data-testid="mockup">
                  <label className="block cursor-pointer">
                    {m.youtube_draft && <img src={fileUrl(m.youtube_draft)} alt={`Mockup of the YouTube thumbnail: ${m.hook}`} className="w-full rounded-lg bg-black" />}
                    {m.draft && <img src={fileUrl(m.draft)} alt={`Mockup of the reel cover: ${m.hook}`} className={`${m.youtube_draft ? 'mx-auto mt-2 w-1/2' : 'w-full'} rounded-lg bg-black`} />}
                    <span className="mt-2 flex items-start gap-2 text-[14px] font-semibold">
                      <input type="checkbox" checked={on} disabled={!on && chosen.length >= FINAL} onChange={() => setPicked(flip(chosen, m.id))} className="mt-0.5 h-4 w-4 shrink-0" />{m.hook}
                    </span>
                  </label>
                  <p className="mt-0.5 text-[12.5px] text-muted">{m.direction}: {m.emotion}{m.youtube_draft && d.templates?.[m.template] ? ` · ${d.templates[m.template].label}` : ''}</p>
                  {m.note && <p className="mt-1 text-[12.5px] font-semibold text-warn-fg">{m.note}</p>}
                  {m.listen && <p className="mt-1 text-[12.5px] font-semibold text-warn-fg">Listen to this part before you use it: the words there were hard to hear.</p>}
                </li>
              )
            })}
          </ul>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button disabled={off || !chosen.length} onClick={() => act.run(`/api/clip-covers/${c.id}/final`, { ids: chosen })} className={primary}><Check size={15} aria-hidden />{chosen.length ? `Make the final ${chosen.length === 1 ? 'thumbnail' : `${chosen.length} thumbnails`}` : 'Make the final thumbnails'}</button>
            <span className="text-[13px] text-muted">{chosen.length} of {FINAL} picked{c.options?.length ? '. The ones below stay until the new ones are done, and are then kept under Earlier thumbnails' : ''}</span>
          </div>
        </div>
      )}
      {mockups.length > 0
        ? <div className="mt-5 border-t border-line pt-4"><Collapse summary="Choose other texts from the menu">{menu}</Collapse></div>
        : menu}
    </section>
  )
}

function Clip({ c, d }: { c: R; d: R }) {
  const act = useAct()
  const working = c.status === 'working'
  const p = c.plan as R | null
  const [savingAll, setSavingAll] = useState(false)
  const getAll = async () => {
    setSavingAll(true)
    try { if (await act.run(`/api/clip-covers/${c.id}/save-all`)) download(`/api/clip-covers/${c.id}/download`) } finally { setSavingAll(false) }
  }
  const guests = (d.people as R[]).filter((x) => !x.host && !x.unknown).map((x) => x.name as string)
  const stand = ((c.backdrop?.famous || []) as R[]).filter((f) => f.pictures.some((x: R) => x.stand_in))
  return (
    <Card data-testid={`clip-${c.number}`}>
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between md:gap-4">
        <div className="min-w-0">
          <div className="text-[12.5px] font-semibold uppercase tracking-wider text-muted">Clip {c.number}</div>
          <h3 className="mt-0.5 break-words font-display text-[19px] font-bold tracking-tight">{c.name}</h3>
          {p && <p className="mt-1 text-[14px]"><span className="font-semibold">Mood: {p.mood}.</span> {p.why}</p>}
          {p?.line && <p className="mt-0.5 text-[13.5px] text-muted">The line behind it: “{p.line}”</p>}
        </div>
        <div className="flex shrink-0 flex-col items-start gap-2 md:items-end">
          <MakesToggle label={`What clip ${c.number}'s covers are for`} value={c.makes || 'both'} labels={d.makes} disabled={act.busy || working}
            onPick={(v) => act.run(`/api/clip-covers/${c.id}/makes`, { makes: v })} />
          {shows(c, 'youtube') && (
            <TemplatePick d={d} label={c.options?.length ? 'Template for new covers' : 'Template'} value={c.next_template} disabled={act.busy || working}
              onPick={(v) => act.run(`/api/clip-covers/${c.id}/template`, { template: v })} />
          )}
          {!working && c.status !== 'asking' && (
            <div className="flex flex-col items-start gap-1.5 md:items-end">
              {!c.texts && (
                <button disabled={act.busy || d.busy || !c.file_found} onClick={() => act.run(`/api/clip-covers/${c.id}/texts`)} className={primary}><Wand2 size={15} aria-hidden />Write texts</button>
              )}
              <button disabled={act.busy || d.busy || !c.file_found} onClick={() => act.run(`/api/clip-covers/${c.id}/make`)} title="Claude picks the texts itself and makes three covers in one go" className={btn}>
                <RefreshCw size={13} aria-hidden />{c.options?.length ? 'Make new covers without the menu' : 'Skip the menu: make three covers'}
              </button>
            </div>
          )}
          {c.options?.length > 0 && c.makes !== 'youtube' && (
            <label className="text-[12.5px] text-muted" title="Colours the words on the reel cover">Topic{' '}
              <select value={c.pillar || 'other'} disabled={act.busy || working} onChange={(e) => act.run(`/api/clip-covers/${c.id}/pillar`, { pillar: e.target.value })}
                className="rounded-lg border border-line bg-canvas px-2 py-1 text-[12.5px] font-semibold text-ink">
                {Object.entries(d.pillars as Record<string, R>).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
              </select>
            </label>
          )}
          <Guest c={c} guests={guests} act={act} working={working} />
        </div>
      </div>
      <div className="mt-3">
        {working ? <WorkingOn c={c} d={d} /> : c.status === 'failed' ? <Problem text={c.message} /> : <div className="text-[14px] text-muted">{c.message}</div>}
        {c.status === 'asking' && c.faces?.length > 0 && <WhoIsHost c={c} d={d} act={act} />}
        {!c.file_found && <Problem text="The clip's file isn't in the clips folder any more." />}
      </div>
      {stand.length > 0 && !working && (
        <p className="mt-2 rounded-xl bg-warn-bg px-3 py-2 text-[13.5px] text-warn-fg">
          {stand.map((f) => f.name).join(' and ')}: a freely licensed photo stands in. Add your own to {stand.map((f) => `"${f.folder || `${d.photos_folder}/${f.name}`}"`).join(' and ')} and press Make new covers.
        </p>
      )}
      {c.texts && !working && c.status !== 'asking' && (c.options?.length > 0 && !c.choosing
        ? <Collapse summary="Choose other texts for this clip"><TextMenu c={c} d={d} act={act} /></Collapse>
        : <TextMenu c={c} d={d} act={act} />)}
      {c.options?.length > 0 && c.choosing && (
        <div className="mt-6 border-t border-line pt-4" data-testid="earlier-finished">
          <h4 className="font-display text-[17px] font-bold">Your finished thumbnails from before</h4>
          <p className="mt-0.5 text-[13px] text-muted">These have the earlier texts. They stay here until the new ones are made, and are then kept under Earlier thumbnails.</p>
        </div>
      )}
      {c.options?.length > 0 && !working && (
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2">
          <button disabled={act.busy} onClick={() => void getAll()} className={c.choosing ? btn : primary}><Download size={15} aria-hidden />Download all {c.options.length === 3 ? 'three' : c.options.length} in 4K</button>
          <span className="text-[13px] text-muted">{savingAll ? 'Drawing them in 4K, a few seconds each…' : 'One zip file with all of them. They are also saved in Final Covers.'}</span>
        </div>
      )}
      {c.options?.length > 0 && (
        <div className="mt-4 grid gap-3 md:grid-cols-3">{(c.options as R[]).map((o) => <Option key={`${o.n}-${o.hook}-${o.accent}`} c={c} o={o} d={d} />)}</div>
      )}
      {!working && (
        <Ask c={c} d={d} act={act}>
          {c.options?.length > 0 && shows(c, 'reel') && p?.backdrop?.scene && (
            <button disabled={act.busy} onClick={() => act.run(`/api/clip-covers/${c.id}/new-scene`)} className={btn}><ImagePlus size={13} aria-hidden />Another AI scene for the reel cover</button>
          )}
          <button disabled={act.busy} title={c.options?.length ? 'Its thumbnails are kept under Earlier thumbnails' : undefined}
            onClick={() => act.run(`/api/clip-covers/${c.id}/remove`)} className={btn}><Archive size={13} aria-hidden />Take off this page</button>
        </Ask>
      )}
      {c.transcript_text && (
        <div className="mt-3"><Collapse summary="What is said in the clip"><pre className="whitespace-pre-wrap font-sans text-[13.5px]">{c.transcript_text}</pre></Collapse></div>
      )}
      <div className="mt-2"><Problem text={act.err} /></div>
    </Card>
  )
}

const day = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

/** One thumbnail worked on before: what it looks like, what it is called, and a button to put it back on the page. */
function Kept({ k }: { k: R }) {
  const act = useAct()
  const [sure, setSure] = useState(false)
  const url = `/api/clip-covers/earlier/${k.id}`
  const load = async () => { const at = await act.run(`${url}/load`); if (at) showCover(at.cid, at.n) }
  return (
    <li className="flex min-w-0 flex-col rounded-xl border border-line p-2" data-testid="kept">
      <button type="button" disabled={act.busy} onClick={() => (k.on_page ? showCover(k.on_page.cid, k.on_page.n) : void load())} title={k.on_page ? 'Show it on the page' : 'Load it back to change it'} className="rounded-lg disabled:opacity-60">
        <img src={fileUrl(k.picture || k.reel, true)} loading="lazy" alt={`${k.name}, ${k.template || 'reel cover'}`} className="aspect-video w-full rounded-lg bg-black object-contain" />
      </button>
      <div className="mt-1.5"><Named id={`kept-${k.id}`} name={k.name} url={`${url}/name`} act={act} /></div>
      {k.named && <div className="text-[12.5px]">“{k.hook}”</div>}
      <div className="text-[12px] text-muted">{[k.clip, k.guest, k.template].filter(Boolean).join(' · ')}</div>
      <div className="mb-2 text-[12px] text-muted">{day(k.kept_at)}{k.downloaded ? '' : ', not downloaded yet'}</div>
      <div className="mt-auto">
        {sure ? (
          <div className="text-[12.5px]">
            <p>Delete it from this list for good? Files in Final Covers stay.</p>
            <div className="mt-1.5 flex gap-1.5">
              <button disabled={act.busy} onClick={() => act.run(`${url}/remove`)} className={btn}>Delete</button>
              <button onClick={() => setSure(false)} className={btn}>Keep it</button>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between gap-1.5">
            {k.on_page ? <button onClick={() => showCover(k.on_page.cid, k.on_page.n)} className={btn}><Check size={13} aria-hidden />On the page</button>
              : <button disabled={act.busy} onClick={() => void load()} className={btn}><FolderOpen size={13} aria-hidden />{act.busy ? 'Loading…' : 'Load back'}</button>}
            <button aria-label={`Delete ${k.name} from this list`} title="Delete from this list" onClick={() => setSure(true)} className="rounded p-1 text-muted hover:text-bad-fg"><Trash2 size={14} aria-hidden /></button>
          </div>
        )}
        <Problem text={act.err} />
      </div>
    </li>
  )
}

const FEW = 4      // shown until someone asks for all of them

/** Shashank, 2026-12-24: "There should be a section where the thumbnails I have worked on previously can be loaded back into the
 *  dock in order to make changes if required and I should be able to name them". */
function Earlier({ d }: { d: R }) {
  const q = useQuery({ queryKey: ['clip-covers', 'earlier', d.earlier, d.busy], queryFn: () => get<R>('/api/clip-covers/earlier'), placeholderData: keepPreviousData })
  const [all, setAll] = useState(false)
  const [find, setFind] = useState('')
  const kept = ((q.data as R | undefined)?.kept || []) as R[]
  const wanted = find.toLowerCase().split(/\s+/).filter(Boolean)
  const found = kept.filter((k) => { const text = [k.name, k.hook, k.clip, k.guest, k.template].join(' ').toLowerCase(); return wanted.every((w) => text.includes(w)) })
  const shown = all || wanted.length ? found : found.slice(0, FEW)
  return (
    <Card className="mb-4" data-testid="earlier">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div>
          <h3 className="font-display text-[16px] font-bold">Earlier thumbnails{kept.length ? ` (${kept.length})` : ''}</h3>
          <p className="mt-0.5 text-[13px] text-muted">
            {kept.length ? 'Load one back to change it, or give it a name with the pencil. The one kept here never changes: a changed copy is kept as a new one.'
              : 'Every thumbnail you download, take off this page or replace with new covers is kept here. You can name it and load it back to change it.'}
          </p>
        </div>
        {kept.length > FEW && <>
          <label className="sr-only" htmlFor="earlier-find">Find an earlier thumbnail</label>
          <input id="earlier-find" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find by name, clip or guest" className="w-[230px] rounded-lg border border-line bg-canvas px-2.5 py-1.5 text-[13px]" />
        </>}
      </div>
      {q.error ? <div className="mt-2"><Problem text="The earlier thumbnails can't be read right now. Reload the page." /></div> : null}
      {shown.length > 0 && <ul className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">{shown.map((k) => <Kept key={k.id} k={k} />)}</ul>}
      {wanted.length > 0 && !found.length && <p className="mt-3 text-[13.5px] text-muted">No thumbnail matches "{find}".</p>}
      {!wanted.length && kept.length > FEW && <button onClick={() => setAll(!all)} aria-expanded={all} className={`${btn} mt-3`}>{all ? 'Show fewer' : `Show all ${kept.length}`}</button>}
    </Card>
  )
}

/** The earlier thumbnails that are back on the page, side by side, each with everything that can be changed. */
function LoadedBack({ clips, d }: { clips: R[]; d: R }) {
  if (!clips.length) return null
  return (
    <Card data-testid="loaded-back">
      <h3 className="font-display text-[19px] font-bold tracking-tight">Loaded back</h3>
      <div className="mt-3 grid gap-4 md:grid-cols-3">{clips.map((c) => <LoadedOne key={c.id} c={c} d={d} />)}</div>
    </Card>
  )
}

function LoadedOne({ c, d }: { c: R; d: R }) {
  const act = useAct()
  const working = c.status === 'working'
  const known = (d.people as R[]).some((x) => !x.unknown && x.name === c.guest)
  return (
    <div className="min-w-0" data-testid={`loaded-${c.number}`}>
      <div className="mb-1.5 text-[12.5px] text-muted">From <span className="font-semibold">{c.name}</span>{known ? ` with ${c.guest}` : ''}</div>
      <div className="grid gap-3">{(c.options as R[]).map((o) => <Option key={`${o.n}-${o.hook}-${o.accent}`} c={c} o={o} d={d} />)}</div>
      <div className="mt-2">{working ? <WorkingOn c={c} d={d} /> : <p className="text-[13px] text-muted">{c.message}</p>}</div>
      {c.guest && !known && !working && <div className="mt-2"><Guest c={c} guests={[]} act={act} working={working} /></div>}
      {!working && (
        <Ask c={c} d={d} act={act}>
          <button disabled={act.busy} onClick={() => act.run(`/api/clip-covers/${c.id}/remove`)} title="Your changes are kept under Earlier thumbnails" className={btn}><Archive size={13} aria-hidden />Put away</button>
        </Ask>
      )}
      <div className="mt-2"><Problem text={act.err} /></div>
    </div>
  )
}

export default function ClipCovers() {
  const q = useCovers()
  const act = useAct()
  if (q.isLoading) return <Loading what="Reading the clips" />
  if (q.error) return <ErrorBox error={q.error} what="clip covers" />
  const d = q.data as R
  const clips = (d.clips as R[]).filter((c) => !c.loaded)
  const loaded = (d.clips as R[]).filter((c) => c.loaded)
  const fresh = clips.filter((c) => c.status === 'new').length
  return (
    <div>
      <PageHeader title="Clip covers" sub={<>Reel covers for Instagram and thumbnails for YouTube. Podcast Brain listens to each clip, works out what it makes people feel, and writes texts for you to choose from. You see a mockup of the ones you like, and it makes the final three: {d.host} and the guest with expressions that match, and pictures that tell the clip's story.</>}
        right={<Link to="/clip-covers/learned" className={`${btn} shrink-0`}><Brain size={14} aria-hidden />What it has learned{d.learned ? ` (${d.learned})` : ''}</Link>} />

      <ol className="mb-6 grid gap-3 md:grid-cols-4" aria-label="How it works">
        {[
          ['Add clips', 'Choose what they are for (reel cover, YouTube thumbnail or both) and a template for the thumbnails. Then paste a Google Drive link, or put clips in the clips folder and press Check for new clips. You can add your own photos of both, too.'],
          ['Choose the texts', `Press Write texts. It writes down what is said, takes stills of ${d.host} and the guest from the clip, and gives you a menu of texts. Tick the ones you like and look at their mockups.`],
          ['Make the final three', 'Pick up to three mockups. It finds or makes the pictures and finishes them. A few minutes per clip.'],
          ['Download', 'Change a photo, a picture, the words or the template of a thumbnail, or ask for a change in your own words: only that changes. Then download one cover or all three, in 4K, ready to upload. What you worked on is kept under Earlier thumbnails.'],
        ].map(([t, s], i) => (
          <li key={t} className="flex gap-3 rounded-2xl border border-line bg-surface p-4">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent-soft font-display text-[14px] font-bold text-accent-strong">{i + 1}</span>
            <div><div className="text-[14.5px] font-semibold">{t}</div><div className="mt-0.5 text-[13px] text-muted">{s}</div></div>
          </li>
        ))}
      </ol>

      <div className="grid gap-4">
        <Cutouts d={d} />
        <Folders d={d} />
        <Look d={d} />
        <Fonts d={d} />
      </div>

      <H2 right={
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12.5px] text-muted">Clips not started yet are for</span>
          <MakesToggle label="What clips not started yet are for" value={d.settings?.makes || 'both'} labels={d.makes} disabled={act.busy}
            onPick={(v) => act.run('/api/clip-covers/settings', { makes: v })} />
          <button disabled={act.busy} onClick={() => act.run('/api/clip-covers/check')} className={btn}><FolderSearch size={14} aria-hidden />Check for new clips</button>
          {fresh > 1 && <button disabled={act.busy || d.busy} onClick={() => act.run('/api/clip-covers/texts-all')} className={btn}><Sparkles size={14} aria-hidden />Write texts for all {fresh} new clips</button>}
        </div>
      }>Clips</H2>
      <Problem text={act.err} />
      <FlowTrouble d={d} />
      {((d.settings?.makes || 'both') !== 'reel' || clips.some((c) => shows(c, 'youtube') && !c.options?.length)) && <Templates d={d} />}
      <div className="mb-4 grid items-start gap-4 lg:grid-cols-2"><DriveLink d={d} /><PhotoDrive d={d} /></div>
      <PeoplePhotos d={d} />
      <Earlier d={d} />
      <TeamThumbnails />
      {clips.length === 0 && !loaded.length && <Empty title="No clips yet." next="Put clips in the clips folder, then press Check for new clips." />}
      <div className="grid gap-4"><LoadedBack clips={loaded} d={d} />{clips.map((c) => <Clip key={c.id} c={c} d={d} />)}</div>
    </div>
  )
}
