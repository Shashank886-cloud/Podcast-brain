// Runs after zz_import: EP_0002 then has a transcript, so registering its files is the next task.
// Claude here is a stand-in (backend/tests/fake_claude.py); no real Claude plan is used.
import { expect, test } from '@playwright/test'

test('run the next task with Claude: confirm, then replies stored', async ({ page }) => {
  await page.goto('/ep/EP_0002/run')
  await expect(page.getByText(/Register the episode.s files/)).toBeVisible()
  await page.getByRole('button', { name: 'Run with Claude' }).click()
  const confirm = page.getByLabel('Confirm run')
  await expect(confirm).toContainText('Nothing is merged into the EID')
  await confirm.getByRole('button', { name: 'Start the run' }).click()
  const card = page.getByLabel('Current task')
  await expect(card).toContainText('Replies received, ready to merge', { timeout: 30000 })
  await expect(card).toContainText('reply_01.md')
  await expect(card).toContainText('calls to Claude')
  await expect(page.getByRole('button', { name: 'Run with Claude' })).toHaveCount(0)
})
