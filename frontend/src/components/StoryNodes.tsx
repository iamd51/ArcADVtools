import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { Circle, Clapperboard, Diamond, Flag, Gamepad2, GitBranch, GitMerge, Link2, StickyNote, Swords } from 'lucide-react'
import type { StoryNodeViewData } from '../types'
import { t } from '../i18n'

type StoryFlowNode = Node<StoryNodeViewData>

function canvasCoverUrl(url: string) {
  return url.startsWith('/project-assets/') ? url.replace('/project-assets/', '/project-thumbnails/') : url
}

function KindIcon({ type, size = 13 }: { type: StoryNodeViewData['node_type']; size?: number }) {
  if (type === 'choice') return <GitBranch size={size} />
  if (type === 'condition') return <Diamond size={size} />
  if (type === 'battle') return <Swords size={size} />
  if (type === 'minigame') return <Gamepad2 size={size} />
  if (type === 'cutscene') return <Clapperboard size={size} />
  if (type === 'junction') return <GitMerge size={size} />
  if (type === 'ending') return <Flag size={size} />
  if (type === 'note' || type === 'info') return <StickyNote size={size} />
  return <Circle size={size} />
}

function NodeHeader({ data }: { data: StoryNodeViewData }) {
  return (
    <div className="node-header">
      <span className="node-kind-icon"><KindIcon type={data.node_type} /></span>
      <strong>{data.readable_id}</strong>
      <span>{data.title}</span>
    </div>
  )
}

export function SceneNode({ data, selected }: NodeProps<StoryFlowNode>) {
  return (
    <div className={`story-node scene-node type-${data.node_type} density-${data.view_density ?? 'rich'} status-${data.status} ${selected ? 'is-selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <NodeHeader data={data} />
      {data.cover_url && <img className="node-cover" src={canvasCoverUrl(data.cover_url)} alt="" loading="lazy" decoding="async" />}
      <p>{data.summary}</p>
      <div className="node-footer"><span>{data.status === 'final' ? t('已定稿') : data.status === 'review' ? t('待確認') : t('進行中')}</span><Link2 size={13} /></div>
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

export function ChoiceNode({ data, selected }: NodeProps<StoryFlowNode>) {
  return (
    <div className={`choice-node-wrap density-${data.view_density ?? 'rich'} ${selected ? 'is-selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <div className="choice-diamond">
        <div><GitBranch size={16} /><strong>{data.readable_id}</strong><span>{data.title}</span></div>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

export function ConditionNode({ data, selected }: NodeProps<StoryFlowNode>) {
  return (
    <div className={`story-node compact-node density-${data.view_density ?? 'rich'} ${selected ? 'is-selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <div className="node-header"><Diamond size={14} /><strong>{data.readable_id}</strong><span>{data.title}</span></div>
      <p>{t('條件：')}{data.condition_expression || t('尚未設定')}</p>
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

export function JunctionNode({ data, selected }: NodeProps<StoryFlowNode>) {
  return (
    <div className={`junction-node density-${data.view_density ?? 'rich'} ${selected ? 'is-selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <GitMerge size={16} /><strong>{data.readable_id}</strong><span>{data.title}</span>
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

export function NoteNode({ data, selected }: NodeProps<StoryFlowNode>) {
  return (
    <div className={`story-node note-node density-${data.view_density ?? 'rich'} ${selected ? 'is-selected' : ''}`}>
      <div className="node-header"><StickyNote size={14} /><strong>{data.readable_id}</strong><span>{data.title}</span></div>
      <p>{data.summary || data.developer_notes || t('尚未填寫備註')}</p>
    </div>
  )
}

export function EndingNode({ data, selected }: NodeProps<StoryFlowNode>) {
  return (
    <div className={`story-node ending-node density-${data.view_density ?? 'rich'} ${selected ? 'is-selected' : ''}`}>
      <Handle type="target" position={Position.Top} />
      <div className="node-header"><Flag size={15} /><strong>{data.readable_id}</strong><span>{data.title}</span></div>
      <p>{data.summary}</p>
    </div>
  )
}

export const storyNodeTypes = {
  scene: SceneNode,
  choice: ChoiceNode,
  condition: ConditionNode,
  battle: SceneNode,
  minigame: SceneNode,
  cutscene: SceneNode,
  junction: JunctionNode,
  ending: EndingNode,
  note: NoteNode,
  info: NoteNode,
}
