import { expect, test, type Page } from '@playwright/test'

const NOTION_PAGE = `# 試作企劃

## 01｜共通主線
\`\`\`mermaid
flowchart TD
  S["序章完成<br/>主角入住旅館"] --> A["打工生活"]
  A --> GATE{"取得鑰匙？"}
  GATE -->|是| DOOR["打開舊門"]
  GATE -->|否| SEARCH["繼續搜尋小遊戲"]
  SEARCH --> GATE
  DOOR --> FIN["結局：夏日祭典"]
  A -.-> SIDE["角色支線"]
\`\`\`

## 02｜支線
\`\`\`mermaid
graph LR
  P1[支線一] & P2[支線二] --> J((匯合)) --> B[迎戰守門怪異]
\`\`\`
`

async function screenshot(page: Page, name: string) {
  if (process.env.ARCADVTOOLS_QA_SCREENSHOTS) await page.screenshot({ path: `${process.env.ARCADVTOOLS_QA_SCREENSHOTS}/${name}.png` })
}

async function fetchGraph(page: Page) {
  return page.evaluate(async () => {
    const health = await (await fetch('/api/health')).json() as { project: string }
    return (await fetch(`/api/projects/${health.project}/graph`)).json() as Promise<{ nodes: { id: string; title: string; chapter_id: string; node_type: string; position_x: number; position_y: number; character_ids: string[]; time: string }[]; chapters: { id: string; title: string }[]; edges: { source_node_id: string; edge_type: string }[]; characters: { id: string; name: string }[] }>
  })
}

test('Mermaid flowcharts from Notion become laid-out chapters, and auto layout can be undone', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：/ })).toBeVisible()
  const before = await fetchGraph(page)
  const toolbar = await page.locator('.canvas-toolbar').boundingBox()
  const controls = await page.locator('.react-flow__controls').boundingBox()
  expect(toolbar && controls && toolbar.x + toolbar.width <= controls.x).toBeTruthy()

  await page.locator('.new-node-wrap').getByRole('button', { name: '新增節點' }).click()
  await page.getByRole('button', { name: /從規劃匯入/ }).click()
  const dialog = page.getByRole('dialog', { name: '從規劃產生路線圖' })
  await dialog.getByLabel('規劃內容').fill(NOTION_PAGE)
  await screenshot(page, '01-import-source')
  await dialog.getByRole('button', { name: '解析並預覽' }).click()
  await expect(dialog.getByText(/Mermaid 流程圖/).first()).toBeVisible()
  await expect(dialog.getByText(/將建立\s*2\s*個章節/)).toBeVisible()
  await dialog.getByRole('button', { name: '檢查節點' }).first().click()
  await expect(dialog.getByLabel('取得鑰匙？ 的節點類型')).toHaveValue('condition')
  await expect(dialog.getByLabel('繼續搜尋小遊戲 的節點類型')).toHaveValue('minigame')
  await dialog.getByLabel('打工生活 的節點類型').selectOption('cutscene')
  await screenshot(page, '02-import-preview')
  await dialog.getByRole('button', { name: /^匯入 \d+ 個節點$/ }).click()
  await expect(dialog).toBeHidden()

  const after = await fetchGraph(page)
  const newChapters = after.chapters.filter((chapter) => !before.chapters.some((item) => item.id === chapter.id))
  expect(newChapters.map((chapter) => chapter.title)).toEqual(['01｜共通主線', '02｜支線'])
  const imported = after.nodes.filter((node) => newChapters.some((chapter) => chapter.id === node.chapter_id))
  expect(imported).toHaveLength(11)
  expect(imported.find((node) => node.title === '打工生活')?.node_type).toBe('cutscene')
  expect(imported.find((node) => node.title === '結局：夏日祭典')?.node_type).toBe('ending')
  expect(after.edges.filter((edge) => edge.edge_type === 'reference').length).toBeGreaterThan(before.edges.filter((edge) => edge.edge_type === 'reference').length)
  // Imported diagrams are placed below the existing map and laid out without overlapping cards.
  const lowestExisting = Math.max(...before.nodes.map((node) => node.position_y))
  expect(Math.min(...imported.map((node) => node.position_y))).toBeGreaterThan(lowestExisting)
  for (const [index, left] of imported.entries()) {
    for (const right of imported.slice(index + 1)) {
      expect(Math.abs(left.position_x - right.position_x) >= 140 || Math.abs(left.position_y - right.position_y) >= 40).toBeTruthy()
    }
  }
  await expect(page.locator('.react-flow__node').filter({ hasText: '序章完成' })).toBeVisible()
  await screenshot(page, '03-imported-canvas')

  await page.getByRole('button', { name: '自動排版' }).click()
  await page.getByRole('radio', { name: '由上到下' }).click()
  await screenshot(page, '04-layout-popover')
  await page.getByRole('button', { name: '開始排版' }).click()
  await expect(page.locator('.saving, .save-status').first()).toBeVisible({ timeout: 1000 }).catch(() => undefined)
  await expect.poll(async () => JSON.stringify((await fetchGraph(page)).nodes.map((node) => [node.position_x, node.position_y]))).not.toBe(JSON.stringify(after.nodes.map((node) => [node.position_x, node.position_y])))
  await screenshot(page, '05-auto-layout')

  await page.getByRole('button', { name: '自動排版' }).click()
  await page.getByRole('button', { name: '復原上次排版' }).click()
  await expect.poll(async () => JSON.stringify((await fetchGraph(page)).nodes.map((node) => [node.id, node.position_x, node.position_y]))).toBe(JSON.stringify(after.nodes.map((node) => [node.id, node.position_x, node.position_y])))
  expect(errors).toEqual([])
})

const OUTLINE_PAGE = `## 第 1 章：怪事
**登場角色：** 主角、新角色乙
### 1-1 委託上門
**本節登場角色：** 主角、新角色乙
**時間：** 深夜
新角色乙說：「公司出事了。」
### 1-2 藥鋪遇襲
**本節登場角色：** 主角
**戰鬥敵人：** 躁動的怪異
（戰鬥）
## 第 2 章：追查
### 2-1 線索
主角整理線索。
`

test('a chapter outline becomes linked scenes and battles with new character cards', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：/ })).toBeVisible()
  const before = await fetchGraph(page)
  await page.locator('.new-node-wrap').getByRole('button', { name: '新增節點' }).click()
  await page.getByRole('button', { name: /從規劃匯入/ }).click()
  const dialog = page.getByRole('dialog', { name: '從規劃產生路線圖' })
  await dialog.getByRole('radio', { name: '章節大綱' }).click()
  await dialog.getByLabel('規劃內容').fill(OUTLINE_PAGE)
  await dialog.getByRole('button', { name: '解析並預覽' }).click()
  await expect(dialog.getByText(/將建立\s*2\s*個章節、\s*4\s*個節點、\s*3\s*條連線/)).toBeVisible()
  const createCards = dialog.getByRole('checkbox', { name: /位新角色建立角色卡/ })
  await expect(createCards).toBeChecked()
  await expect(dialog.getByText(/新角色乙/).first()).toBeVisible()
  await screenshot(page, '06-outline-preview')
  await dialog.getByRole('button', { name: '匯入 4 個節點' }).click()
  await expect(dialog).toBeHidden()

  const after = await fetchGraph(page)
  const card = after.characters.find((item) => item.name === '新角色乙')
  expect(card).toBeTruthy()
  const scene = after.nodes.find((node) => node.title === '1-1 委託上門')!
  expect(scene.character_ids).toContain(card!.id)
  expect(scene.time).toBe('深夜')
  expect(after.nodes.find((node) => node.title === '戰鬥：躁動的怪異')?.node_type).toBe('battle')
  expect(after.nodes.length - before.nodes.length).toBe(4)
  await expect(page.locator('.react-flow__node').filter({ hasText: '委託上門' })).toBeInViewport()
  await screenshot(page, '07-outline-canvas')
  expect(errors).toEqual([])
})
