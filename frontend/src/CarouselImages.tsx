import { useState } from 'react'
import { clsx } from 'clsx'
import { Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { Download, Images, RefreshCw } from 'lucide-react'
import { mediaUrl, post, useCarouselImages, type R } from './api'
import { useExpert } from './mode'

const DOT: Record<string, string> = { red: 'bg-stop', amber: 'bg-wait', green: 'bg-go' }

/** Ready-to-post carousel images: a still from the video for each slide, with the slide's words set on it. */
export default function CarouselImages({ ep, id }: { ep: string; id: string }) {
  const qc = useQueryClient()
  const expert = useExpert()
  const q = useCarouselImages(ep, id)
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [swap, setSwap] = useState<string | null>(null)
  if (!q.data) return null
  const c = q.data
  const style: string = c.style

  const act = async (what: string, body: R) => {
    setBusy(what); setErr(null)
    try { qc.setQueryData(['carousel-images', ep, id], await post<R>(`/api/episodes/${ep}/carousel-images/${id}`, body)) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }

  return (
    <section className="space-y-3" data-testid="carousel-images">
      <h2 className="font-display text-[18px] font-bold">Ready-to-post images</h2>
      {!c.made && (
        <div className="space-y-3 rounded-2xl bg-surface p-5 ring-1 ring-line">
          <p className="text-[15px]">Claude takes a still from the video at the moment each slide talks about, and sets the slide’s words on it. You get {c.slides.length} pictures at 1080 × 1350, in three looks.</p>
          {c.why_not && <p className="text-[14px] text-warn-fg">{c.why_not} <Link to={`/ep/${ep}/media`} className="font-semibold underline underline-offset-4">Go to Media</Link></p>}
          <button type="button" disabled={!c.can_make || !!busy} onClick={() => act('make', { do: 'make' })}
            className="pb-press inline-flex min-h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-[15px] font-bold text-on-accent disabled:opacity-50">
            <Images size={18} aria-hidden />{busy === 'make' ? `Taking stills and drawing ${c.slides.length} slides…` : 'Make the images'}
          </button>
        </div>
      )}
      {err && <p role="alert" className="text-[14px] text-bad-fg">{err}</p>}
      {c.made && (
        <>
          <ul className="space-y-1.5">
            {c.summary && <li className="flex items-start gap-2.5 text-[15px] font-semibold"><span aria-hidden className={clsx('mt-1.5 h-3 w-3 shrink-0 rounded-full', c.ready ? 'bg-go' : 'bg-stop')} />{c.summary}</li>}
            {c.notes.map((n: R) => <li key={n.text} className="flex items-start gap-2.5 text-[15px]"><span aria-hidden className={clsx('mt-1.5 h-3 w-3 shrink-0 rounded-full', DOT[n.tone])} />{n.text}</li>)}
          </ul>
          <div className="flex flex-wrap items-center gap-3">
            <div role="radiogroup" aria-label="Look" className="inline-flex rounded-full bg-track p-1">
              {c.styles.map((s: string) => (
                <button key={s} type="button" role="radio" aria-checked={s === style} onClick={() => act('style', { do: 'style', style: s })}
                  className={clsx('rounded-full px-4 py-1.5 text-[14px] font-semibold', s === style ? 'bg-surface shadow-sm' : 'text-muted')}>{s}</button>
              ))}
            </div>
            <a href={`/api/episodes/${ep}/carousel-images/${id}/zip?style=${style}`} className="pb-press inline-flex min-h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-[14px] font-bold text-on-accent">
              <Download size={16} aria-hidden />Download all ({style})
            </a>
            <button type="button" disabled={!!busy} onClick={() => act('make', { do: 'make' })} className="inline-flex min-h-10 items-center gap-1.5 px-2 text-[13.5px] font-semibold text-muted disabled:opacity-50">
              <RefreshCw size={15} aria-hidden className={busy === 'make' ? 'animate-spin' : ''} />{busy === 'make' ? 'Drawing…' : 'Draw again'}
            </button>
          </div>
          <ol className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4">
            {c.slides.map((s: R) => {
              const img = s.images[style]
              return (
                <li key={s.id} className="space-y-2" data-testid="carousel-slide">
                  {img && <a href={mediaUrl(ep, img)} target="_blank" rel="noreferrer"><img src={mediaUrl(ep, img)} alt={`Slide ${s.n}: ${s.headline}`} className="aspect-[4/5] w-full rounded-xl object-cover ring-1 ring-line" loading="lazy" /></a>}
                  <div className="flex items-center justify-between gap-2 text-[13px] text-muted">
                    <span>Slide {s.n}{s.candidates[s.pick] ? ` · ${s.candidates[s.pick].at}` : ''}</span>
                    {s.candidates.length > 1 && <button type="button" onClick={() => setSwap(swap === s.id ? null : s.id)} aria-expanded={swap === s.id}
                      className="font-semibold text-accent-strong underline-offset-4 hover:underline">Swap picture</button>}
                  </div>
                  {swap === s.id && (
                    <div className="pb-rise grid grid-cols-3 gap-1.5" role="group" aria-label={`Pictures for slide ${s.n}`}>
                      {s.candidates.map((k: R, i: number) => (
                        <button key={k.path} type="button" disabled={!!busy} aria-pressed={i === s.pick} onClick={() => act('pick', { do: 'pick', slide_id: s.id, still: i })}
                          className={clsx('overflow-hidden rounded-lg ring-2', i === s.pick ? 'ring-accent-strong' : 'ring-transparent hover:ring-line')}>
                          <img src={mediaUrl(ep, k)} alt={`Still at ${k.at}`} className="aspect-video w-full object-cover" />
                          <span className="block text-[11.5px] text-muted">{k.at}{i === s.pick ? ' · in use' : ''}</span>
                        </button>
                      ))}
                    </div>
                  )}
                  {s.checks.map((k: R) => <p key={k.text} className="flex items-start gap-2 text-[13px]"><span aria-hidden className={clsx('mt-1 h-2.5 w-2.5 shrink-0 rounded-full', DOT[k.tone])} />{k.text}</p>)}
                </li>
              )
            })}
          </ol>
          <p className="text-[13px] text-muted">Saved in the episode’s {expert ? <span className="font-mono">{c.folder}</span> : 'Final Deliverables folder, under Carousel images'}.</p>
        </>
      )}
    </section>
  )
}
