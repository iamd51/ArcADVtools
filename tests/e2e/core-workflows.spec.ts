import { expect, test, type Page } from '@playwright/test'

function collectPageErrors(page: Page) {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  return errors
}

test('switching nodes flushes the full-page document and preserves the canvas viewport', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const documentText = `E2E 快速切換儲存驗證 ${Date.now()}`

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()

  const viewport = page.locator('.react-flow__viewport')
  await expect(viewport).toBeVisible()
  const originalTransform = await viewport.getAttribute('style')

  await page.getByRole('button', { name: 'SC002 民宿', exact: true }).dblclick()
  await expect(page.getByRole('main', { name: 'SC002 民宿 完整編輯頁面' })).toBeVisible()

  const editor = page.locator('.tiptap-editor')
  await expect(editor).toBeVisible()
  await editor.fill(documentText)

  await page.getByRole('button', { name: '下一個' }).click()
  await expect(page.getByRole('main', { name: 'CH001 是否進山 完整編輯頁面' })).toBeVisible()

  await expect.poll(async () => {
    const response = await request.get('http://127.0.0.1:8000/api/nodes/node-sc002/document')
    expect(response.ok()).toBeTruthy()
    return (await response.json()).plain_text
  }).toBe(documentText)

  await page.getByRole('button', { name: '上一個' }).click()
  await expect(page.locator('.tiptap-editor')).toHaveText(documentText)
  await page.getByRole('button', { name: '返回路線圖' }).click()
  await expect(viewport).toBeVisible()
  await expect.poll(() => viewport.getAttribute('style')).toBe(originalTransform)
  expect(pageErrors).toEqual([])
})

test('backup center creates a manual backup and persists its interval setting', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  await page.setViewportSize({ width: 900, height: 760 })
  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()

  await page.getByRole('button', { name: '設定', exact: true }).click()
  await expect(page.getByText('專案安全備份', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '立即建立備份' }).click()
  await expect(page.getByText('已建立完整專案備份', { exact: true })).toBeVisible()

  const backupsResponse = await request.get('http://127.0.0.1:8000/api/projects/project-yumachi/backups')
  expect(backupsResponse.ok()).toBeTruthy()
  const backups = await backupsResponse.json()
  expect(backups.some((backup: { reason: string }) => backup.reason === 'manual')).toBeTruthy()

  const intervalSelect = page.locator('.backup-controls label').filter({ hasText: '備份間隔' }).locator('select')
  await intervalSelect.selectOption('15')
  await expect(page.getByText('備份設定已更新', { exact: true })).toBeVisible()
  await expect.poll(async () => {
    const response = await request.get('http://127.0.0.1:8000/api/backup-settings')
    return (await response.json()).interval_minutes
  }).toBe(15)

  page.once('dialog', async (dialog) => {
    expect(dialog.message()).toContain('復原前保護')
    await dialog.dismiss()
  })
  await page.getByTitle('還原此版本').first().click()
  await expect(page.getByText('專案安全備份', { exact: true })).toBeVisible()

  await intervalSelect.selectOption('10')
  await expect.poll(async () => {
    const response = await request.get('http://127.0.0.1:8000/api/backup-settings')
    return (await response.json()).interval_minutes
  }).toBe(10)
  expect(pageErrors).toEqual([])
})

test('node history compares a checkpoint and restores its full content', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const checkpointText = `版本一正文 ${Date.now()}`
  const currentText = `版本二正文 ${Date.now()}`

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await page.getByRole('button', { name: 'SC002 民宿', exact: true }).dblclick()
  await expect(page.getByRole('main', { name: 'SC002 民宿 完整編輯頁面' })).toBeVisible()

  const editor = page.locator('.tiptap-editor')
  await editor.fill(checkpointText)
  await page.getByRole('button', { name: '版本紀錄', exact: true }).click()
  await expect(page.getByText('版本紀錄', { exact: true }).last()).toBeVisible()
  await page.getByRole('button', { name: '建立版本' }).click()
  await expect(page.locator('.revision-list > button').filter({ hasText: '手動版本' }).first()).toBeVisible()

  await page.getByRole('button', { name: '劇情正文', exact: true }).click()
  await editor.fill(currentText)
  await page.getByRole('button', { name: '版本紀錄', exact: true }).click()
  const checkpoint = page.locator('.revision-list > button').filter({ hasText: '手動版本' }).first()
  await checkpoint.click()
  const documentDiff = page.locator('.revision-text-diff').filter({ hasText: '劇情正文' })
  await expect(documentDiff).toContainText(checkpointText)
  await expect(documentDiff).toContainText(currentText)

  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: '還原此版本' }).click()
  await expect.poll(async () => {
    const response = await request.get('http://127.0.0.1:8000/api/nodes/node-sc002/revisions')
    return (await response.json())[0]?.reason
  }).toBe('restore')
  await page.getByRole('button', { name: '劇情正文', exact: true }).click()
  await expect(editor).toHaveText(checkpointText)

  await expect.poll(async () => {
    const response = await request.get('http://127.0.0.1:8000/api/nodes/node-sc002/document')
    return (await response.json()).plain_text
  }).toBe(checkpointText)
  expect(pageErrors).toEqual([])
})

test('project revision center filters across nodes and opens the requested comparison', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const summary = `跨節點版本中心驗證 ${Date.now()}`
  const checkpoint = await request.post('http://127.0.0.1:8000/api/nodes/node-sc002/revisions', { data: { summary } })
  expect(checkpoint.ok()).toBeTruthy()

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await page.getByRole('button', { name: '版本', exact: true }).click()
  await expect(page.getByRole('main', { name: '專案版本中心' })).toBeVisible()

  await page.getByRole('textbox', { name: '搜尋版本' }).fill(summary)
  await page.getByRole('combobox', { name: '版本類型' }).selectOption('manual')
  const result = page.locator('.project-revision-scroll > button').filter({ hasText: summary })
  await expect(result).toHaveCount(1)
  await expect(result).toContainText('SC002')
  await expect(page.getByRole('complementary', { name: '版本預覽' })).toContainText(summary)

  await page.getByRole('button', { name: '開啟比較與還原' }).click()
  await expect(page.getByRole('main', { name: 'SC002 民宿 完整編輯頁面' })).toBeVisible()
  await expect(page.locator('.revision-detail-header')).toContainText(summary)
  await expect(page.getByRole('button', { name: '返回版本中心' })).toBeVisible()

  await page.getByRole('button', { name: '返回版本中心' }).click()
  await expect(page.getByRole('main', { name: '專案版本中心' })).toBeVisible()
  expect(pageErrors).toEqual([])
})

test('route focus combines a selected origin, direction, and character filter', async ({ page }) => {
  const pageErrors = collectPageErrors(page)
  const canvasNodes = page.locator('.react-flow__node')

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await expect(canvasNodes).toHaveCount(8)

  await page.getByRole('button', { name: 'SC002 民宿', exact: true }).click()
  await page.getByTitle('篩選路線圖').click()
  await page.getByRole('button', { name: '以目前節點 SC002 為起點' }).click()

  await expect(page.locator('.filter-popover footer')).toContainText('顯示 7 / 8 個節點')
  await expect(canvasNodes.filter({ hasText: 'SC001' })).toHaveCount(0)
  await expect(canvasNodes.filter({ hasText: 'ED01' })).toHaveCount(1)

  await page.getByRole('combobox', { name: '路線顯示方向' }).selectOption('upstream')
  await expect(page.locator('.filter-popover footer')).toContainText('顯示 2 / 8 個節點')
  await expect(canvasNodes.filter({ hasText: 'SC001' })).toHaveCount(1)
  await expect(canvasNodes.filter({ hasText: 'ED01' })).toHaveCount(0)

  await page.getByRole('combobox', { name: '路線顯示方向' }).selectOption('downstream')
  await page.getByRole('combobox', { name: '登場角色篩選' }).selectOption({ label: '房東' })
  await expect(page.locator('.filter-popover footer')).toContainText('顯示 5 / 8 個節點')
  await expect(canvasNodes.filter({ hasText: 'SC010' })).toHaveCount(0)
  await expect(canvasNodes.filter({ hasText: 'ED01' })).toHaveCount(1)

  await page.getByRole('button', { name: '重設' }).click()
  await expect(canvasNodes).toHaveCount(8)
  expect(pageErrors).toEqual([])
})
