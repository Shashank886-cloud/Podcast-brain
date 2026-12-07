// Runs last: it adds an episode and a checkpoint to the shared scratch workspace.
import { expect, test } from '@playwright/test'

test('new episode, then a transcript from a Google Drive link', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: /Start a new episode/ }).click()
  await page.getByLabel('Working title').fill('Browser test episode')
  await page.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByLabel('Preview')).toContainText('Nothing has been written yet')
  await page.getByRole('button', { name: /Create EP_0002/ }).click()
  await expect(page).toHaveURL(/\/ep\/EP_0002\/sources/)
  await expect(page.getByRole('status')).toContainText('Waiting for a transcript')

  const form = page.getByRole('form', { name: 'Add from Google Drive' })
  await form.getByLabel('Google Drive link').fill('https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp')
  await form.getByText('Transcript', { exact: true }).click()
  await form.getByRole('button', { name: 'Import' }).click()
  await expect(form.getByRole('alert')).toContainText('Share the file itself, not the folder')

  await form.getByLabel('Google Drive link').fill('https://drive.google.com/file/d/NOTSHAREDE2E1/view?usp=sharing')
  await form.getByRole('button', { name: 'Import' }).click()
  await expect(page.getByTestId('import-failed')).toContainText('Anyone with the link')

  await form.getByLabel('Google Drive link').fill('https://drive.google.com/file/d/TRANSCRIPTE2E1/view?usp=sharing')
  await form.getByRole('button', { name: 'Import' }).click()
  await expect(page.getByTestId('import-done')).toContainText('Restricted')
  await expect(page.getByText('ep2 transcript.txt').first()).toBeVisible()
  await expect(page.getByRole('status')).toHaveCount(0)
})
