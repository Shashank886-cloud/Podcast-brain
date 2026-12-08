import { expect, test } from '@playwright/test'

// Runs last: deleting and restoring records workspace checkpoints, which moves the W number other specs expect.
const EP = 'EP_0001'

test.use({ storageState: { cookies: [], origins: [] } })

test('an episode can be deleted from the home page, and brought back', async ({ page }) => {
  await page.goto('/')
  const card = page.getByTestId(`episode-card-${EP}`)
  await card.getByRole('button', { name: /^Delete / }).click()
  await expect(page.getByTestId('delete-confirm')).toContainText('You can restore it from there.')
  await page.getByRole('button', { name: 'Delete episode' }).click()
  await expect(page.getByTestId('deleted-notice')).toContainText('Deleted Ritu Agarwal episode')
  await expect(card).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(card).toBeVisible()
  await expect(page.getByTestId('recently-deleted')).toHaveCount(0)

  await card.getByRole('button', { name: /^Delete / }).click()
  await page.getByRole('button', { name: 'Delete episode' }).click()
  await page.getByRole('button', { name: 'Dismiss' }).click()
  await page.getByTestId('recently-deleted').locator('summary').click()
  await expect(page.getByTestId('deleted-row')).toContainText('Ritu Agarwal episode')
  await page.getByRole('button', { name: 'Restore' }).click()
  await expect(card).toBeVisible()
})
