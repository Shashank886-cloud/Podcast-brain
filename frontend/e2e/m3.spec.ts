import { expect, test } from '@playwright/test'

const EP = 'EP_0001'

test('search box finds Devanagari text and links to the record', async ({ page }) => {
  await page.goto(`/ep/${EP}`)
  await expect(page.getByTestId('stage-PRODUCTION')).toBeVisible()
  await page.keyboard.press('/')
  await expect(page.getByRole('textbox', { name: /Search everything/ })).toBeFocused()
  await page.keyboard.type('निकुंज')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/search\?q=/)
  const flags = page.getByRole('region', { name: 'Sensitivity flags' })
  await expect(flags).toContainText('SFL_0009')
  await expect(flags.locator('mark').first()).toHaveText('निकुंज')
  await page.getByRole('region', { name: 'Claims' }).getByRole('link').first().click()
  await expect(page).toHaveURL(new RegExp(`/ep/${EP}/claims/CLM_`))
})

test('review pack has a cover page and one section per piece, printable', async ({ page }) => {
  await page.goto(`/ep/${EP}/assets`)
  await page.getByRole('link', { name: /Review pack/ }).click()
  const cover = page.getByRole('region', { name: 'Cover page' })
  await expect(cover).toContainText('Himeesh with Ritu Agarwal')
  await expect(cover).toContainText('DEF-006')
  await expect(page.locator('section.print-page')).toHaveCount(8)
  await page.getByRole('checkbox').first().uncheck()
  await expect(page.locator('section.print-page')).toHaveCount(7)
  await page.emulateMedia({ media: 'print' })
  await expect(page.getByRole('button', { name: /Print or save as PDF/ })).toBeHidden()
  await expect(page.locator('aside')).toBeHidden()
})
