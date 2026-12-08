import { expect, test } from '@playwright/test'

const EP = 'EP_0001'

test('asset list shows where each piece sits in the episode', async ({ page }) => {
  await page.goto(`/ep/${EP}/assets`)
  const reel = page.locator('a[href$="/assets/REL_0001"]')
  await expect(reel.getByTestId('timespan')).toContainText('31:03 to about 31:50')
  await expect(page.getByRole('link', { name: /Timestamps \(CSV\)/ })).toHaveAttribute('href', `/api/episodes/${EP}/timings.csv`)
})

test('reel page shows a time for every cut, with codes only in the hover text', async ({ page }) => {
  await page.goto(`/ep/${EP}/assets/REL_0001`)
  const spans = page.getByTestId('timespan')
  await expect(spans.first()).toContainText('31:03 to about 31:50')
  await expect(page.getByText('31:19 to about 31:50').first()).toBeVisible()
  await expect(page.getByText('33:01 to about 33:50').first()).toBeVisible()
  expect(await spans.first().getAttribute('title')).toContain('CUT_0001')
  await expect(spans.first()).not.toContainText('SEG_')
})

test('carousel page shows a time for every slide', async ({ page }) => {
  await page.goto(`/ep/${EP}/assets/CAR_0001`)
  await expect(page.getByText('44:18 to about 44:58').first()).toBeVisible()
})

test('review pack cover lists times for each piece', async ({ page }) => {
  await page.goto(`/ep/${EP}/review-pack`)
  await expect(page.getByRole('region', { name: 'Cover page' })).toContainText('31:03 to about 31:50')
})
