import { expect, test } from '@playwright/test'

const EP = 'EP_0001'

test('home shows the episode with validator counts and workspace check', async ({ page }) => {
  await page.goto('/')
  const card = page.getByTestId(`episode-card-${EP}`)
  await expect(card).toBeVisible()
  await expect(card).toContainText('Himeesh with Ritu Agarwal')
  await expect(card).toContainText('dossier version 21')
  await expect(card).toContainText('Errors')
  await expect(card).toContainText('W0039')
  await expect(card).toContainText('manifest OK')
  await expect(card).toContainText('DEF-006')
})

test('pipeline shows production blocked for lack of audio', async ({ page }) => {
  await page.goto(`/ep/${EP}`)
  await expect(page.getByTestId('stage-PRODUCTION')).toContainText('Blocked')
  await expect(page.getByTestId('stage-PRODUCTION')).toContainText('No audio supplied')
  await expect(page.getByTestId('stage-ACCEPTANCE')).toContainText('Done')
})

test('transcript renders Devanagari verbatim and is searchable', async ({ page }) => {
  await page.goto(`/ep/${EP}/transcript`)
  const first = page.locator('#SEG_0001')
  await expect(first).toContainText('तो फाइनली 2027 इज ऑलमोस्ट हियर।')
  const font = await first.locator('[lang="hi"]').evaluate((el) => getComputedStyle(el).fontFamily)
  expect(font).toContain('Noto Sans Devanagari')
  await page.getByPlaceholder(/Search text/).fill('CLM_0028')
  await expect(page.getByText(/\d+ shown/)).not.toHaveText('340 shown')
  await page.locator('a', { hasText: 'CLM_0028' }).first().click()
  await expect(page).toHaveURL(/claims\/CLM_0028/)
  await expect(page.getByLabel('Claim CLM_0028')).toContainText('Partly verified')
})

test('asset review: reel cut list, removed cuts greyed on the compilation', async ({ page }) => {
  await page.goto(`/ep/${EP}/assets/REL_0001`)
  await expect(page.getByRole('heading', { name: 'Cut list' })).toBeVisible()
  await expect(page.getByText('Passed with notes').first()).toBeVisible()
  await page.goto(`/ep/${EP}/assets/CMP_0001`)
  await expect(page.locator('[data-removed]')).toHaveCount(2)
  await page.goto(`/ep/${EP}/assets/CAR_0001`)
  await expect(page.locator('strong', { hasText: 'Teen cheezein move karo.' })).toBeVisible()
})

test('decisions inbox lists the critical flag for a senior reviewer', async ({ page }) => {
  await page.goto(`/ep/${EP}/inbox`)
  const item = page.getByTestId('inbox-item').filter({ hasText: 'SFL_0008' })
  await expect(item).toContainText('Senior reviewer')
  await expect(item).toContainText('Critical')
})

test('validation counts match the stored report and can be re-run', async ({ page }) => {
  await page.goto(`/ep/${EP}/validation`)
  await expect(page.getByText('Counts match the stored report')).toBeVisible()
  await expect(page.getByText('Accepted known error')).toBeVisible()
  await page.getByRole('button', { name: 'Re-run validation' }).click()
  await expect(page.getByText(/Validator re-run finished/)).toBeVisible({ timeout: 60_000 })
})

test('logs tabs render', async ({ page }) => {
  await page.goto(`/ep/${EP}/logs`)
  await expect(page.getByText('Decision Log — EP_0001')).toBeVisible()
  await page.getByRole('tab', { name: 'Defects and gaps' }).click()
  await expect(page.locator('#DEF-006')).toContainText('Accepted known error')
  await page.getByRole('tab', { name: 'Activity log' }).click()
  await expect(page.getByText('ACT_0258')).toBeVisible()
  await page.getByRole('tab', { name: 'Workspace history' }).click()
  await expect(page.getByText('Every file matches the manifest.')).toBeVisible()
})
