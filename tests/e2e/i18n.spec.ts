import { expect, test } from '@playwright/test'

test('the interface can switch between Traditional Chinese, English and Japanese', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.locator('.new-node-wrap').getByRole('button', { name: '新增節點' })).toBeVisible()

  // Switch to English from the settings panel; the page reloads in English.
  await page.getByRole('button', { name: '設定', exact: true }).click()
  await page.getByRole('radio', { name: 'English' }).click()
  await expect(page.locator('.new-node-wrap').getByRole('button', { name: 'Add node' })).toBeVisible()
  await expect(page).toHaveTitle('ArcADVtools')
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(page.getByRole('button', { name: 'Check flow' })).toBeVisible()

  // Flow-check results from the backend are rendered in English too.
  await page.getByRole('button', { name: 'Check flow' }).click()
  await expect(page.getByText('issues to look at')).toBeVisible()
  await expect(page.locator('.issue-list strong').first()).not.toHaveText(/[一-鿿]/)
  await page.locator('.validation-backdrop').click({ position: { x: 5, y: 5 } })

  // The import dialog offers an English example, and the importer understands English field labels.
  await page.locator('.new-node-wrap').getByRole('button', { name: 'Add node' }).click()
  await page.getByRole('button', { name: /Import from plan/ }).click()
  const dialog = page.getByRole('dialog', { name: 'Build a route map from your plan' })
  const source = dialog.getByLabel('Plan')
  await expect(source).toHaveAttribute('placeholder', /## Chapter 1/)
  await source.fill('## Chapter 9: Night Market\n### 9-1 Stalls\n**Time:** Night\n**Enemies:** Pickpockets\n')
  await dialog.getByRole('button', { name: 'Parse and preview' }).click()
  await expect(dialog.getByText('Battle: Pickpockets')).toBeVisible()
  await dialog.getByRole('button', { name: 'Close import' }).click()

  // Japanese.
  await page.getByRole('button', { name: 'Settings', exact: true }).click()
  await page.getByRole('radio', { name: '日本語' }).click()
  await expect(page.locator('.new-node-wrap').getByRole('button', { name: 'ノードを追加' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'ja-JP')

  // And back to Traditional Chinese.
  await page.getByRole('button', { name: '設定', exact: true }).click()
  await page.getByRole('radio', { name: '繁體中文' }).click()
  await expect(page.locator('.new-node-wrap').getByRole('button', { name: '新增節點' })).toBeVisible()
  expect(errors).toEqual([])
})
