type StoryNodeType = 'scene' | 'choice' | 'condition' | 'battle' | 'minigame' | 'cutscene' | 'junction' | 'ending' | 'note' | 'info'

interface PublishNode {
  id: string
  chapter_id: string
  chapter_title: string
  readable_id: string
  node_type: StoryNodeType
  title: string
  summary: string
  status: string
  position_x: number
  position_y: number
  location: string
  time: string
  characters: string
  cover_data_url: string
  document_excerpt: string
}

interface PublishEdge {
  id: string
  source_node_id: string
  target_node_id: string
  label: string
  edge_type: string
  condition_expression: string
}

interface FigmaPublishPayload {
  format: 'arcadv-figma-publish'
  version: 1
  published_at: string
  revision: string
  project: { id: string; name: string; description: string }
  nodes: PublishNode[]
  edges: PublishEdge[]
  canvas: { node_width: number; node_height: number; padding: number }
}

const ENDPOINTS = [
  'http://127.0.0.1:47653/api/figma/publish/latest',
  'http://127.0.0.1:8000/api/figma/publish/latest',
]
const PROJECT_KEY = 'arcadv-project-id'
const REVISION_KEY = 'arcadv-publish-revision'
const FONT_REGULAR: FontName = { family: 'Inter', style: 'Regular' }
const FONT_MEDIUM: FontName = { family: 'Inter', style: 'Medium' }

const typeColors: Record<StoryNodeType, { accent: string; tint: string }> = {
  scene: { accent: '#2474D2', tint: '#EAF3FF' },
  choice: { accent: '#C98716', tint: '#FFF7E6' },
  condition: { accent: '#6D58B1', tint: '#F2EEFF' },
  battle: { accent: '#DC5A43', tint: '#FFF2EE' },
  minigame: { accent: '#7C5CE0', tint: '#F5F1FF' },
  cutscene: { accent: '#0F8F83', tint: '#EAFBF8' },
  junction: { accent: '#47718F', tint: '#EEF6FB' },
  ending: { accent: '#D14D5A', tint: '#FFF0F1' },
  note: { accent: '#9A6B24', tint: '#FFF9E8' },
  info: { accent: '#53657D', tint: '#EEF2F6' },
}

function solid(hex: string, opacity = 1): SolidPaint {
  const value = hex.replace('#', '')
  return {
    type: 'SOLID',
    color: {
      r: parseInt(value.slice(0, 2), 16) / 255,
      g: parseInt(value.slice(2, 4), 16) / 255,
      b: parseInt(value.slice(4, 6), 16) / 255,
    },
    opacity,
  }
}

function compact(value: string, limit: number): string {
  const text = String(value || '').replace(/\s+/g, ' ').trim()
  return text.length > limit ? `${text.slice(0, Math.max(0, limit - 1))}…` : text
}

function addText(parent: FrameNode, value: string, x: number, y: number, width: number, size: number, color: string, medium = false): TextNode {
  const node = figma.createText()
  node.fontName = medium ? FONT_MEDIUM : FONT_REGULAR
  node.characters = value
  node.fontSize = size
  node.fills = [solid(color)]
  node.textAutoResize = 'HEIGHT'
  node.resize(width, Math.max(node.height, size + 2))
  node.x = x
  node.y = y
  parent.appendChild(node)
  return node
}

function addCover(card: FrameNode, dataUrl: string, width: number): void {
  const rectangle = figma.createRectangle()
  rectangle.name = '封面'
  rectangle.resize(width, 62)
  rectangle.cornerRadius = 8
  rectangle.x = 0
  rectangle.y = 0
  rectangle.fills = [solid('#DCE6F2')]
  if (dataUrl.startsWith('data:image/') && dataUrl.includes(',')) {
    try {
      const bytes = figma.base64Decode(dataUrl.slice(dataUrl.indexOf(',') + 1))
      const image = figma.createImage(bytes)
      rectangle.fills = [{ type: 'IMAGE', imageHash: image.hash, scaleMode: 'FILL' }]
    } catch {
      rectangle.fills = [solid('#DCE6F2')]
    }
  }
  card.appendChild(rectangle)
}

async function fetchLatest(): Promise<FigmaPublishPayload> {
  const messages: string[] = []
  for (const endpoint of ENDPOINTS) {
    try {
      const response = await fetch(endpoint)
      if (!response.ok) {
        messages.push(`${response.status} ${endpoint}`)
        continue
      }
      const payload = await response.json() as FigmaPublishPayload
      if (payload.format !== 'arcadv-figma-publish' || payload.version !== 1) throw new Error('發佈格式不相容')
      return payload
    } catch (error) {
      messages.push(error instanceof Error ? error.message : String(error))
    }
  }
  throw new Error(`找不到敘事工坊最新發佈。請先開啟敘事工坊並按下 Figma。${messages.length ? `\n${messages.join('\n')}` : ''}`)
}

function removePreviousPublish(projectId: string): void {
  const existing = figma.currentPage.findOne((node) => node.getPluginData(PROJECT_KEY) === projectId)
  existing?.remove()
}

function createEdge(root: FrameNode, edge: PublishEdge, positions: Map<string, { x: number; y: number }>, cardWidth: number, cardHeight: number): void {
  const source = positions.get(edge.source_node_id)
  const target = positions.get(edge.target_node_id)
  if (!source || !target) return
  const startX = source.x + cardWidth
  const startY = source.y + cardHeight / 2
  const endX = target.x
  const endY = target.y + cardHeight / 2
  const dx = endX - startX
  const dy = endY - startY
  const length = Math.max(1, Math.hypot(dx, dy))
  const line = figma.createLine()
  line.name = compact(edge.label || edge.condition_expression || '下一節點', 42)
  line.resize(length, 0)
  line.x = startX
  line.y = startY
  line.rotation = Math.atan2(dy, dx) * 180 / Math.PI
  line.strokes = [solid(edge.edge_type === 'condition' ? '#8A69C4' : '#718096')]
  line.strokeWeight = edge.edge_type === 'condition' ? 2.5 : 2
  line.opacity = 0.78
  root.appendChild(line)

  const label = compact(edge.label || edge.condition_expression, 36)
  if (label) addText(root, label, (startX + endX) / 2 - 55, (startY + endY) / 2 - 18, 110, 10, '#586579', true)
}

function createCard(root: FrameNode, storyNode: PublishNode, position: { x: number; y: number }, width: number, height: number): FrameNode {
  const colors = typeColors[storyNode.node_type] || typeColors.info
  const card = figma.createFrame()
  card.name = `${storyNode.readable_id} ${storyNode.title}`
  card.resize(width, height)
  card.x = position.x
  card.y = position.y
  card.cornerRadius = 8
  card.clipsContent = true
  card.fills = [solid('#FFFFFF')]
  card.strokes = [solid(colors.accent)]
  card.strokeWeight = 1.5
  card.effects = [{ type: 'DROP_SHADOW', color: { r: 0.08, g: 0.13, b: 0.21, a: 0.14 }, offset: { x: 0, y: 4 }, radius: 12, spread: 0, visible: true, blendMode: 'NORMAL' }]
  card.setPluginData('arcadv-node-id', storyNode.id)
  root.appendChild(card)

  addCover(card, storyNode.cover_data_url, width)
  const accent = figma.createRectangle()
  accent.name = '節點類型'
  accent.resize(5, height - 62)
  accent.x = 0
  accent.y = 62
  accent.fills = [solid(colors.accent)]
  card.appendChild(accent)
  addText(card, `${storyNode.readable_id} · ${storyNode.chapter_title || '未分章'}`, 14, 72, width - 28, 10, colors.accent, true)
  addText(card, compact(storyNode.title, 34), 14, 90, width - 28, 15, '#172033', true)
  addText(card, compact(storyNode.summary || storyNode.document_excerpt || '尚未填寫摘要', 88), 14, 116, width - 28, 10, '#5F6D80')
  const meta = [storyNode.location, storyNode.time, storyNode.characters].filter(Boolean).join(' · ') || storyNode.status
  addText(card, compact(meta, 48), 14, height - 20, width - 28, 9, '#7A8698')
  return card
}

async function importPublish(payload: FigmaPublishPayload): Promise<FrameNode> {
  await Promise.all([figma.loadFontAsync(FONT_REGULAR), figma.loadFontAsync(FONT_MEDIUM)])
  removePreviousPublish(payload.project.id)
  const cardWidth = payload.canvas.node_width || 260
  const cardHeight = payload.canvas.node_height || 180
  const padding = payload.canvas.padding || 120
  const minX = Math.min(...payload.nodes.map((node) => node.position_x), 0)
  const minY = Math.min(...payload.nodes.map((node) => node.position_y), 0)
  const positions = new Map(payload.nodes.map((node) => [node.id, {
    x: node.position_x - minX + padding,
    y: node.position_y - minY + padding + 56,
  }]))
  const maxX = Math.max(...Array.from(positions.values()).map((item) => item.x + cardWidth), cardWidth + padding)
  const maxY = Math.max(...Array.from(positions.values()).map((item) => item.y + cardHeight), cardHeight + padding)

  const root = figma.createFrame()
  root.name = `敘事工坊｜${payload.project.name}`
  root.resize(maxX + padding, maxY + padding)
  root.x = figma.viewport.center.x - root.width / 2
  root.y = figma.viewport.center.y - root.height / 2
  root.fills = [solid('#F5F7FA')]
  root.clipsContent = false
  root.setPluginData(PROJECT_KEY, payload.project.id)
  root.setPluginData(REVISION_KEY, payload.revision)
  addText(root, payload.project.name, padding, 34, root.width - padding * 2, 24, '#172033', true)
  addText(root, `敘事工坊路線圖 · 發佈 ${payload.published_at}`, padding, 68, root.width - padding * 2, 10, '#687386')

  for (const edge of payload.edges) createEdge(root, edge, positions, cardWidth, cardHeight)
  for (const node of payload.nodes) {
    const position = positions.get(node.id)
    if (position) createCard(root, node, position, cardWidth, cardHeight)
  }
  return root
}

async function main(): Promise<void> {
  try {
    figma.notify('正在讀取敘事工坊最新發佈…', { timeout: 2500 })
    const payload = await fetchLatest()
    const root = await importPublish(payload)
    figma.currentPage.selection = [root]
    figma.viewport.scrollAndZoomIntoView([root])
    figma.notify(`已匯入「${payload.project.name}」：${payload.nodes.length} 個節點、${payload.edges.length} 條連線`, { timeout: 5000 })
  } catch (error) {
    figma.notify(error instanceof Error ? error.message : '無法匯入敘事工坊發佈', { error: true, timeout: 8000 })
  } finally {
    figma.closePlugin()
  }
}

void main()
