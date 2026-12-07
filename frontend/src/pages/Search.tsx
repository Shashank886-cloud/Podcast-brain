import { Link, useSearchParams } from 'react-router-dom'
import { useSearch, type R } from '../api'
import { Empty, ErrorBox, IdChip, Loading, PageHeader, Verbatim } from '../ui'

/** Highlight each query word inside the text, without changing the text itself. */
function Highlight({ text, words }: { text: string; words: string[] }) {
  if (!words.length) return <Verbatim text={text} />
  const rx = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'giu')
  const parts = text.split(rx)
  return (
    <span lang="hi" className="deva">
      {parts.map((p, i) => (i % 2 ? <mark key={i} className="rounded bg-accent-soft px-0.5 text-ink">{p}</mark> : <span key={i}>{p}</span>))}
    </span>
  )
}

export default function SearchPage() {
  const [sp] = useSearchParams()
  const q = (sp.get('q') || '').trim()
  const res = useSearch(q)
  const words = q.split(/\s+/).filter(Boolean)
  return (
    <div>
      <PageHeader eyebrow="Search" title={q ? `Results for “${q}”` : 'Search'}
        sub="Searches every piece, idea, claim, flag, quote, transcript segment and log entry. Every word you type must appear. Text is matched exactly as stored, in Hindi, Hinglish or English." />
      {!q && <Empty title="Type something in the search box on the left." next="Try a word from the episode, a speaker's name, or an ID such as CLM_0028." />}
      {q && res.isLoading && <Loading what="Searching" />}
      {q && res.error && <ErrorBox error={res.error} what="search results" />}
      {res.data && res.data.total === 0 && <Empty title={`Nothing matches “${q}”.`} next="Try fewer or shorter words. Hindi words only match when written the same way as in the transcript." />}
      {res.data && res.data.total > 0 && (
        <p className="mb-4 text-[13px] text-muted" aria-live="polite">{res.data.total} match{res.data.total === 1 ? '' : 'es'}</p>
      )}
      <div className="space-y-8">
        {(res.data?.groups || []).map((g: R) => (
          <section key={g.label} aria-label={g.label}>
            <h2 className="mb-2 font-display text-[16px] font-bold">{g.label} <span className="font-normal text-muted">({g.total})</span></h2>
            <div className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
              {g.items.map((it: R, i: number) => (
                <Link key={`${it.id}-${i}`} to={it.href} className="block px-4 py-3 hover:bg-surface-2">
                  <div className="flex flex-wrap items-center gap-2">
                    {it.id && <IdChip id={it.id} link={false} />}
                    <span className="text-[14px] font-semibold"><Verbatim text={it.title} /></span>
                  </div>
                  {it.snippet && <div className="mt-1 text-[13px] text-muted"><Highlight text={it.snippet} words={words} /></div>}
                </Link>
              ))}
              {g.total > g.items.length && <div className="px-4 py-2 text-[12.5px] text-muted">Showing the first {g.items.length} of {g.total}. Add another word to narrow it down.</div>}
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}
