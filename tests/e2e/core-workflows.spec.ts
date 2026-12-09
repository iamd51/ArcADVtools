import { expect, test, type Page } from '@playwright/test'

function collectPageErrors(page: Page) {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  return errors
}

test('interface font size scales globally and persists after reload', async ({ page }) => {
  const pageErrors = collectPageErrors(page)

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await page.getByRole('button', { name: '設定', exact: true }).click()

  const standard = page.getByRole('radio', { name: '標準 100%', exact: true })
  const extraLarge = page.getByRole('radio', { name: '特大 145%', exact: true })

  await standard.click()
  await expect(standard).toHaveAttribute('aria-checked', 'true')
  const standardRootSize = await page.evaluate(() => Number.parseFloat(getComputedStyle(document.documentElement).fontSize))

  await extraLarge.click()
  await expect(extraLarge).toHaveAttribute('aria-checked', 'true')
  const extraLargeRootSize = await page.evaluate(() => Number.parseFloat(getComputedStyle(document.documentElement).fontSize))
  expect(extraLargeRootSize / standardRootSize).toBeCloseTo(1.45, 2)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBeTruthy()

  await page.reload()
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.dataset.fontScale)).toBe('extra-large')
  await page.getByRole('button', { name: '設定', exact: true }).click()
  await expect(page.getByRole('radio', { name: '特大 145%', exact: true })).toHaveAttribute('aria-checked', 'true')

  await page.getByRole('radio', { name: '舒適 115%', exact: true }).click()
  expect(pageErrors).toEqual([])
})

test('bottom editor collapses to give the story canvas more room and restores', async ({ page }) => {
  const pageErrors = collectPageErrors(page)

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()

  const canvas = page.locator('.canvas-shell')
  const editor = page.locator('.bottom-editor')
  const collapseButton = page.getByRole('button', { name: '收合底部編輯區', exact: true })
  const expandedCanvasBox = await canvas.boundingBox()
  const expandedEditorBox = await editor.boundingBox()
  expect(expandedCanvasBox).not.toBeNull()
  expect(expandedEditorBox).not.toBeNull()

  await collapseButton.click()
  const expandButton = page.getByRole('button', { name: '展開底部編輯區', exact: true })
  await expect(expandButton).toHaveAttribute('aria-expanded', 'false')
  await expect(editor).toHaveClass(/is-collapsed/)
  await expect.poll(async () => (await editor.boundingBox())?.height).toBe(43)

  const collapsedCanvasBox = await canvas.boundingBox()
  expect(collapsedCanvasBox).not.toBeNull()
  expect(collapsedCanvasBox!.height - expandedCanvasBox!.height).toBeGreaterThan(250)

  await expandButton.click()
  await expect(collapseButton).toHaveAttribute('aria-expanded', 'true')
  await expect(editor).not.toHaveClass(/is-collapsed/)
  await expect.poll(async () => Math.round((await editor.boundingBox())?.height ?? 0)).toBe(Math.round(expandedEditorBox!.height))
  expect(pageErrors).toEqual([])
})

test('links searchable characters and locations, syncs renames, and opens usage nodes', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const graphResponse = await request.get('http://127.0.0.1:8000/api/projects/project-yumachi/graph')
  const graph = await graphResponse.json()
  const originalNode = graph.nodes.find((node: { id: string }) => node.id === 'node-sc001')
  const landlord = graph.characters.find((item: { id: string }) => item.id === 'character-landlord')
  expect(originalNode).toBeTruthy()
  expect(landlord).toBeTruthy()

  try {
    await page.setViewportSize({ width: 1280, height: 720 })
    await page.goto('/')
    await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
    await page.getByRole('button', { name: 'SC001 車站', exact: true }).click()

    const inspector = page.locator('.inspector')
    const locationPicker = inspector.locator('.inspector-field').filter({ has: page.getByText('地點', { exact: true }) }).locator('.resource-link-picker')
    await locationPicker.locator('.resource-link-toggle').click()
    await locationPicker.getByPlaceholder('搜尋地點或區域').fill('祠堂')
    await locationPicker.locator('.resource-link-options > button').filter({ hasText: '祠堂遺跡' }).click()
    await expect(locationPicker.locator('.resource-link-chip')).toContainText('祠堂遺跡')

    const characterPicker = inspector.locator('.inspector-field').filter({ has: page.getByText('登場人物', { exact: true }) }).locator('.resource-link-picker')
    await characterPicker.locator('.resource-link-toggle').click()
    await characterPicker.getByPlaceholder('搜尋角色或劇情定位').fill('房東')
    await characterPicker.locator('.resource-link-options > button').filter({ hasText: '房東' }).click()
    await characterPicker.getByRole('button', { name: '完成', exact: true }).click()
    await expect(characterPicker.locator('.resource-link-chip')).toContainText(['主角', '房東'])

    await expect.poll(async () => {
      const response = await request.get('http://127.0.0.1:8000/api/projects/project-yumachi/graph')
      const current = (await response.json()).nodes.find((node: { id: string }) => node.id === 'node-sc001')
      return { location_id: current.location_id, character_ids: current.character_ids }
    }).toEqual({ location_id: 'location-ruins', character_ids: ['character-protagonist', 'character-landlord'] })

    await page.locator('.icon-rail').getByRole('button', { name: '角色', exact: true }).click()
    await page.locator('.reference-list > button').filter({ hasText: '房東' }).click()
    const editorBox = await page.locator('.reference-editor').boundingBox()
    expect(editorBox).not.toBeNull()
    expect(editorBox!.y + editorBox!.height).toBeLessThanOrEqual(721)
    await expect(page.locator('.reference-card-heading')).toBeVisible()
    await expect(page.locator('.reference-usage')).toContainText('SC001')
    await page.getByLabel('角色名稱').fill('房東（改名驗證）')
    await page.locator('.reference-editor').getByRole('button', { name: '儲存', exact: true }).click()
    await expect.poll(async () => {
      const response = await request.get('http://127.0.0.1:8000/api/projects/project-yumachi/graph')
      return (await response.json()).nodes.find((node: { id: string }) => node.id === 'node-sc001').characters
    }).toContain('房東（改名驗證）')

    await page.locator('.reference-usage button').filter({ hasText: 'SC001' }).click()
    await expect(page.getByRole('main', { name: 'SC001 車站 完整編輯頁面' })).toBeVisible()
    expect(pageErrors).toEqual([])
  } finally {
    await request.patch('http://127.0.0.1:8000/api/characters/character-landlord', { data: landlord })
    await request.patch('http://127.0.0.1:8000/api/nodes/node-sc001', { data: originalNode })
  }
})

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

test('recovers a document draft that could not reach the database', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const recoveryText = `異常關閉草稿復原驗證 ${Date.now()}`
  const documentEndpoint = '**/api/nodes/node-sc002/document'

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await page.getByRole('button', { name: 'SC002 民宿', exact: true }).dblclick()
  const editor = page.locator('.tiptap-editor')
  await expect(editor).toBeVisible()

  await page.route(documentEndpoint, async (route) => {
    if (route.request().method() === 'PUT') await route.abort('failed')
    else await route.continue()
  })
  await editor.fill(recoveryText)
  await expect.poll(async () => page.evaluate(() => {
    const store = JSON.parse(localStorage.getItem('arcnote-recovery-drafts-v1') ?? '{}')
    return store.projects?.['project-yumachi']?.documents?.['node-sc002']?.plain_text ?? ''
  })).toBe(recoveryText)
  await page.waitForTimeout(800)
  await expect(page.locator('.editor-status')).toContainText('已保留復原草稿')

  await page.reload()
  await expect(page.getByRole('dialog', { name: '發現可復原的編輯' })).toBeVisible()
  await expect(page.getByText('找到尚未寫入的內容')).toBeVisible()
  await expect(page.getByText('1 個劇情正文、0 組開發腳本')).toBeVisible()
  await page.waitForTimeout(9000)
  await expect(page.getByRole('dialog', { name: '發現可復原的編輯' })).toBeVisible()

  await page.unroute(documentEndpoint)
  await page.getByRole('button', { name: '恢復未完成內容' }).click()
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await expect(page.getByRole('dialog', { name: '發現可復原的編輯' })).toHaveCount(0)

  await page.getByRole('button', { name: 'SC002 民宿', exact: true }).dblclick()
  await expect(page.locator('.tiptap-editor')).toHaveText(recoveryText)
  await expect.poll(async () => {
    const response = await request.get('http://127.0.0.1:8000/api/nodes/node-sc002/document')
    return (await response.json()).plain_text
  }).toBe(recoveryText)
  expect(pageErrors.filter((message) => !message.includes('ERR_FAILED'))).toEqual([])
})

test('blocks editing in database safe mode and restores a validated backup', async ({ page }) => {
  const pageErrors = collectPageErrors(page)
  let graphRequests = 0
  let restoredBackup = ''
  const recoveryStatus = {
    required: true,
    safe_mode: true,
    project_id: 'safe-project',
    project_name: '受損專案',
    project_path: 'D:\\Stories\\受損專案.storyproject',
    database_error: '資料庫完整性檢查未通過：file is not a database',
    detected_at: '',
    previous_started_at: '',
    previous_last_seen_at: '',
    database_ok: false,
    backup: null,
    backups: [
      { id: 'good-backup', project_id: 'safe-project', project_name: '受損專案', created_at: '2026-08-10T20:00:00+08:00', reason: 'automatic', filename: 'good.storyzip', size: 1048576, download_url: '/good', valid: true, validation_error: '' },
      { id: 'bad-backup', project_id: 'safe-project', project_name: '受損專案', created_at: '2026-08-10T21:00:00+08:00', reason: 'manual', filename: 'bad.storyzip', size: 2048, download_url: '/bad', valid: false, validation_error: '備份資料庫未通過完整性檢查' },
    ],
  }

  page.on('request', (request) => { if (request.url().includes('/graph')) graphRequests += 1 })
  await page.route('**/api/recovery', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(recoveryStatus) }))
  await page.route('**/api/projects', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([
    { id: 'safe-project', name: '受損專案', template: 'blank', path: recoveryStatus.project_path, active: true, last_opened_at: '' },
    { id: 'healthy-project', name: '另一個健康專案', template: 'blank', path: 'D:\\Stories\\健康.storyproject', active: false, last_opened_at: '' },
  ]) }))
  await page.route('**/api/projects/safe-project/backups/good-backup/restore', async (route) => {
    restoredBackup = 'good-backup'
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ restored_backup_id: 'good-backup', safety_backup_id: '', preserved_path: 'D:\\Stories\\受損專案.storyproject.corrupt-20260810-210000' }) })
  })

  await page.goto('/')
  await expect(page.getByRole('heading', { name: '專案資料庫需要復原' })).toBeVisible()
  await expect(page.getByText('已停止寫入')).toBeVisible()
  await expect(page.getByText('備份資料庫未通過完整性檢查')).toBeVisible()
  await expect(page.getByRole('button', { name: '不可使用' })).toBeDisabled()
  await expect(page.getByRole('button', { name: /專案：/ })).toHaveCount(0)
  expect(graphRequests).toBe(0)

  await page.getByRole('button', { name: '還原這份備份' }).click()
  await expect(page.getByRole('heading', { name: '備份已通過驗證並完成還原' })).toBeVisible()
  await expect(page.getByText(/\.corrupt-20260810-210000/)).toBeVisible()
  expect(restoredBackup).toBe('good-backup')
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

test('image annotations create all tools, persist, and appear in offline export', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const assetId = 'asset-seed-inn'
  const cleared = await request.put(`http://127.0.0.1:8000/api/assets/${assetId}/annotations`, { data: { annotations: [] } })
  expect(cleared.ok()).toBeTruthy()

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*幽町奇譚/ })).toBeVisible()
  await page.getByRole('button', { name: '標註圖片', exact: true }).click()
  await expect(page.getByRole('dialog', { name: '圖片標註編輯器' })).toBeVisible()

  const stage = page.getByTestId('annotation-stage')
  const box = await stage.boundingBox()
  expect(box).not.toBeNull()
  if (!box) throw new Error('Annotation stage did not have a bounding box')

  const draw = async (toolName: string, start: [number, number], end: [number, number]) => {
    await page.getByRole('button', { name: toolName }).click()
    await page.mouse.move(box.x + box.width * start[0], box.y + box.height * start[1])
    await page.mouse.down()
    await page.mouse.move(box.x + box.width * end[0], box.y + box.height * end[1], { steps: 5 })
    await page.mouse.up()
  }

  await draw('箭頭 拖曳指出重點', [.12, .2], [.42, .38])
  await draw('矩形 框出畫面區域', [.55, .18], [.8, .42])
  await page.getByRole('button', { name: '編號 點擊放置順序' }).click()
  await stage.click({ position: { x: box.width * .48, y: box.height * .72 } })
  await page.getByRole('button', { name: '文字 點擊加入說明' }).click()
  await stage.click({ position: { x: box.width * .58, y: box.height * .58 } })
  await page.getByRole('textbox', { name: '文字', exact: true }).fill('美術：加強門口冷光')
  await draw('模糊 拖曳遮蔽內容', [.08, .7], [.28, .86])

  await expect(page.getByText('5 個標註', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '儲存標註', exact: true }).click()
  await expect(page.getByText('所有標註已儲存', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '關閉圖片標註' }).click()
  await expect(page.getByRole('button', { name: /標註圖片 5/ })).toBeVisible()

  await page.getByRole('button', { name: /標註圖片 5/ }).click()
  await expect(page.getByRole('button', { name: '美術：加強門口冷光 標註 4', exact: true })).toBeVisible()
  await expect(page.getByText('5 個標註', { exact: true })).toBeVisible()

  const annotationsResponse = await request.get(`http://127.0.0.1:8000/api/assets/${assetId}/annotations`)
  expect(annotationsResponse.ok()).toBeTruthy()
  const annotations = (await annotationsResponse.json()).annotations as Array<{ type: string; text?: string }>
  expect(annotations.map((item) => item.type).sort()).toEqual(['arrow', 'blur', 'number', 'rectangle', 'text'])
  expect(annotations.find((item) => item.type === 'text')?.text).toBe('美術：加強門口冷光')

  const exported = await request.get('http://127.0.0.1:8000/api/projects/project-yumachi/exports/html')
  expect(exported.ok()).toBeTruthy()
  expect(await exported.text()).toContain('美術：加強門口冷光')
  expect(pageErrors).toEqual([])
})

test('Google Sheets publishing updates a selected spreadsheet and protects manual notes', async ({ page }) => {
  const pageErrors = collectPageErrors(page)
  const spreadsheetId = '1ArcADVtoolsE2ESpreadsheetId9876543210'
  let publishPayload: { mode?: string; spreadsheet_id?: string } | null = null
  const tables = [
    ['01_劇情大綱', 8, false], ['02_完整腳本', 6, false], ['03_選項與分支', 9, false],
    ['04_變數與旗標', 2, false], ['05_素材需求', 3, false], ['06_修改資訊', 1, false],
    ['07_ArcADVtools資料', 30, true],
  ].map(([title, row_count, hidden]) => ({ title, row_count, column_count: 8, hidden }))

  await page.route('**/api/projects/project-yumachi/publishes/google-sheets/status', async (route) => {
    await route.fulfill({ json: {
      configured: true,
      connected: true,
      account_email: 'writer@example.com',
      secure_storage: true,
      spreadsheet: {
        project_name: '幽町奇譚', spreadsheet_id: spreadsheetId,
        spreadsheet_url: `https://docs.google.com/spreadsheets/d/${spreadsheetId}/edit`,
        spreadsheet_title: '幽町奇譚｜ArcADVtools 開發資料', created: true,
        published_at: '2026-07-29T10:00:00+08:00', revision: 'old', sheet_count: 7, row_count: 59,
      },
      tables,
      manual_sheet: '99_人工備註',
    } })
  })
  await page.route('**/api/projects/project-yumachi/publishes/google-sheets', async (route) => {
    publishPayload = route.request().postDataJSON()
    await route.fulfill({ json: {
      project_name: '幽町奇譚', spreadsheet_id: spreadsheetId,
      spreadsheet_url: `https://docs.google.com/spreadsheets/d/${spreadsheetId}/edit`,
      spreadsheet_title: '幽町奇譚｜ArcADVtools 開發資料', created: false,
      published_at: '2026-07-29T10:15:00+08:00', revision: 'new', sheet_count: 7, row_count: 59,
    } })
  })

  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Google Sheets', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Google Sheets', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '發佈到 Google Sheets' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('已連結 writer@example.com')
  await expect(dialog).toContainText('99_人工備註 永遠保留')
  await expect(dialog.locator('.sheets-table-grid > div')).toHaveCount(7)
  await expect(page.getByLabel('Google Sheets 網址或 spreadsheet_id')).toHaveValue(new RegExp(spreadsheetId))

  await page.getByRole('button', { name: '更新試算表', exact: true }).click()
  await expect(dialog.getByText('試算表已更新', { exact: true })).toBeVisible()
  await expect(dialog.getByRole('link', { name: '開啟 Google Sheets' })).toHaveAttribute('href', new RegExp(spreadsheetId))
  expect(publishPayload).toEqual({ mode: 'update_existing', spreadsheet_id: `https://docs.google.com/spreadsheets/d/${spreadsheetId}/edit` })
  expect(pageErrors).toEqual([])
})
