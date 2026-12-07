// Version 1 screens: Settings, auto-run, Media upload and player, Task detail. Runs after zzz_run (EP_0002 has v0002).
import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

test('settings: switch a step kind on, pick a model, set a cap', async ({ page }) => {
  await page.goto('/settings')
  await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible()
  await page.getByRole('switch', { name: /Register the files/ }).check()
  await page.getByLabel('Model for Input Manager').selectOption('claude-haiku-5-5')
  await page.getByLabel('Token cap per episode').fill('5000000')
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('status')).toContainText('Saved')
  await page.reload()
  await expect(page.getByLabel('Model for Input Manager')).toHaveValue('claude-haiku-5-5')
  await expect(page.getByRole('switch', { name: /Register the files/ })).toBeChecked()
})

test('auto-run: start, see what it waits for, pause', async ({ page }) => {
  await page.goto('/ep/EP_0002/run')
  const panel = page.getByLabel('Auto-run')
  await expect(panel).toContainText('Auto-run is off')
  await panel.getByRole('button', { name: 'Start auto-run' }).click()
  await expect(panel).toContainText('Auto-run is on')
  // the next step is transcript work, which is switched off in Settings: it waits for the editor
  await expect(panel).toContainText(/Waiting for you/, { timeout: 20000 })
  await panel.getByRole('button', { name: 'Pause' }).click()
  await expect(panel).toContainText('Auto-run is off')
})

test('media: upload a video, see it checked, play it', async ({ page }) => {
  const dir = mkdtempSync(join(tmpdir(), 'pbvid-'))
  const vid = join(dir, 'episode_clip.mp4')
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=duration=2:size=320x180:rate=25', '-f', 'lavfi', '-i', 'sine=duration=2', '-shortest', vid])
  await page.goto('/ep/EP_0002/media')
  await page.getByLabel('File to upload').setInputFiles(vid)
  await page.getByRole('button', { name: 'Upload and check' }).click()
  await expect(page.getByRole('status')).toContainText('Imported episode_clip.mp4', { timeout: 30000 })
  await expect(page.getByText('episode_clip.mp4').first()).toBeVisible()
  await expect(page.getByText(/not registered yet/).first()).toBeVisible()
  const player = page.getByLabel('Player: episode_clip.mp4')
  await expect(player).toBeVisible()
  await expect.poll(() => player.evaluate((v: HTMLVideoElement) => v.readyState), { timeout: 15000 }).toBeGreaterThan(0)
  // the engine now wants the Input Manager to register it
  await page.goto('/ep/EP_0002/run')
  await expect(page.getByText(/Register the episode.s files/).first()).toBeVisible()
})

test('task detail: replies, package and reports of a task', async ({ page }) => {
  await page.goto('/ep/EP_0001/tasks/TSK_0020')
  await expect(page.getByRole('heading', { name: /TSK_0020/ })).toBeVisible()
  await expect(page.getByText('Reel Intelligence').first()).toBeVisible()
  await expect(page.getByText('reply_01.md').first()).toBeVisible()
  await page.getByRole('tab', { name: /Package sent/ }).click()
  await expect(page.getByText('Task starter', { exact: true })).toBeVisible()
  await page.getByRole('tab', { name: /Reports and SYNC/ }).click()
  await expect(page.getByText(/proposal_report\.md/).first()).toBeVisible()
})
