import { clsx } from 'clsx'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

/**
 * Simple mode is what the team sees: plain sentences, no record codes, a short menu.
 * Expert mode brings back every page, code and log. The choice is kept per browser.
 */
export type Mode = 'simple' | 'expert'

const ModeContext = createContext<{ mode: Mode; setMode: (m: Mode) => void }>({ mode: 'simple', setMode: () => {} })

function stored(): Mode {
  try { return localStorage.getItem('pb-mode') === 'expert' ? 'expert' : 'simple' } catch { return 'simple' }
}

export function ModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(stored)
  useEffect(() => {
    try { localStorage.setItem('pb-mode', mode) } catch { /* private window */ }
    document.documentElement.dataset.mode = mode
  }, [mode])
  return <ModeContext.Provider value={{ mode, setMode }}>{children}</ModeContext.Provider>
}

export const useMode = () => useContext(ModeContext)
export const useExpert = () => useContext(ModeContext).mode === 'expert'

export function ModeSwitch() {
  const { mode, setMode } = useMode()
  const opt = (m: Mode, label: string, hint: string) => (
    <button
      type="button" aria-pressed={mode === m} title={hint} onClick={() => setMode(m)}
      className={clsx('min-h-9 rounded-full px-4 text-[13.5px] font-semibold transition-all duration-200',
        mode === m ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink')}
    >{label}</button>
  )
  return (
    <div role="group" aria-label="View mode" className="inline-flex rounded-full bg-track p-1" data-testid="mode-switch">
      {opt('simple', 'Simple', 'Plain words and only what needs doing')}
      {opt('expert', 'Expert', 'Every page, record code and log')}
    </div>
  )
}

/** An error as Simple mode shows it: no record codes, rule numbers or document references (Shashank, 2026-12-10). */
export function plainError(text: string, expert = false): string {
  if (expert) return text
  const t = text
    .replace(/\s*\(?\b[A-Z]{2,4}_\d{3,4}\b\)?/g, '')
    .replace(/\s*\(?Doc(ument)?s? \d+[^.;)]*\)?/g, '')
    .replace(/\s*\(?rules? \d+[^.;)]*\)?/gi, '')
    .replace(/\s+([.,;:])/g, '$1').replace(/\s{2,}/g, ' ').trim()
  if (!t || /\b[A-Z]+_[A-Z_]+\b/.test(t) || /\bv\d+\b/.test(t))
    return "This couldn't go through yet. Wait a minute and try again; if it still doesn't work, tell Claude what you pressed."
  return t
}
