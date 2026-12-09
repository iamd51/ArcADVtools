import { ArrowLeft, ChevronLeft, ChevronRight } from 'lucide-react'
import { getStoryNodeType } from '../nodeTypes'
import { useStoryStore } from '../store'
import { BottomEditor } from './BottomEditor'
import { Inspector } from './Inspector'
import { t } from '../i18n'

const statusLabels: Record<string, string> = {
  draft: t('草稿'),
  in_progress: t('進行中'),
  review: t('待確認'),
  final: t('已定稿'),
}

export function NodeWorkspace() {
  const graph = useStoryStore((state) => state.graph)
  const selectedNodeId = useStoryStore((state) => state.selectedNodeId)
  const openNodePage = useStoryStore((state) => state.openNodePage)
  const closeNodePage = useStoryStore((state) => state.closeNodePage)
  const forceSave = useStoryStore((state) => state.forceSave)
  const nodePageReturnView = useStoryStore((state) => state.nodePageReturnView)
  const backLabel = nodePageReturnView === 'revisions' ? t('返回版本中心') : t('返回路線圖')
  const node = graph?.nodes.find((item) => item.id === selectedNodeId)

  if (!graph || !node) {
    return (
      <main className="node-workspace node-workspace-empty">
        <button type="button" onClick={closeNodePage}><ArrowLeft size={16} />{backLabel}</button>
        <strong>{t('找不到目前節點')}</strong>
      </main>
    )
  }

  const chapterOrder = new Map([...graph.chapters].sort((a, b) => a.sort_order - b.sort_order).map((chapter, index) => [chapter.id, index]))
  const orderedNodes = [...graph.nodes].sort((a, b) => (
    (chapterOrder.get(a.chapter_id) ?? 0) - (chapterOrder.get(b.chapter_id) ?? 0)
    || a.position_y - b.position_y
    || a.position_x - b.position_x
    || a.readable_id.localeCompare(b.readable_id)
  ))
  const nodeIndex = orderedNodes.findIndex((item) => item.id === node.id)
  const previousNode = nodeIndex > 0 ? orderedNodes[nodeIndex - 1] : null
  const nextNode = nodeIndex >= 0 && nodeIndex < orderedNodes.length - 1 ? orderedNodes[nodeIndex + 1] : null
  const chapter = graph.chapters.find((item) => item.id === node.chapter_id)
  const nodeType = getStoryNodeType(node.node_type)
  const navigateToNode = async (id: string) => {
    await forceSave()
    openNodePage(id)
  }

  return (
    <main className="node-workspace" aria-label={node.readable_id + ' ' + node.title + t(' 完整編輯頁面')}>
      <header className="node-workspace-header">
        <button className="node-page-back" type="button" onClick={closeNodePage} title={`${backLabel}（Esc）`}><ArrowLeft size={16} />{backLabel}</button>
        <div className="node-page-identity">
          <span style={{ color: nodeType.color }}>{node.readable_id} · {nodeType.label}</span>
          <strong>{node.title}</strong>
          <small>{chapter?.title ?? t('未分類章節')}</small>
        </div>
        <span className={'node-page-status status-' + node.status}>{statusLabels[node.status] ?? node.status}</span>
        <nav className="node-page-navigation" aria-label={t('切換節點')}>
          <button type="button" disabled={!previousNode} onClick={() => previousNode && void navigateToNode(previousNode.id)} title={previousNode ? previousNode.readable_id + ' ' + previousNode.title : t('已是第一個節點')}><ChevronLeft size={15} />{t('上一個')}</button>
          <span>{nodeIndex + 1} / {orderedNodes.length}</span>
          <button type="button" disabled={!nextNode} onClick={() => nextNode && void navigateToNode(nextNode.id)} title={nextNode ? nextNode.readable_id + ' ' + nextNode.title : t('已是最後一個節點')}>{t('下一個')}<ChevronRight size={15} /></button>
        </nav>
      </header>
      <div className="node-workspace-body">
        <BottomEditor mode="page" />
        <Inspector />
      </div>
    </main>
  )
}
