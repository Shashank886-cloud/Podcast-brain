import { clsx } from 'clsx'
import { createContext, useContext, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { explain } from './glossary'
import { plain } from './labels'
import type { R } from './api'
import { useExpert } from './mode'

// ---------------------------------------------------------------- status colours

type Tone = 'ok' | 'warn' | 'bad' | 'none' | 'info'

const TONES: Record<string, Tone> = {
  PASS: 'ok', APPROVED: 'ok', ACCEPTED: 'ok', VERIFIED: 'ok', DONE: 'ok', AVAILABLE: 'ok',
  PASS_WITH_NOTES: 'warn', WARNING: 'warn', PARTIALLY_VERIFIED: 'warn', IN_PROGRESS: 'info', UNDER_REVIEW: 'info',
  PROVISIONAL: 'warn', NEEDS_MEDIA_CHECK: 'warn', MEDIUM: 'warn', HIGH: 'bad', ESCALATED: 'warn',
  REVISION_REQUIRED: 'bad', FAIL: 'bad', BLOCKED: 'bad', CRITICAL: 'bad', REJECTED: 'bad', ERROR: 'bad',
  CONTRADICTED: 'bad', UNVERIFIED: 'bad', DECLINED: 'bad', REVOKED: 'bad',
  NOT_EVALUATED: 'none', UNTIERED: 'none', NOT_CHECKED: 'none', NOT_RUN: 'none', DRAFT: 'none', LOW: 'none',
  NOT_REVIEWED: 'none', UNAVAILABLE: 'none', NOT_APPLICABLE: 'none', NOT_READY: 'none',
  A: 'ok', B: 'info', C: 'warn', D: 'bad',
}

const TONE_CLASS: Record<Tone, string> = {
  ok: 'bg-ok-bg text-ok-fg', warn: 'bg-warn-bg text-warn-fg', bad: 'bg-bad-bg text-bad-fg',
  none: 'bg-none-bg text-none-fg', info: 'bg-info-bg text-info-fg',
}

export function toneOf(v?: string | null): Tone {
  return (v && TONES[v]) || 'none'
}

/** Status chip: always a text label; colour only reinforces it. */
export function Status({ value, label, tone, title, className }: { value?: string | null; label?: ReactNode; tone?: Tone; title?: string; className?: string }) {
  const text = label ?? (value == null ? 'none' : plain(String(value)))
  const code = value && /^[A-Z0-9_]+$/.test(value) ? `Stored as ${value}` : undefined
  return (
    <span
      title={[title ?? explain(value ?? undefined), code].filter(Boolean).join(' · ') || undefined}
      className={clsx('inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-semibold tracking-wide', TONE_CLASS[tone ?? toneOf(value)], className)}
    >
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {text}
    </span>
  )
}

// ---------------------------------------------------------------- ID chips

const ID_ROUTES: [RegExp, (ep: string, id: string) => string][] = [
  [/^CLM_/, (ep, id) => `/ep/${ep}/claims/${id}`],
  [/^(REL|CAR|CMP|QTV)_/, (ep, id) => `/ep/${ep}/assets/${id}`],
  [/^OPP_/, (ep, id) => `/ep/${ep}/opportunities#${id}`],
  [/^SEG_/, (ep, id) => `/ep/${ep}/transcript#${id}`],
  [/^DEF-|^GAP-/, (ep, id) => `/ep/${ep}/logs?tab=defects#${id}`],
  [/^TSK_/, (ep, id) => `/ep/${ep}/tasks/${id}`],
]

export const EpContext = createContext<string>('')

export function IdChip({ id, link = true, className }: { id?: string | null; link?: boolean; className?: string }) {
  const ep = useContext(EpContext)
  const expert = useExpert()
  if (!id || !expert) return null   // Simple mode shows no record codes
  const cls = clsx('inline-flex items-center rounded-md border border-line bg-surface-2 px-1.5 py-px font-mono text-[11px] text-muted', className)
  const route = link && ep ? ID_ROUTES.find(([rx]) => rx.test(id)) : undefined
  if (route) return <Link to={route[1](ep, id)} className={clsx(cls, 'hover:border-accent hover:text-accent-strong')}>{id}</Link>
  return <span className={cls}>{id}</span>
}

export function IdList({ ids, empty = '—' }: { ids?: (string | null)[] | null; empty?: string }) {
  const list = (ids || []).filter(Boolean) as string[]
  const expert = useExpert()
  if (!expert && list.length) return null
  if (!list.length) return <span className="text-muted">{empty}</span>
  return <span className="inline-flex flex-wrap gap-1">{list.map((i) => <IdChip key={i} id={i} />)}</span>
}

// ---------------------------------------------------------------- layout primitives

export function Card({ children, className, ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={clsx('rounded-2xl border border-line bg-surface p-5 shadow-[0_1px_2px_rgba(32,33,42,0.04)]', className)} {...rest}>{children}</div>
}

export function PageHeader({ eyebrow, title, sub, right }: { eyebrow?: ReactNode; title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    <header className="mb-6 flex items-start justify-between gap-6">
      <div>
        {eyebrow && <div className="mb-1 text-[13px] text-muted">{eyebrow}</div>}
        <h1 className="font-display text-[28px] font-extrabold leading-tight tracking-tight">{title}</h1>
        {sub && <div className="mt-1.5 max-w-3xl text-[14.5px] text-muted">{sub}</div>}
      </div>
      {right}
    </header>
  )
}

export function H2({ children, right, id }: { children: ReactNode; right?: ReactNode; id?: string }) {
  return (
    <div className="mb-3 mt-8 flex items-end justify-between gap-4 first:mt-0" id={id}>
      <h2 className="font-display text-[17px] font-bold tracking-tight">{children}</h2>
      {right}
    </div>
  )
}

export function Field({ label, children, className }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={className}>
      <div className="mb-0.5 text-[11.5px] font-semibold uppercase tracking-wider text-muted">{label}</div>
      <div className="text-[14px]">{children ?? <span className="text-muted">—</span>}</div>
    </div>
  )
}

export function Empty({ title, next }: { title: string; next?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-line bg-surface-2 px-6 py-10 text-center">
      <div className="font-display font-semibold">{title}</div>
      {next && <div className="mt-1 text-sm text-muted">{next}</div>}
    </div>
  )
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <div className="animate-pulse py-16 text-center text-muted" role="status">{what}…</div>
}

export function ErrorBox({ error, what }: { error: unknown; what: string }) {
  return (
    <div role="alert" className="rounded-2xl border border-bad-fg/30 bg-bad-bg p-5 text-bad-fg">
      <div className="font-semibold">Couldn't load {what}.</div>
      <div className="mt-1 text-sm">{error instanceof Error ? error.message : String(error)}</div>
      <div className="mt-2 text-sm">Next step: check that the console's backend is running (it starts with the start script), then reload this page.</div>
    </div>
  )
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: ReactNode }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div role="tablist" className="mb-5 flex gap-1 border-b border-line">
      {tabs.map((t) => (
        <button
          key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={clsx('-mb-px border-b-2 px-3 py-2 text-[14px] font-medium transition-colors',
            value === t.key ? 'border-accent-strong text-accent-strong' : 'border-transparent text-muted hover:text-ink')}
        >{t.label}</button>
      ))}
    </div>
  )
}

export function Collapse({ summary, children, defaultOpen = false }: { summary: ReactNode; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div>
      <button aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center gap-1.5 text-[13px] font-medium text-accent-strong hover:underline">
        <span aria-hidden className={clsx('inline-block transition-transform', open && 'rotate-90')}>›</span>{summary}
      </button>
      <div className={clsx('mt-2', !open && 'hidden print:block')}>{children}</div>
    </div>
  )
}

export function Markdown({ children }: { children: string }) {
  return (
    <div className="prose-pb text-[14px] leading-relaxed [&_a]:text-accent-strong [&_a]:underline [&_code]:font-mono [&_code]:text-[12.5px] [&_h1]:mb-3 [&_h1]:font-display [&_h1]:text-xl [&_h1]:font-bold [&_h2]:mb-2 [&_h2]:mt-6 [&_h2]:font-display [&_h2]:text-lg [&_h2]:font-bold [&_h3]:mt-4 [&_h3]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_p]:my-2 [&_table]:my-3 [&_table]:w-full [&_table]:border-collapse [&_table]:text-[13px] [&_td]:border [&_td]:border-line [&_td]:px-2 [&_td]:py-1.5 [&_td]:align-top [&_th]:border [&_th]:border-line [&_th]:bg-surface-2 [&_th]:px-2 [&_th]:py-1.5 [&_th]:text-left">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
    </div>
  )
}

/** Inline **bold** rendering for carousel copy; everything else verbatim. */
export function Emphasis({ text }: { text?: string | null }) {
  if (!text) return null
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return <>{parts.map((p, i) => (p.startsWith('**') && p.endsWith('**') ? <strong key={i} className="font-extrabold">{p.slice(2, -2)}</strong> : <span key={i}>{p}</span>))}</>
}

/** Verbatim speaker text: never transliterated or translated. */
export function Verbatim({ text, className }: { text?: string | null; className?: string }) {
  if (!text) return <span className="text-muted">—</span>
  return <span lang="hi" className={clsx('deva whitespace-pre-wrap', className)}>{text}</span>
}

export function fmtMs(ms?: number | null) {
  if (ms == null) return null
  const s = Math.floor(ms / 1000)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
  return (h ? `${h}:${String(m).padStart(2, '0')}` : `${m}`) + `:${String(sec).padStart(2, '0')}`
}

export function speakerName(eid: R, id?: string | null) {
  if (!id) return null
  return (eid.speakers as R[]).find((s) => s.speaker_id === id)?.display_name || id
}

export function scoreOf(ref?: R | null): { total: number | null; tier: string | null } {
  if (!ref) return { total: null, tier: null }
  return { total: ref.total_score ?? null, tier: ref.selection_tier ?? null }
}

/** The authoritative scoring reference for the record's current version, if any. */
export function currentAuthoritative(rec: R): R | null {
  const refs = ((rec.scoring_references || []) as R[]).filter((r) => r.scoring_role === 'AUTHORITATIVE')
  return refs.find((r) => r.scored_object_version === rec.object_version) || null
}

export const QC_ONLY_GATES = ['MISREPRESENTATION', 'CLAIM_UNRESOLVED', 'CLAIM_UNREGISTERED', 'ATTRIBUTION_MISSING', 'SENSITIVITY_UNRESOLVED', 'CONTEXT_MISSING']

/** Plain text with record IDs turned into chips (DEF-006, CLM_0028, …). */
export function LinkIds({ text }: { text?: string | null }) {
  if (!text) return null
  const parts = text.split(/((?:DEF|GAP)-[A-Z0-9-]+|\b(?:CLM|REL|CAR|CMP|QTV|OPP|SEG)_\d{4}\b)/g)
  return <>{parts.map((p, i) => (i % 2 ? <IdChip key={i} id={p} /> : <span key={i}>{p}</span>))}</>
}

/** A stored code shown in plain words; the exact code is in the hover text. */
export function Plain({ code, className }: { code?: string | null; className?: string }) {
  if (code == null || code === '') return <span className="text-muted">—</span>
  return <span title={`Stored as ${code}`} className={className}>{plain(code)}</span>
}
