import { expect, test } from '@playwright/test'

// Runs after the read-only smoke tests, on the same throwaway copy of the workspace.
test('grant a PUBLICATION approval: preview, confirm, report', async ({ page }) => {
  await page.goto('/ep/EP_0001/assets/CAR_0001')
  await page.getByRole('button', { name: 'Grant approval…' }).click()
  const dlg = page.getByRole('dialog')
  await dlg.getByLabel('Publication').check()
  await dlg.getByLabel(/Conditions/).fill('Only after the design is signed off')
  await dlg.getByRole('button', { name: 'Preview the change' }).click()
  await expect(dlg.getByText('PUBLICATION approval for CAR_0001 v3').first()).toBeVisible()
  await expect(dlg.getByText('APR_0008').first()).toBeVisible()
  await expect(dlg.getByText('Nothing has been written yet.')).toBeVisible()
  await page.screenshot({ path: 'test-results/m2_preview.png' })
  await dlg.getByRole('button', { name: /Confirm and store EID v0022/ }).click()
  await expect(dlg.getByText(/Stored EID v0022 and checkpoint W0040/)).toBeVisible({ timeout: 60_000 })
  await page.screenshot({ path: 'test-results/m2_report.png' })
  await dlg.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByText('APR_0008', { exact: true }).filter({ visible: true }).first()).toBeVisible()
})
