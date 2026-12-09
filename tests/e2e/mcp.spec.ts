import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const MCP_URL = 'http://127.0.0.1:8000/mcp'

async function screenshot(page: Page, name: string) {
  if (!process.env.ARCADVTOOLS_QA_SCREENSHOTS) return
  await page.waitForTimeout(800)
  await page.screenshot({ path: `${process.env.ARCADVTOOLS_QA_SCREENSHOTS}/${name}.png` })
}

async function callTool(request: APIRequestContext, name: string, args: Record<string, unknown>) {
  const response = await request.post(MCP_URL, { data: { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } } })
  expect(response.ok()).toBeTruthy()
  const body = await response.json() as { result: { isError: boolean; structuredContent?: Record<string, unknown>; content: { text: string }[] } }
  expect(body.result.isError, body.result.content[0]?.text).toBe(false)
  return body.result.structuredContent!
}

test('an AI agent connected over MCP adds chapters that appear live and can be undone', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：/ })).toBeVisible()

  await page.getByRole('button', { name: '設定', exact: true }).click()
  const settings = page.locator('.mcp-settings')
  await expect(settings.getByText('AI 代理連線（MCP）')).toBeVisible()
  await settings.getByRole('radio', { name: /可以修改/ }).click()
  await expect(settings.getByRole('radio', { name: /可以修改/ })).toHaveAttribute('aria-checked', 'true')
  await expect(settings.locator('pre')).toHaveText(MCP_URL)
  await settings.getByRole('tab', { name: 'Grok Build' }).click()
  await expect(settings.locator('pre')).toContainText(`grok mcp add --transport http arcadvtools ${MCP_URL}`)
  await settings.getByRole('tab', { name: 'Codex' }).click()
  await expect(settings.locator('pre')).toContainText('[mcp_servers.arcadvtools]')
  await screenshot(page, 'mcp-01-settings')

  // Act as an agent: preview a plan, then commit it.
  const preview = await callTool(page.request, 'preview_import', { plan: {
    chapters: [{ title: '代理測試章', nodes: [
      { key: 'start', title: '代理測試開場', characters: ['主角'] },
      { key: 'ask', title: '要追上去嗎？', type: 'choice' },
      { key: 'chase', title: '追進巷子' },
      { key: 'stay', title: '留在原地' },
    ], edges: [{ from: 'start', to: 'ask' }, { from: 'ask', to: 'chase', label: '追' }, { from: 'ask', to: 'stay', label: '不追' }] }],
  } })
  await callTool(page.request, 'commit_import', { preview_id: preview.preview_id })

  const toast = page.getByRole('status').filter({ hasText: 'AI 代理新增了 1 個章節、4 個節點' })
  await expect(toast).toBeVisible({ timeout: 10_000 })
  await expect(page.locator('.react-flow__node').filter({ hasText: '代理測試開場' })).toBeInViewport()
  await screenshot(page, 'mcp-02-live-change')

  page.once('dialog', (dialog) => void dialog.accept())
  await toast.getByRole('button', { name: '復原' }).click()
  await expect(toast).toBeHidden()
  await expect(page.locator('.react-flow__node').filter({ hasText: '代理測試開場' })).toHaveCount(0)

  await page.getByRole('button', { name: '設定', exact: true }).click()
  await page.locator('.mcp-settings').getByRole('radio', { name: /關閉/ }).click()
  await expect(page.locator('.mcp-settings').getByRole('radio', { name: /關閉/ })).toHaveAttribute('aria-checked', 'true')
  expect(errors).toEqual([])
})

test('agent edits to existing nodes refresh live without overwriting what the user is typing', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByRole('button', { name: /專案：/ })).toBeVisible()
  expect((await page.request.put('/api/mcp/settings', { data: { mode: 'write' } })).ok()).toBeTruthy()

  // The user is mid-edit on SC002 (debounced save still pending) when the agent renames SC001.
  // After loading, the inspector shows SC002 (the sample's default selection).
  await expect(page.locator('.inspector').getByLabel('節點 ID')).toHaveValue('SC002')
  const summary = page.locator('.inspector').getByLabel('劇情摘要')
  await summary.fill('使用者正在打字的摘要')
  const preview = await callTool(page.request, 'preview_changes', { changes: [
    { op: 'update_node', node: 'SC001', title: '車站（AI 修改）' },
    { op: 'add_node', key: 'note', type: 'note', title: 'AI 備註：月台需要音效', after: 'SC001' },
  ] })
  await callTool(page.request, 'apply_changes', { preview_id: preview.preview_id })

  const toast = page.getByRole('status').filter({ hasText: 'AI 代理修改了路線圖' })
  await expect(toast).toBeVisible({ timeout: 10_000 })
  await expect(page.locator('.react-flow__node').filter({ hasText: '車站（AI 修改）' })).toBeVisible()
  await screenshot(page, 'mcp-03-agent-edit')
  const graph = await (await page.request.get('/api/projects/project-yumachi/graph')).json() as { nodes: { readable_id: string; title: string; summary: string }[] }
  expect(graph.nodes.find((node) => node.readable_id === 'SC001')?.title).toBe('車站（AI 修改）')
  expect(graph.nodes.find((node) => node.readable_id === 'SC002')?.summary).toBe('使用者正在打字的摘要')

  page.once('dialog', (dialog) => void dialog.accept())
  await toast.getByRole('button', { name: '復原' }).click()
  await expect(toast).toBeHidden()
  await expect(page.locator('.react-flow__node').filter({ hasText: '車站（AI 修改）' })).toHaveCount(0)
  await page.request.put('/api/mcp/settings', { data: { mode: 'off' } })
  expect(errors).toEqual([])
})
