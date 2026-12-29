import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ChevronDown, ChevronRight, ExternalLink, FolderOpen, Loader2, Plus, Trash2, XCircle } from 'lucide-react'
import { type R } from './api'
import { Card, H2 } from './ui'

const field = 'mt-1 w-full rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px]'
const btn = 'rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-semibold disabled:opacity-50'
const primary = 'rounded-lg bg-accent-strong px-3 py-1.5 text-[13px] font-semibold text-on-accent disabled:opacity-50'

async function call(url: string, method: string, body?: R) {
  const r = await fetch(url, { method, headers: body ? { 'Content-Type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined })
  const out = await r.json()
  if (!r.ok) throw new Error(out.detail || 'That did not work.')
  return out
}

const when = (iso?: string) => (iso ? new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '')

/** The plain status shown next to each tool's name. */
function statusOf(t: R): { text: string; tone: 'ok' | 'bad' | 'muted' | 'warn' } {
  if (t.how === 'folder') return { text: 'Hand-off folders ready', tone: 'ok' }
  if (t.how === 'flow') {
    if (!t.installed) return { text: 'flow-mcp not installed on this computer', tone: 'muted' }
    if (t.check && !t.check.ok) return { text: 'Flow window not ready', tone: 'bad' }
    if (!t.on) return { text: 'Switched off', tone: 'muted' }
    return { text: t.check?.ok ? `On and working · ${t.spent_today} of ${t.daily_limit} credits used today` : 'On (not checked yet)', tone: t.check?.ok ? 'ok' : 'warn' }
  }
  if (t.setup?.state === 'working') return { text: 'Claude is setting it up…', tone: 'warn' }
  if (t.no_key) return t.on ? { text: 'On (no key needed)', tone: 'ok' } : { text: 'Off (no key needed)', tone: 'muted' }
  if (!t.has_key) return { text: 'Not connected', tone: 'muted' }
  if (t.check && !t.check.ok) return { text: 'Key not working', tone: 'bad' }
  if (!t.ready_made && !t.can?.length && t.setup?.state !== 'done') return { text: 'Needs setting up', tone: 'warn' }
  if (!t.on) return { text: t.check?.ok ? 'Connected, switched off' : 'Key saved, switched off', tone: 'muted' }
  return { text: t.check?.ok ? 'On and working' : 'On (not tested yet)', tone: t.check?.ok ? 'ok' : 'warn' }
}
const toneCls = { ok: 'text-ok-fg', bad: 'text-bad-fg', muted: 'text-muted', warn: 'text-warn-fg' }

function ToolRow({ t, uses, refresh }: { t: R; uses: Record<string, string>; refresh: () => void }) {
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState('')
  const [who, setWho] = useState(t.added_by || '')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [limit, setLimit] = useState(String(t.monthly_limit ?? 0))
  const [daily, setDaily] = useState(String(t.daily_limit ?? 0))
  const [perClip, setPerClip] = useState(String(t.max_per_clip ?? 0))
  const st = statusOf(t)
  const run = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(what); setErr('')
    try { await fn(); refresh() } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const put = (body: R) => call(`/api/tools/${t.id}`, 'PUT', body)
  const toggle = () => run('on', () => put({ on: !t.on }))
  const saveKey = () => run('key', async () => { await put({ key: key.trim(), added_by: who.trim() }); setKey(''); await call(`/api/tools/${t.id}/test`, 'POST') })
  return (
    <div className="py-3">
      <div className="flex items-start gap-3">
        <button onClick={() => setOpen(!open)} aria-expanded={open} aria-label={`${open ? 'Close' : 'Open'} ${t.name}`} className="mt-0.5 text-muted">
          {open ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
        </button>
        <button onClick={() => setOpen(!open)} className="min-w-0 flex-1 text-left">
          <span className="block text-[14px] font-semibold">{t.name}{t.paid && <span className="ml-2 rounded-full bg-warn-bg px-2 py-0.5 text-[11.5px] font-semibold text-warn-fg">Paid per use</span>}{t.credits && <span className="ml-2 rounded-full bg-ok-bg px-2 py-0.5 text-[11.5px] font-semibold text-ok-fg">Free daily credits</span>}</span>
          <span className="block text-[12.5px] text-muted">{(t.uses as string[]).map((u) => uses[u] ?? u).join(' · ') || 'Not used for anything yet'}</span>
          <span className={`mt-0.5 block text-[12.5px] font-medium ${toneCls[st.tone]}`}>{st.text}{t.added_by ? ` · added by ${t.added_by}` : ''}</span>
        </button>
        {t.how !== 'folder' && (
          <input type="checkbox" role="switch" aria-label={`Use ${t.name}`} checked={!!t.on} disabled={!!busy} onChange={toggle} className="mt-1 h-4 w-4" />
        )}
      </div>
      {open && (
        <div className="ml-8 mt-3 space-y-3 rounded-xl bg-canvas p-3 text-[13px]">
          {t.about && <p className="text-muted">{t.about}</p>}
          {t.paid && (
            <div className="rounded-lg border border-warn-fg/30 bg-warn-bg p-3 text-warn-fg">
              <p className="font-semibold">This costs money each time it's used.</p>
              {t.cost && <p className="mt-1">{t.cost}</p>}
              <label className="mt-2 flex items-center justify-between gap-3">
                <span>Stop using it after this much in a month (US dollars). Spent so far this month: ${Number(t.spent || 0).toFixed(2)}.</span>
                <input type="number" min={0} step={1} aria-label={`Monthly limit for ${t.name}`} value={limit} onChange={(e) => setLimit(e.target.value)}
                  onBlur={() => run('limit', () => put({ monthly_limit: Number(limit) || 0 }))} className="w-24 rounded-lg border border-line bg-surface px-2 py-1 text-right font-mono text-ink" />
              </label>
            </div>
          )}
          {t.how === 'flow' ? (
            <div className="space-y-3">
              <div className="rounded-lg border border-line bg-surface p-3">
                <p className="font-semibold">Each clip uses Flow credits, and you see the price first. Pictures for thumbnails use none.</p>
                {t.cost && <p className="mt-1 text-muted">{t.cost}</p>}
                <p className="mt-2 font-medium">Used today: {t.spent_today} of {t.daily_limit} credits{t.backup.ok ? `, and ${t.backup.spent_today} of ${t.daily_limit} on the second account` : ''}.</p>
                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <label className="flex flex-col">Credits a day, at most
                    <input type="number" min={0} step={1} aria-label="Flow credits a day" value={daily} onChange={(e) => setDaily(e.target.value)}
                      onBlur={() => run('daily', () => put({ daily_limit: Number(daily) || 0 }))} className={`${field} font-mono`} />
                  </label>
                  <label className="flex flex-col">Credits per clip, at most
                    <input type="number" min={0} step={1} aria-label="Flow credits per clip" value={perClip} onChange={(e) => setPerClip(e.target.value)}
                      onBlur={() => run('clip', () => put({ max_per_clip: Number(perClip) || 0 }))} className={`${field} font-mono`} />
                  </label>
                  <label className="flex flex-col">Picture quality
                    <select aria-label="Flow picture quality" value={t.resolution} disabled={!!busy} onChange={(e) => run('res', () => put({ resolution: e.target.value }))} className={field}>
                      <option value="720p">720p (sharper)</option>
                      <option value="360p">360p (about a third of the credits)</option>
                    </select>
                  </label>
                </div>
                <p className="mt-2 text-[12px] text-muted">A clip Flow prices above either limit is skipped and nothing is spent. Flow gives 50 free credits a day; the count starts again each morning.</p>
              </div>
              <div className="space-y-1">
                <p><strong>Before it can work:</strong> flow-mcp is installed in <span className="font-mono">~/flow-mcp</span> {t.installed ? <span className="text-ok-fg">(found)</span> : <span className="text-bad-fg">(not found on this computer)</span>}, and its Flow Chrome window is signed in to Google. Podcast Brain opens the project by itself. To sign in, double-click <strong>Flow Login</strong> on the Desktop.</p>
                <p className="text-muted">If that window is closed or signed out when a reel is made, the moment just keeps the speaker on screen and the reel is still made.</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button className={btn} disabled={!!busy || !t.installed} onClick={() => run('test', () => call(`/api/tools/${t.id}/test`, 'POST'))}>{busy === 'test' ? 'Checking Flow…' : 'Check Flow'}</button>
                <a href={t.get_key} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent-strong underline">Open Flow <ExternalLink size={13} /></a>
              </div>
              {t.check && (
                <p role="status" className={`flex items-center gap-1.5 ${t.check.ok ? 'text-ok-fg' : 'text-bad-fg'}`}>
                  {t.check.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}{t.check.text} <span className="text-muted">Checked {when(t.check.when)}.</span>
                </p>
              )}
              <div className="space-y-2 rounded-lg border border-line bg-surface p-3">
                <p className="font-semibold">Second Google account</p>
                <p className="text-muted">Used when the first one fails or has no credits left, and never before. The first one is then left alone until the next day. The second one has its own Flow window and its own credits.</p>
                <button className={btn} disabled={!!busy || !t.installed} onClick={() => run('backup', () => call('/api/tools/flow/backup', 'POST'))}>{t.backup.ok ? 'Sign in to another one' : 'Sign in to a second account'}</button>
                {t.backup.text && (
                  <p role="status" className={`flex items-center gap-1.5 ${t.backup.ok ? 'text-ok-fg' : 'text-muted'}`}>{t.backup.ok && <CheckCircle2 size={15} />}{t.backup.text}</p>
                )}
              </div>
            </div>
          ) : t.how === 'folder' ? (
            <div className="space-y-2">
              <p>This app has no way for Podcast Brain to talk to it directly, so you swap files through two folders:</p>
              <p className="flex items-start gap-2"><FolderOpen size={16} className="mt-0.5 shrink-0 text-muted" /><span><strong>Send to {t.name}:</strong> Podcast Brain puts files here for you to open in {t.name}.<span className="block break-all font-mono text-[11.5px] text-muted">{t.folders?.send}</span></span></p>
              <p className="flex items-start gap-2"><FolderOpen size={16} className="mt-0.5 shrink-0 text-muted" /><span><strong>Back from {t.name}:</strong> save what you make in {t.name} here, named by what it shows (for example <em>city-night.mp4</em>). Reels use it like your B-roll Library.<span className="block break-all font-mono text-[11.5px] text-muted">{t.folders?.back}</span></span></p>
            </div>
          ) : (<>
            {!t.ready_made && (
              <div className="space-y-1">
                <p>Claude reads this tool's API help pages and works out how to search it. Claude never sees the key.
                  {t.docs && <> Help pages: <a href={t.docs} target="_blank" rel="noreferrer" className="text-accent-strong underline">{t.docs}</a></>}</p>
                {t.setup?.state === 'done' && <p className="text-ok-fg">Set up {when(t.setup.when)}. It can find {(t.can as string[]).map((c) => (c === 'video' ? 'videos' : 'pictures')).join(' and ') || 'nothing yet'}.{t.setup.note ? ` ${t.setup.note}` : ''}</p>}
                {t.setup?.state === 'failed' && <p role="alert" className="text-bad-fg">Setting it up didn't work: {t.setup.why}</p>}
                <button className={btn} disabled={!!busy || t.setup?.state === 'working'} onClick={() => run('setup', () => call(`/api/tools/${t.id}/setup`, 'POST'))}>
                  {t.setup?.state === 'working' ? <><Loader2 size={14} className="mr-1 inline animate-spin" />Claude is reading the help pages…</> : t.setup?.state === 'done' ? 'Set it up again' : 'Set it up'}
                </button>
              </div>
            )}
            {t.no_key ? <p>No account or key needed: switch it on with the switch above to use it.</p> : <>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_200px]">
              <label>{t.has_key ? <>Key saved: <span className="font-mono">{t.key_hint}</span>. Paste a new one to replace it.</> : 'Paste the key'}
                <input type="password" autoComplete="off" spellCheck={false} aria-label={`Key for ${t.name}`} value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste key here" className={`${field} font-mono`} />
              </label>
              <label>Your name
                <input aria-label="Your name" value={who} onChange={(e) => setWho(e.target.value)} placeholder="So the team knows whose account" className={field} />
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button className={primary} disabled={!key.trim() || !!busy} onClick={saveKey}>{busy === 'key' ? 'Saving and testing…' : 'Save key and test'}</button>
              {t.has_key && <button className={btn} disabled={!!busy} onClick={() => run('test', () => call(`/api/tools/${t.id}/test`, 'POST'))}>{busy === 'test' ? 'Testing…' : 'Test'}</button>}
              {t.get_key && <a href={t.get_key} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent-strong underline">Where to get a key <ExternalLink size={13} /></a>}
            </div>
            {t.check && (
              <p role="status" className={`flex items-center gap-1.5 ${t.check.ok ? 'text-ok-fg' : 'text-bad-fg'}`}>
                {t.check.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}{t.check.text} <span className="text-muted">Checked {when(t.check.when)}.</span>
              </p>
            )}
            <p className="text-[12px] text-muted">The key stays on this computer only. It never goes into GitHub, the logs or the episode files, and only its last 4 characters are shown.</p>
            </>}
          </>)}
          {err && <p role="alert" className="text-bad-fg">{err}</p>}
          {(t.has_key || !t.ready_made) && (
            <button className="inline-flex items-center gap-1 text-[12.5px] text-bad-fg" disabled={!!busy}
              onClick={() => run('remove', () => call(`/api/tools/${t.id}`, 'DELETE'))}>
              <Trash2 size={13} />{t.ready_made ? 'Forget this key' : `Remove ${t.name}`}
            </button>
          )}
        </div>
      )}
    </div>
  )
}

function AddTool({ uses, onDone }: { uses: Record<string, string>; onDone: () => void }) {
  const [f, setF] = useState<R>({ name: '', how: 'api', docs: '', key: '', added_by: '', uses: ['broll_video', 'broll_image'], paid: false, cost: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = (p: R) => setF({ ...f, ...p })
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const t = await call('/api/tools', 'POST', f)
      if (t.how === 'api') await call(`/api/tools/${t.id}/setup`, 'POST')
      onDone()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="mt-3 space-y-3 rounded-xl border border-line p-4 text-[13px]" aria-label="Add another tool">
      <p className="text-[14px] font-semibold">Add another tool</p>
      <label className="block">What's it called?
        <input aria-label="Tool name" value={f.name} onChange={(e) => set({ name: e.target.value })} placeholder="For example Storyblocks, Envato, Runway, CapCut" className={field} />
      </label>
      <fieldset>
        <legend>How does it connect?</legend>
        <label className="mt-1 flex items-start gap-2"><input type="radio" name="how" checked={f.how === 'api'} onChange={() => set({ how: 'api' })} className="mt-1" />
          <span>It's a website or service with an API key<span className="block text-[12px] text-muted">Claude reads its API help pages and works out how to use it.</span></span></label>
        <label className="mt-1 flex items-start gap-2"><input type="radio" name="how" checked={f.how === 'folder'} onChange={() => set({ how: 'folder' })} className="mt-1" />
          <span>It's an app on this computer with no API<span className="block text-[12px] text-muted">Like CapCut or Premiere Pro. You swap files with it through two folders.</span></span></label>
      </fieldset>
      {f.how === 'api' && (<>
        <label className="block">Link to its API help pages
          <input aria-label="API help pages link" value={f.docs} onChange={(e) => set({ docs: e.target.value })} placeholder="https://…" className={field} />
        </label>
        <label className="block">Key (you can also add it later)
          <input type="password" autoComplete="off" aria-label="Key for the new tool" value={f.key} onChange={(e) => set({ key: e.target.value })} className={`${field} font-mono`} />
        </label>
      </>)}
      <fieldset>
        <legend>What should Podcast Brain use it for?</legend>
        <div className="mt-1 grid grid-cols-1 gap-1 sm:grid-cols-2">{Object.entries(uses).map(([k, label]) => (
          <label key={k} className="flex items-center gap-2"><input type="checkbox" checked={(f.uses as string[]).includes(k)}
            onChange={() => set({ uses: (f.uses as string[]).includes(k) ? (f.uses as string[]).filter((u) => u !== k) : [...f.uses, k] })} />{label}</label>
        ))}</div>
      </fieldset>
      <label className="flex items-center gap-2"><input type="checkbox" checked={f.paid} onChange={() => set({ paid: !f.paid })} />It costs money each time it's used</label>
      {f.paid && <label className="block">What does it cost?
        <input aria-label="What it costs" value={f.cost} onChange={(e) => set({ cost: e.target.value })} placeholder="For example: about $1 per clip" className={field} /></label>}
      <label className="block">Your name
        <input aria-label="Your name for the new tool" value={f.added_by} onChange={(e) => set({ added_by: e.target.value })} className={field} />
      </label>
      {err && <p role="alert" className="text-bad-fg">{err}</p>}
      <button className={primary} disabled={busy || !f.name.trim()} onClick={go}>{busy ? 'Adding…' : f.how === 'api' ? 'Add it and let Claude set it up' : 'Add it and make the folders'}</button>
    </div>
  )
}

/** Settings → Connected tools: the team's own accounts with stock, AI and editing tools, switched on as needed. */
export default function ConnectedTools() {
  const qc = useQueryClient()
  const [adding, setAdding] = useState(false)
  const q = useQuery({
    queryKey: ['tools'], queryFn: () => fetch('/api/tools').then((r) => r.json()),
    refetchInterval: (qq) => (((qq.state.data as R | undefined)?.tools ?? []).some((t: R) => t.setup?.state === 'working') ? 4000 : false),
  })
  const d = q.data as R | undefined
  const refresh = () => qc.invalidateQueries({ queryKey: ['tools'] })
  return (
    <section aria-label="Connected tools">
      <H2>Connected tools</H2>
      <Card>
        <p className="mb-1 text-[13px] text-muted">Tools the team has accounts with. Whoever has access pastes the key here once and switches the tool on; Podcast Brain then uses it when it makes reels. When a reel needs b-roll it looks in your B-roll Library first, then the tools switched on here, then free Wikimedia Commons. Only when nothing fits does an AI tool make a clip: Google Flow first (your free daily credits), then Veo (paid). If a tool stops working, it's skipped and the reel is still made.</p>
        {!d && <p className="text-[13px] text-muted">Loading…</p>}
        {d && <div className="divide-y divide-line">{(d.tools as R[]).map((t) => <ToolRow key={t.id} t={t} uses={d.uses} refresh={refresh} />)}</div>}
        {d && (adding ? <AddTool uses={d.uses} onDone={() => { setAdding(false); refresh() }} /> : (
          <button onClick={() => setAdding(true)} className={`${btn} mt-3 inline-flex items-center gap-1`}><Plus size={15} />Add another tool</button>
        ))}
      </Card>
    </section>
  )
}
