import { useQuery } from '@tanstack/react-query'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type R = Record<string, any>

export async function get<T>(url: string): Promise<T> {
  const res = await fetch(url)
  if (!res.ok) {
    let detail = ''
    try { detail = (await res.json()).detail } catch { /* not JSON */ }
    throw new Error(detail || `${res.status} ${res.statusText} for ${url}`)
  }
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('application/json') ? res.json() : res.text()) as Promise<T>
}

export async function post<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, { method: 'POST', ...(body !== undefined ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) })
  if (!res.ok) {
    let detail = ''
    try { detail = (await res.json()).detail } catch { /* not JSON */ }
    throw new Error(detail || `${res.status} ${res.statusText}`)
  }
  return res.json()
}

/** A file as it is, for the uploads that read the request's body. */
export async function send<T>(url: string, file: File): Promise<T> {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file })
  if (!res.ok) {
    let detail = ''
    try { detail = (await res.json()).detail } catch { /* not JSON */ }
    throw new Error(detail || `${res.status} ${res.statusText}`)
  }
  return res.json()
}

export async function put<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!res.ok) {
    let detail = ''
    try { detail = (await res.json()).detail } catch { /* not JSON */ }
    throw new Error(detail || `${res.status} ${res.statusText}`)
  }
  return res.json()
}

export interface EpisodeSummary {
  episode_id: string
  title: string | null
  podcast_name: string | null
  speakers: { speaker_id: string; display_name: string | null; role: string | null }[]
  original_language: string | null
  languages_present: string[] | null
  source_type: string | null
  eid_version: number
  processing_status: string | null
  validation: Record<string, number> | null
  known_errors: string[]
  validation_error: string | null
  open_tasks: string[]
  task_count: number
  inbox_count: number
  workspace_revision: number | null
  manifest_ok: boolean
  asset_counts: Record<string, number>
  accepted_assets: string[]
}

const long = { staleTime: 60_000 }

export const useEpisodes = () => useQuery({ queryKey: ['episodes'], queryFn: () => get<EpisodeSummary[]>('/api/episodes'), ...long })
export const useEpisode = (ep: string) => useQuery({ queryKey: ['episode', ep], queryFn: () => get<EpisodeSummary>(`/api/episodes/${ep}`), ...long })
export const useEid = (ep: string) => useQuery({ queryKey: ['eid', ep], queryFn: () => get<R>(`/api/episodes/${ep}/eid`), ...long })
export const usePipeline = (ep: string) => useQuery({ queryKey: ['pipeline', ep], queryFn: () => get<R>(`/api/episodes/${ep}/pipeline`), ...long })
export const useValidation = (ep: string) => useQuery({ queryKey: ['validation', ep], queryFn: () => get<R>(`/api/episodes/${ep}/validation`), ...long })
export const useInbox = (ep: string) => useQuery({ queryKey: ['inbox', ep], queryFn: () => get<R[]>(`/api/episodes/${ep}/inbox`), ...long })
// Polls every 3 s while something is happening, every 30 s otherwise (so a run started elsewhere shows up).
export const useActivity = (ep: string) => useQuery({ queryKey: ['activity', ep], queryFn: () => get<R>(`/api/episodes/${ep}/activity`),
  refetchInterval: (q) => { const d = q.state.data as R | undefined; return (d?.now && !d.now.paused) || d?.auto_on ? 3000 : 30_000 } })
export const usePeople = (ep: string) => useQuery({ queryKey: ['people', ep], queryFn: () => get<R>(`/api/episodes/${ep}/people`), ...long })
export const usePieces = (ep: string) => useQuery({ queryKey: ['pieces', ep], queryFn: () => get<R>(`/api/episodes/${ep}/pieces`), ...long })
export const useTodo = (ep: string) => useQuery({ queryKey: ['todo', ep], queryFn: () => get<R>(`/api/episodes/${ep}/todo`), ...long })
export const useReview = (ep: string, id: string) => useQuery({ queryKey: ['review', ep, id], queryFn: () => get<R>(`/api/episodes/${ep}/review/${id}`), ...long,
  // while a video is being cut, keep its bar moving
  refetchInterval: (q) => ((q.state.data as R | undefined)?.all?.some((x: R) => x.making) ? 4000 : false) })
export const useDecisionLog = (ep: string) => useQuery({ queryKey: ['decisions', ep], queryFn: () => get<string>(`/api/episodes/${ep}/logs/decisions`), ...long })
export const useDefects = (ep: string) => useQuery({ queryKey: ['defects', ep], queryFn: () => get<R[]>(`/api/episodes/${ep}/logs/defects`), ...long })
export const useWorkspaceHistory = () => useQuery({ queryKey: ['wshistory'], queryFn: () => get<R>('/api/workspace/history'), ...long })
export const useSearch = (q: string) =>
  useQuery({ queryKey: ['search', q], queryFn: () => get<R>(`/api/search?q=${encodeURIComponent(q)}`), enabled: q.trim().length > 0, ...long })
export const useImports = (ep: string) =>
  useQuery({
    queryKey: ['imports', ep], queryFn: () => get<R>(`/api/episodes/${ep}/imports`),
    refetchInterval: (q) => ((q.state.data?.jobs as R[] | undefined)?.some((j) => j.status === 'downloading' || j.status === 'checking') ? 700 : false),
  })
export const useTranscriptions = (ep: string) =>
  useQuery({
    queryKey: ['transcriptions', ep], queryFn: () => get<R>(`/api/episodes/${ep}/transcriptions`),
    refetchInterval: (q) => ((q.state.data?.jobs as R[] | undefined)?.some((j) => j.status === 'waiting' || j.status === 'running') ? 1500 : false),
  })
export const useObjectHistory = (ep: string, id: string) =>
  useQuery({ queryKey: ['objhist', ep, id], queryFn: () => get<R[]>(`/api/episodes/${ep}/objects/${id}/history`), ...long })

/** Index every record in the EID by its ID, so any ID chip can be resolved. */
export function indexEid(eid: R) {
  const idx = new Map<string, { coll: string; rec: R }>()
  const idFields: Record<string, string> = {
    source_assets: 'asset_id', speakers: 'speaker_id', transcript_versions: 'transcript_version_id',
    transcript_segments: 'segment_id', topics: 'topic_id', stories: 'story_id', insights: 'insight_id',
    quotes: 'quote_id', quote_versions: 'quote_version_id', factual_claims: 'claim_id', sensitivity_flags: 'flag_id',
    content_opportunities: 'opportunity_id', cuts: 'cut_id', reels: 'reel_id', carousels: 'carousel_id',
    slides: 'slide_id', compilations: 'compilation_id', distribution_assets: 'distribution_asset_id',
    qc_records: 'qc_id', approvals: 'approval_id', production_tasks: 'production_task_id',
    dependencies: 'dependency_id', activity_log: 'activity_id',
  }
  for (const [coll, f] of Object.entries(idFields)) {
    for (const rec of (eid[coll] as R[] | undefined) || []) idx.set(rec[f], { coll, rec })
  }
  for (const s of eid.conversation_map?.sections || []) idx.set(s.map_section_id, { coll: 'map_sections', rec: s })
  return idx
}

/** Where each piece, cut, slide and opportunity sits in the episode (start and end times). */
export const useTimings = (ep: string) =>
  useQuery({ queryKey: ['timings', ep], queryFn: () => get<Record<string, TimeSpanData>>(`/api/episodes/${ep}/timings`), ...long })

export interface TimeRange { start_ms: number; end_ms: number | null; end_guessed: boolean; provisional: boolean; segment_ids: string[]; from: 'cut' | 'segments' }
export interface TimeSpanData {
  id: string; ranges: TimeRange[]; first_ms: number | null; last_ms: number | null; untimed_segment_ids: string[]
  segment_ids: string[]; timed: boolean; approx: boolean; parts?: TimeSpanData[]
}
export const useCarouselImages = (ep: string, id: string, enabled = true) =>
  useQuery({ queryKey: ['carousel-images', ep, id], queryFn: () => get<R>(`/api/episodes/${ep}/carousel-images/${id}`), enabled, ...long })
export const mediaUrl = (ep: string, f: R) =>
  `/api/episodes/${ep}/media-file?path=${encodeURIComponent(f.path)}${f.v ? `&v=${f.v}` : ''}`
