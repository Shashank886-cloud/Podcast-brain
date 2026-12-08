import { expect, test } from '@playwright/test'

const EP = 'EP_0001'
const CODE = /\b(REL|CAR|CMP|QTV|CLM|SFL|SPK|OPP|TSK)_\d{4}\b|DEF-\d/

test.use({ storageState: { cookies: [], origins: [] } })

test('a new visitor gets Simple mode: the episode opens on a plain to-do list', async ({ page }) => {
  await page.goto(`/ep/${EP}`)
  await expect(page.getByTestId('todo-headline')).toHaveText(/\d+ things need you/)
  const jobs = page.getByTestId('todo-job')
  await expect(jobs.first()).toContainText('Add the episode audio or video')
  await expect(page.getByText('Approve reel 1 for making and posting')).toBeVisible()
  await expect(page.getByRole('button', { name: 'OK to post' }).first()).toBeVisible()
  // no record codes on the page until someone asks for details
  expect(await page.locator('main').innerText()).not.toMatch(CODE)
  // the short menu
  const nav = page.getByRole('navigation')
  await expect(nav.getByText('Ritu Agarwal episode')).toBeVisible()
  await expect(nav.getByText('Pieces')).toBeVisible()
  await expect(nav.getByText('Logs')).toHaveCount(0)
  await expect(nav.getByText('Validation')).toHaveCount(0)
})

test('Details shows the record behind a job', async ({ page }) => {
  await page.goto(`/ep/${EP}/todo`)
  const reel = page.getByTestId('todo-job').filter({ hasText: 'Approve reel 1' })
  await reel.getByRole('button', { name: 'Details' }).click()
  await expect(reel).toContainText('REL_0001')
})

test('Expert brings back the codes and the full menu, and is remembered', async ({ page }) => {
  await page.goto(`/ep/${EP}/todo`)
  await page.getByTestId('mode-switch').getByRole('button', { name: 'Expert' }).click()
  await expect(page.getByRole('navigation').getByText('Logs')).toBeVisible()
  await expect(page.getByTestId('todo-job').filter({ hasText: 'Approve reel 1' })).toContainText('REL_0001')
  await page.goto(`/ep/${EP}`)
  await expect(page.getByTestId('stage-PRODUCTION')).toBeVisible()
})

test('home in Simple mode says how many things need you', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByTestId('home-todo-line')).toContainText(/things need you · 2 stuck/)
  expect(await page.locator('main').innerText()).not.toMatch(CODE)
})

test('Pieces opens one piece at a time, with plain fact-check verdicts', async ({ page }) => {
  await page.goto(`/ep/${EP}`)
  await page.getByRole('navigation').getByText('Pieces').click()
  await expect(page.getByTestId('review')).toContainText('Peak state on paper, old identity on action day')
  await expect(page.getByTestId('review-claim')).toHaveCount(5)
  await expect(page.getByTestId('review-claim').first()).toContainText("Fine to post as Ritu Agarwal's own view")
  await expect(page.getByRole('button', { name: 'OK to make' })).toBeVisible()
  await page.getByRole('link', { name: 'Next piece' }).click()
  await expect(page.getByTestId('review')).toContainText('Teen cheezein move karo')
  await page.getByRole('button', { name: 'Ask for changes' }).click()
  await expect(page.getByTestId('ask-for-changes')).toContainText('What should change in carousel 1?')
  await expect(page.getByRole('button', { name: 'Send to Claude' })).toBeDisabled()
  expect(await page.locator('main').innerText()).not.toMatch(CODE)
})

test('the to-do list sums up the problem log instead of listing it', async ({ page }) => {
  await page.goto(`/ep/${EP}/todo`)
  await expect(page.getByTestId('todo-problems')).toContainText('None of them need the team')
})

test('a carousel offers ready-to-post images, and says the video is needed first', async ({ page }) => {
  await page.goto(`/ep/${EP}/review/CAR_0001`)
  const box = page.getByTestId('carousel-images')
  await expect(box).toContainText('Ready-to-post images')
  await expect(box).toContainText('Add the episode video under Media first')
  await expect(page.getByRole('button', { name: 'Make the images' })).toBeDisabled()
  expect(await page.locator('main').innerText()).not.toMatch(CODE)
})
