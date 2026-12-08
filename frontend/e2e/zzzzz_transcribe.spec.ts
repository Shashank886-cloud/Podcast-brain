// Version 2: automatic transcription (a stand-in for Whisper; see scripts/serve_scratch.sh). Runs last: it adds an episode.
import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

test('settings show transcription is ready and keep its choices', async ({ page }) => {
  await page.goto('/settings')
  const sec = page.getByRole('region', { name: 'Automatic transcription' })
  await expect(sec).toContainText('Ready')
  await expect(page.getByRole('switch', { name: 'Transcribe by itself' })).toBeChecked()
  await page.getByLabel('Names and words it should know').fill('Lavi, IMSuccess')
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Saved' })).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Names and words it should know')).toHaveValue('Lavi, IMSuccess')
})

test('an uploaded audio file is transcribed by itself and marked as a draft', async ({ page }) => {
  await page.goto('/new-episode')
  await page.getByLabel('Working title').fill('Transcription test episode')
  await page.getByRole('button', { name: 'Preview' }).click()
  await page.getByRole('button', { name: /Create EP_/ }).click()
  await expect(page).toHaveURL(/\/sources/)
  await expect(page.getByRole('status')).toContainText('the console writes a first draft')
  const ep = page.url().match(/EP_\d+/)![0]

  const dir = mkdtempSync(join(tmpdir(), 'pbaud-'))
  const aud = join(dir, 'talk.m4a')
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=duration=2', aud])
  await page.goto(`/ep/${ep}/media`)
  await page.getByLabel('File to upload').setInputFiles(aud)
  await page.getByText('Episode audio', { exact: true }).click()
  await page.getByRole('button', { name: 'Upload and check' }).click()
  await expect(page.getByRole('status')).toContainText('Transcribing it on this computer now', { timeout: 30000 })

  await page.goto(`/ep/${ep}/sources`)
  await expect(page.getByTestId('transcribe-done')).toContainText('Transcript ready', { timeout: 30000 })
  await expect(page.getByTestId('transcribe-done')).toContainText('1 part sounded unclear')
  await expect(page.getByText('talk - automatic transcript.txt').first()).toBeVisible()
  await expect(page.getByText('Not checked by a person yet')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Transcribe again' })).toBeVisible()
  await page.goto(`/ep/${ep}/run`)
  await expect(page.getByText(/Register the episode.s files/).first()).toBeVisible()
})

test('choosing your own transcript means nothing is transcribed until you change your mind', async ({ page }) => {
  await page.goto('/new-episode')
  await page.getByLabel('Working title').fill('Own transcript episode')
  await page.getByRole('button', { name: 'Preview' }).click()
  await page.getByRole('button', { name: /Create EP_/ }).click()
  await expect(page).toHaveURL(/\/sources/)
  const ep = page.url().match(/EP_\d+/)![0]
  const choice = page.getByRole('group', { name: 'Where the transcript comes from' })
  await choice.getByText("I'll add a transcript myself").click()
  await expect(page.getByRole('status')).toContainText('You chose to add it yourself')

  const dir = mkdtempSync(join(tmpdir(), 'pbaud-'))
  const aud = join(dir, 'talk.m4a')
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=duration=2', aud])
  await page.goto(`/ep/${ep}/media`)
  await page.getByLabel('File to upload').setInputFiles(aud)
  await page.getByText('Episode audio', { exact: true }).click()
  await page.getByRole('button', { name: 'Upload and check' }).click()
  await expect(page.getByRole('status')).toContainText('Imported talk.m4a', { timeout: 30000 })
  await expect(page.getByRole('status')).not.toContainText('Transcribing')

  await page.goto(`/ep/${ep}/sources`)
  await expect(page.getByTestId(/transcribe-/)).toHaveCount(0)
  await page.getByRole('group', { name: 'Where the transcript comes from' }).getByText('Write it automatically').click()
  await expect(page.getByTestId('transcribe-done')).toContainText('Transcript ready', { timeout: 30000 })
})
