import { expect, test, type Page } from '@playwright/test'

const budgets = {
  graphApiMs: 2_000,
  assetsApiMs: 3_000,
  initialRenderMs: 12_000,
  searchMs: 3_000,
  assetGridMs: 8_000,
  lastThumbnailMs: 4_000,
}

function collectPageErrors(page: Page) {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  return errors
}

test('200 nodes and 500 thumbnails remain usable within the release budgets', async ({ page, request }) => {
  const pageErrors = collectPageErrors(page)
  const metrics: Record<string, number> = {}

  let startedAt = performance.now()
  const graphResponse = await request.get('http://127.0.0.1:8000/api/projects/project-performance/graph')
  metrics.graphApiMs = performance.now() - startedAt
  expect(graphResponse.ok()).toBeTruthy()
  const graph = await graphResponse.json()
  expect(graph.nodes).toHaveLength(200)
  expect(graph.edges.length).toBeGreaterThanOrEqual(195)

  startedAt = performance.now()
  const assetResponse = await request.get('http://127.0.0.1:8000/api/projects/project-performance/assets')
  metrics.assetsApiMs = performance.now() - startedAt
  expect(assetResponse.ok()).toBeTruthy()
  expect(await assetResponse.json()).toHaveLength(500)
  expect((await request.get('http://127.0.0.1:8000/project-thumbnails/perf-asset-0500.png')).ok()).toBeTruthy()
  const proxiedThumbnailResponse = await request.get('http://127.0.0.1:5173/project-thumbnails/perf-asset-0500.png')
  expect(proxiedThumbnailResponse.ok()).toBeTruthy()
  expect(proxiedThumbnailResponse.headers()['content-type']).toContain('image/png')

  startedAt = performance.now()
  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：\s*大型專案效能測試/ })).toBeVisible()
  await expect(page.locator('.stat-total')).toContainText('200')
  await expect(page.locator('.react-flow__node')).toHaveCount(200)
  await expect(page.locator('.node-cover').first()).toHaveAttribute('src', /\/project-thumbnails\/perf-asset-/)
  metrics.initialRenderMs = performance.now() - startedAt

  startedAt = performance.now()
  await page.getByPlaceholder('搜尋節點／素材').fill('關鍵字-0199')
  await expect(page.locator('.search-results')).toContainText('大型專案正文 199')
  metrics.searchMs = performance.now() - startedAt
  await page.getByTitle('清除搜尋').click()

  startedAt = performance.now()
  await page.locator('.editor-tabs').getByRole('button', { name: '素材', exact: true }).click()
  const assetCards = page.locator('.asset-library-grid figure')
  await expect(assetCards).toHaveCount(500)
  metrics.assetGridMs = performance.now() - startedAt

  startedAt = performance.now()
  const lastAsset = assetCards.last()
  await page.locator('.asset-library-grid').evaluate((grid) => { grid.scrollTop = grid.scrollHeight })
  await expect(lastAsset).toBeVisible()
  await expect(lastAsset).toContainText('效能素材 0500')
  const lastThumbnail = lastAsset.locator('img')
  await lastThumbnail.scrollIntoViewIfNeeded()
  await expect.poll(() => lastThumbnail.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBeTruthy()
  metrics.lastThumbnailMs = performance.now() - startedAt

  const heapBytes = await page.evaluate(() => {
    const memory = (performance as Performance & { memory?: { usedJSHeapSize: number } }).memory
    return memory?.usedJSHeapSize ?? 0
  })
  metrics.heapMB = heapBytes ? heapBytes / 1024 / 1024 : 0

  for (const [name, limit] of Object.entries(budgets)) {
    expect(metrics[name], `${name} exceeded ${limit}ms`).toBeLessThan(limit)
  }
  expect(pageErrors).toEqual([])
  console.log(`[large-project-performance] ${JSON.stringify(Object.fromEntries(Object.entries(metrics).map(([key, value]) => [key, Math.round(value)])))}`)
})
