import { useEffect, useState } from 'react'
import { Download, Loader2 } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { get, post } from './api'
import { Card } from './ui'

interface Updates { on: boolean; build: number | null; version: string | null; available: { build: number; version: string; notes: string[] } | null; installing: boolean }

/**
 * "Update available", on the team's copies only (backend/app/updates.py). The update is already here and checked when this shows.
 * Pressing the button closes Podcast Brain, puts the update in and opens it again; this page waits for that and loads again.
 */
export default function UpdateNotice() {
  const { data, refetch } = useQuery({ queryKey: ['updates'], queryFn: () => get<Updates>('/api/updates'), refetchInterval: 5 * 60_000, staleTime: 60_000 })
  const [later, setLater] = useState<number | null>(null)
  const [from, setFrom] = useState<number | null>(null)      // the build that was open when the button was pressed
  const [problem, setProblem] = useState('')

  useEffect(() => {
    if (from === null) return
    let closed = false
    const t = setInterval(async () => {
      try {
        const now = await get<Updates>('/api/updates')
        if (now.build !== from) return window.location.reload()
        if (closed && !now.installing) {
          setFrom(null)
          setProblem("The update didn't go in, so you still have the version you had. Your work is safe. Send Shashank a photo of the update window.")
          void refetch()
        }
      } catch { closed = true }
    }, 2000)
    return () => clearInterval(t)
  }, [from, refetch])

  if (!data?.on) return null
  if (from !== null) return (
    <Card className="mb-5 border-accent" role="status">
      <div className="flex items-center gap-2 font-semibold"><Loader2 size={17} className="animate-spin" aria-hidden />Updating Podcast Brain</div>
      <p className="mt-1 text-[14px] text-muted">It closes and opens again by itself, usually within a few minutes. Leave this page and the update window open.</p>
    </Card>
  )
  const a = data.available
  if (!a || (later === a.build && !problem)) return null
  const go = async () => {
    setProblem('')
    try { await post('/api/updates/install'); setFrom(data.build) } catch (e) { setProblem((e as Error).message) }
  }
  return (
    <Card className="mb-5 border-accent" role="status">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <div className="font-semibold">Update available <span className="font-normal text-muted">({a.version})</span></div>
          <ul className="mt-1 list-disc pl-5 text-[14px]">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          <p className="mt-1.5 text-[13px] text-muted">Podcast Brain closes and opens again. Your clips, thumbnails and sign-ins stay as they are.</p>
          {problem && <p className="mt-2 text-[14px] text-bad-fg" role="alert">{problem}</p>}
        </div>
        <div className="flex shrink-0 gap-2">
          <button onClick={() => { setProblem(''); setLater(a.build) }} className="rounded-lg border border-line px-3.5 py-2 text-[13.5px] font-semibold hover:bg-surface-2">Later</button>
          <button onClick={go} className="inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-[13.5px] font-semibold text-on-accent hover:opacity-90"><Download size={15} aria-hidden />Update now</button>
        </div>
      </div>
    </Card>
  )
}
