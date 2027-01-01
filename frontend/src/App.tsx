import { clsx } from 'clsx'
import { useEffect, useRef, useState } from 'react'
import { NavLink, Navigate, Outlet, Route, Routes, useLocation, useMatch, useNavigate, useSearchParams } from 'react-router-dom'
import {
  BookOpenText, CheckCheck, CloudDownload, ClipboardList, GalleryHorizontal, Scissors, FileSearch, Home as HomeIcon, Inbox, Layers, Moon, ScrollText, Search, Play,
  ShieldCheck, Sparkles, Sun, Workflow, Clapperboard, Settings as SettingsIcon, ListChecks, Film, Image as ImageIcon,
} from 'lucide-react'
import { useEpisodes, useInbox, useTodo } from './api'
import { EpContext } from './ui'
import Home from './pages/Home'
import Overview from './pages/Overview'
import Transcript from './pages/Transcript'
import Opportunities from './pages/Opportunities'
import Assets, { AssetDetail } from './pages/Assets'
import Claims from './pages/Claims'
import InboxPage from './pages/Inbox'
import Logs from './pages/Logs'
import Validation from './pages/Validation'
import SearchPage from './pages/Search'
import ReviewPack from './pages/ReviewPack'
import Sources from './pages/Sources'
import NewEpisode from './pages/NewEpisode'
import RunPage from './pages/Run'
import SettingsPage from './pages/Settings'
import TaskDetail from './pages/TaskDetail'
import MediaPage from './pages/Media'
import Todo from './pages/Todo'
import Review from './pages/Review'
import CarouselCompilations from './pages/CarouselCompilations'
import ClipCovers from './pages/ClipCovers'
import Carousels from './pages/Carousels'
import ReelsCutter from './pages/ReelsCutter'
import Compilations from './pages/Compilations'
import ClipCoversLearned from './pages/ClipCoversLearned'
import { episodeName } from './pages/Home'
import { ModeSwitch, useExpert } from './mode'
import UpdateNotice from './UpdateNotice'
import { SharingWatch } from './Sharing'

function Logo() {
  return (
    <div className="flex items-center gap-2 px-2">
      <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden>
        <g fill="var(--pb-accent)"><rect x="4" y="12" width="3.5" height="8" rx="1.75" /><rect x="10" y="7" width="3.5" height="18" rx="1.75" /><rect x="16" y="3" width="3.5" height="26" rx="1.75" /><rect x="22" y="9" width="3.5" height="14" rx="1.75" /></g>
      </svg>
      <span className="font-display text-[15px] font-extrabold tracking-tight">Podcast Brain</span>
    </div>
  )
}

function NavItem({ to, icon: Icon, children, end, badge }: { to: string; icon: typeof HomeIcon; children: React.ReactNode; end?: boolean; badge?: number }) {
  return (
    <NavLink
      to={to} end={end}
      className={({ isActive }) => clsx('flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13.5px] font-medium transition-colors',
        isActive ? 'bg-accent-soft text-accent-strong' : 'text-muted hover:bg-surface-2 hover:text-ink')}
    >
      <Icon size={16} aria-hidden />
      <span className="flex-1">{children}</span>
      {badge ? <span className="rounded-full bg-accent-strong px-1.5 text-[11px] font-semibold text-on-accent">{badge}<span className="sr-only"> items</span></span> : null}
    </NavLink>
  )
}

function EpisodeNav({ ep }: { ep: string }) {
  const inbox = useInbox(ep)
  const todo = useTodo(ep)
  const expert = useExpert()
  const base = `/ep/${ep}`
  if (!expert) return (
    <div className="mt-1 space-y-0.5 border-l border-line pl-2 ml-3">
      <NavItem to={base} end icon={ListChecks} badge={todo.data?.jobs.length}>To-do</NavItem>
      <NavItem to={`${base}/review`} icon={Layers}>Pieces</NavItem>
      <NavItem to={`${base}/opportunities`} icon={Sparkles}>Ideas</NavItem>
      <NavItem to={`${base}/transcript`} icon={BookOpenText}>Transcript</NavItem>
      <NavItem to={`${base}/sources`} icon={CloudDownload}>Files</NavItem>
      <NavItem to={`${base}/media`} icon={Clapperboard}>Media</NavItem>
    </div>
  )
  return (
    <div className="mt-1 space-y-0.5 border-l border-line pl-2 ml-3">
      <NavItem to={`${base}/todo`} icon={ListChecks} badge={todo.data?.jobs.length}>To-do</NavItem>
      <NavItem to={base} end icon={Workflow}>Pipeline</NavItem>
      <NavItem to={`${base}/run`} icon={Play}>Run</NavItem>
      <NavItem to={`${base}/sources`} icon={CloudDownload}>Sources</NavItem>
      <NavItem to={`${base}/media`} icon={Clapperboard}>Media</NavItem>
      <NavItem to={`${base}/transcript`} icon={BookOpenText}>Transcript</NavItem>
      <NavItem to={`${base}/opportunities`} icon={Sparkles}>Opportunities</NavItem>
      <NavItem to={`${base}/assets`} icon={Layers}>Asset review</NavItem>
      <NavItem to={`${base}/claims`} icon={FileSearch}>Claims</NavItem>
      <NavItem to={`${base}/inbox`} icon={Inbox} badge={inbox.data?.length}>Decisions inbox</NavItem>
      <NavItem to={`${base}/logs`} icon={ScrollText}>Logs</NavItem>
      <NavItem to={`${base}/validation`} icon={ShieldCheck}>Validation</NavItem>
    </div>
  )
}

function SearchBox() {
  const nav = useNavigate()
  const loc = useLocation()
  const [sp] = useSearchParams()
  const [q, setQ] = useState(loc.pathname === '/search' ? sp.get('q') || '' : '')
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      const typing = t.isContentEditable || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || (t.tagName === 'INPUT' && !['checkbox', 'radio', 'button', 'submit'].includes((t as HTMLInputElement).type))
      if (e.key === '/' && !typing) { e.preventDefault(); ref.current?.focus() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <form role="search" className="mt-5" onSubmit={(e) => { e.preventDefault(); if (q.trim()) nav(`/search?q=${encodeURIComponent(q.trim())}`) }}>
      <label className="flex items-center gap-2 rounded-lg border border-line bg-canvas px-2.5 py-1.5 focus-within:border-accent-strong focus-within:ring-2 focus-within:ring-accent-strong/30">
        <Search size={15} className="shrink-0 text-muted" aria-hidden />
        <span className="sr-only">Search everything</span>
        <input ref={ref} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search everything" data-noring className="w-full min-w-0 bg-transparent text-[13px] outline-none" />
        <kbd className="rounded border border-line px-1 font-mono text-[10.5px] text-muted" title="Press / to jump here">/</kbd>
      </label>
    </form>
  )
}

function useTheme() {
  // Follows the computer's light or dark setting until someone picks one here.
  const [dark, setDark] = useState(() => {
    const saved = localStorage.getItem('pb-theme')
    return saved ? saved === 'dark' : window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false
  })
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    localStorage.setItem('pb-theme', dark ? 'dark' : 'light')
  }, [dark])
  return [dark, setDark] as const
}

function Shell() {
  const ep = useMatch('/ep/:ep/*')?.params.ep
  const episodes = useEpisodes()
  const [dark, setDark] = useTheme()
  const expert = useExpert()
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-line bg-surface px-3 py-5" aria-label="Main navigation">
        <Logo />
        <SearchBox />
        <nav className="mt-4 flex-1 space-y-0.5 overflow-y-auto">
          <NavItem to="/" end icon={HomeIcon}>Home</NavItem>
          <NavItem to="/compilations" icon={Film}>Compilations</NavItem>
          <NavItem to="/clip-covers" icon={ImageIcon}>Clip covers</NavItem>
          <NavItem to="/carousels" icon={GalleryHorizontal}>Carousel Engine</NavItem>
          <NavItem to="/reels-cutter" icon={Scissors}>Reels Cutter</NavItem>
          <div className="px-2.5 pb-1 pt-4 text-[11px] font-semibold uppercase tracking-wider text-muted">Episodes</div>
          {episodes.data?.map((e) => (
            <div key={e.episode_id}>
              <NavItem to={`/ep/${e.episode_id}`} icon={ClipboardList}>
                {expert ? <span className="font-mono text-[12.5px]">{e.episode_id}</span> : episodeName(e)}
              </NavItem>
              {ep === e.episode_id && <EpisodeNav ep={ep} />}
            </div>
          ))}
        </nav>
        <div className="space-y-2 border-t border-line pt-3">
          <NavItem to="/settings" icon={SettingsIcon}>Settings</NavItem>
          <button onClick={() => setDark(!dark)} className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13.5px] font-medium text-muted hover:bg-surface-2 hover:text-ink">
            {dark ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />} {dark ? 'Light theme' : 'Dark theme'}
          </button>
          {expert && <div className="flex items-center gap-2 px-2.5 text-[12px] text-muted"><CheckCheck size={14} aria-hidden /> Changes need preview + confirm</div>}
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-10 pb-10 pt-5">
        <div className="no-print mx-auto mb-4 flex max-w-[1200px] justify-end"><ModeSwitch /></div>
        <div className="mx-auto max-w-[1200px]">
          <UpdateNotice />
          <SharingWatch />
          <EpContext.Provider value={ep || ''}>
            <Outlet />
          </EpContext.Provider>
        </div>
      </main>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Home />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="new-episode" element={<NewEpisode />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="compilations" element={<Compilations />} />
        <Route path="clip-covers" element={<ClipCovers />} />
        <Route path="clip-covers/learned" element={<ClipCoversLearned />} />
        <Route path="carousels" element={<Carousels />} />
        <Route path="carousels/compilations" element={<CarouselCompilations />} />
        <Route path="carousels/learned" element={<ClipCoversLearned of="carousels" />} />
        <Route path="reels-cutter" element={<ReelsCutter />} />
        <Route path="reels-cutter/learned" element={<ClipCoversLearned of="reels" />} />
        <Route path="ep/:ep" element={<Shell2 />}>
          <Route index element={<EpisodeStart />} />
          <Route path="pipeline" element={<Overview />} />
          <Route path="todo" element={<Todo />} />
          <Route path="review" element={<Review />} />
          <Route path="review/:id" element={<Review />} />
          <Route path="transcript" element={<Transcript />} />
          <Route path="opportunities" element={<Opportunities />} />
          <Route path="assets" element={<Assets />} />
          <Route path="assets/:id" element={<AssetDetail />} />
          <Route path="run" element={<RunPage />} />
          <Route path="tasks/:id" element={<TaskDetail />} />
          <Route path="media" element={<MediaPage />} />
          <Route path="sources" element={<Sources />} />
          <Route path="review-pack" element={<ReviewPack />} />
          <Route path="claims" element={<Claims />} />
          <Route path="claims/:id" element={<Claims />} />
          <Route path="inbox" element={<InboxPage />} />
          <Route path="logs" element={<Logs />} />
          <Route path="validation" element={<Validation />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

/** An episode opens on the to-do list in Simple mode and on the pipeline in Expert mode. */
function EpisodeStart() {
  return useExpert() ? <Overview /> : <Todo />
}

function Shell2() {
  return <Outlet />
}
