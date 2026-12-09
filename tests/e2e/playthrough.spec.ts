import { writeFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

async function screenshot(page: Page, name: string) {
  if (!process.env.ARCADVTOOLS_QA_SCREENSHOTS) return
  await page.waitForTimeout(800)
  await page.screenshot({ path: `${process.env.ARCADVTOOLS_QA_SCREENSHOTS}/${name}.png` })
}

test('play mode walks a branch on the canvas with choices, flags, back and exit', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：/ })).toBeVisible()

  await page.getByRole('button', { name: '試玩路線' }).click()
  const panel = page.getByRole('complementary', { name: '試玩模式' })
  await expect(panel.getByRole('heading', { name: '車站' })).toBeVisible()
  await expect(page.locator('.react-flow__node.play-current')).toHaveCount(1)

  await page.keyboard.press('1')
  await expect(panel.getByRole('heading', { name: '民宿' })).toBeVisible()
  // The route into IF002 needs investigated_inn, which is still false.
  const blocked = panel.getByRole('button', { name: /持有護身符/ })
  await expect(blocked).toBeDisabled()
  await expect(blocked).toContainText('investigated_inn = false')
  await screenshot(page, 'play-01-choices')

  // Clicking a highlighted card on the map follows that branch.
  await page.locator('.react-flow__node.play-option').filter({ hasText: '是否進山' }).click()
  await expect(panel.getByRole('heading', { name: '是否進山' })).toBeVisible()
  await panel.getByRole('button', { name: /否/ }).click()
  await expect(panel.getByRole('heading', { name: '留在村內' })).toBeVisible()
  await expect(panel.getByText(/route_mountain：false → /)).toBeVisible()
  await panel.getByRole('button', { name: /祠堂遺跡/ }).click()
  await expect(panel.getByText(/investigated_inn：false → true/)).toBeVisible()
  await panel.getByRole('tab', { name: /旗標狀態/ }).click()
  await expect(panel.locator('tr.changed')).toContainText('investigated_inn')
  await panel.getByRole('button', { name: /真相/ }).click()
  await expect(panel.getByText('抵達結局')).toBeVisible()
  await panel.getByRole('tab', { name: '走過的路徑' }).click()
  await expect(panel.locator('.playthrough-path li')).toHaveCount(6)
  await screenshot(page, 'play-02-ending')

  await page.keyboard.press('Backspace')
  await expect(panel.getByRole('heading', { name: '祠堂遺跡' })).toBeVisible()
  await panel.getByRole('button', { name: '重新開始' }).click()
  await expect(panel.getByRole('heading', { name: '車站' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(panel).toBeHidden()
  await expect(page.locator('.react-flow__node.play-dim')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the offline HTML export can be played without the app', async ({ page }, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  const project = await page.evaluate(async () => ((await (await fetch('/api/health')).json()) as { project: string }).project)
  const response = await page.request.get(`/api/projects/${project}/exports/html`)
  expect(response.ok()).toBeTruthy()
  const file = testInfo.outputPath('offline-export.html')
  await writeFile(file, await response.body())

  await page.goto(pathToFileURL(file).href)
  await page.getByRole('button', { name: '▶ 試玩路線' }).click()
  const panel = page.locator('#playPanel')
  await expect(panel.getByRole('heading', { name: '車站' })).toBeVisible()
  await page.keyboard.press('1')
  await expect(panel.getByRole('heading', { name: '民宿' })).toBeVisible()
  await expect(panel.locator('button[data-choice]:disabled')).toContainText('investigated_inn')
  await page.locator('.route-node.play-option').filter({ hasText: '是否進山' }).click()
  await panel.getByRole('button', { name: /是/ }).first().click()
  await expect(panel.getByRole('heading', { name: '進山調查' })).toBeVisible()
  await screenshot(page, 'play-03-offline')

  // Reading a node's full page keeps the playthrough, and returning resumes it.
  await panel.getByRole('button', { name: '閱讀完整內容' }).click()
  await expect(page.getByRole('heading', { name: '進山調查', level: 1 })).toBeVisible()
  await page.getByRole('button', { name: '返回路線圖繼續試玩' }).click()
  await expect(page.locator('#playPanel').getByRole('heading', { name: '進山調查' })).toBeVisible()
  await page.locator('#playPanel').getByRole('button', { name: /祠堂遺跡/ }).click()
  await page.locator('#playPanel').getByRole('button', { name: /真相/ }).click()
  await expect(page.locator('#playPanel')).toContainText('抵達結局')
  await page.keyboard.press('Escape')
  await expect(page.locator('#playPanel')).toHaveCount(0)
  await expect(page.locator('.route-node.play-dim')).toHaveCount(0)
  expect(errors).toEqual([])
})
