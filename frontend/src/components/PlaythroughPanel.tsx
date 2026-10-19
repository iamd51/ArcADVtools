import { useEffect, useMemo, useState } from 'react'
import { ChevronLeft, CircleSlash, Flag, Play, RotateCcw, X } from 'lucide-react'
import { getStoryNodeType } from '../nodeTypes'
import { describeVariables, formatValue, isRouteEnd, type PlaythroughChoice, type PlaythroughModel, type PlaythroughSession } from '../playthrough'
import type { StoryNodeData } from '../types'

interface Props {
  model: PlaythroughModel
  session: PlaythroughSession
  choices: PlaythroughChoice[]
  nodes: StoryNodeData[]
  startNodeId: string
  selectedNodeId: string | null
  ignoreConditions: boolean
  onIgnoreConditions: (value: boolean) => void
  onChoose: (edgeId: string) => void
  onBack: () => void
  onRestart: (startNodeId: string) => void
  onExit: () => void
}

function isTyping(target: EventTarget | null) {
  const element = target as HTMLElement | null
  return Boolean(element && (element.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(element.tagName)))
}

export function PlaythroughPanel({ model, session, choices, nodes, startNodeId, selectedNodeId, ignoreConditions, onIgnoreConditions, onChoose, onBack, onRestart, onExit }: Props) {
  const [detail, setDetail] = useState<'path' | 'flags'>('path')
  const node = nodes.find((item) => item.id === session.nodeId)
  const nodeById = useMemo(() => new Map(nodes.map((item) => [item.id, item])), [nodes])
  const ended = isRouteEnd(model, session)
  const variables = describeVariables(model, session)
  const startable = model.ordered

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (isTyping(event.target) || event.ctrlKey || event.metaKey || event.altKey) return
      const number = Number(event.key)
      if (Number.isInteger(number) && number >= 1 && number <= choices.length) {
        const choice = choices[number - 1]
        if (choice.available || ignoreConditions) { event.preventDefault(); onChoose(choice.edge.id) }
      } else if (event.key === 'Backspace' && session.previous) {
        event.preventDefault(); onBack()
      } else if (event.key === 'Escape') {
        event.preventDefault(); onExit()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [choices, ignoreConditions, onBack, onChoose, onExit, session.previous])

  if (!node) return null
  const type = getStoryNodeType(node.node_type)
  return <aside className="playthrough-panel" aria-label="試玩模式">
    <header>
      <span className="playthrough-badge"><Play size={12} />試玩模式</span>
      <button className="playthrough-close" aria-label="結束試玩" title="結束試玩（Esc）" onClick={onExit}><X size={15} /></button>
    </header>
    <label className="playthrough-start">起點
      <select aria-label="試玩起點" value={startNodeId} onChange={(event) => onRestart(event.target.value)}>{startable.map((item) => <option key={item.id} value={item.id}>{item.readable_id}　{item.title}</option>)}</select>
    </label>
    {selectedNodeId && selectedNodeId !== startNodeId && selectedNodeId !== session.nodeId && nodeById.has(selectedNodeId) && model.nodes.has(selectedNodeId) && <button className="playthrough-from-selected" onClick={() => onRestart(selectedNodeId)}>改從選取的 {nodeById.get(selectedNodeId)?.readable_id} 開始</button>}

    <section className="playthrough-current" aria-live="polite">
      <span style={{ color: type.color }}>{node.readable_id} · {type.label} · 第 {session.path.length} 步</span>
      <h3>{node.title}</h3>
      {node.summary && <p>{node.summary}</p>}
      {(node.characters || node.location || node.time) && <small>{[node.characters && `登場：${node.characters}`, node.location && `地點：${node.location}`, node.time && `時間：${node.time}`].filter(Boolean).join('　')}</small>}
      {session.changes.length > 0 && <div className="playthrough-changes">{session.changes.map((change, index) => <span key={`${change.name}-${index}`}>{change.name}：{formatValue(change.before)} → <b>{formatValue(change.after)}</b></span>)}</div>}
    </section>

    {ended ? <section className="playthrough-end">
      <Flag size={18} />
      <div><strong>{node.node_type === 'ending' ? '抵達結局' : '這條路線沒有後續'}</strong><span>共 {session.path.length} 個節點{session.path.some((step) => step.forced) ? '，其中有忽略條件的選擇' : ''}</span></div>
    </section> : <section className="playthrough-choices">
      <h4>{choices.length > 1 ? '選擇下一步' : '下一步'}</h4>
      {choices.map((choice, index) => {
        const enabled = choice.available || ignoreConditions
        const target = choice.target
        return <button key={choice.edge.id} className={`${choice.available ? '' : 'blocked'} ${choice.unknown ? 'unknown' : ''}`} disabled={!enabled} onClick={() => onChoose(choice.edge.id)}>
          <kbd>{index + 1}</kbd>
          <span>
            <strong>{choice.label}</strong>
            {target && choice.label !== `${target.readable_id} ${target.title}` && <small>→ {target.readable_id} {target.title}</small>}
            {choice.reason && <em>{choice.available ? '' : <CircleSlash size={11} />}{choice.reason}</em>}
          </span>
        </button>
      })}
    </section>}

    <footer>
      <button disabled={!session.previous} onClick={onBack} title="上一步（Backspace）"><ChevronLeft size={13} />上一步</button>
      <button onClick={() => onRestart(startNodeId)}><RotateCcw size={12} />重新開始</button>
      <label><input type="checkbox" checked={ignoreConditions} onChange={(event) => onIgnoreConditions(event.target.checked)} />忽略條件</label>
    </footer>

    <section className="playthrough-detail">
      <div role="tablist">
        <button role="tab" aria-selected={detail === 'path'} className={detail === 'path' ? 'active' : ''} onClick={() => setDetail('path')}>走過的路徑</button>
        <button role="tab" aria-selected={detail === 'flags'} className={detail === 'flags' ? 'active' : ''} onClick={() => setDetail('flags')}>旗標狀態{variables.length ? `（${variables.length}）` : ''}</button>
      </div>
      {detail === 'path' ? <ol className="playthrough-path">{session.path.map((step, index) => {
        const item = nodeById.get(step.nodeId)
        return <li key={`${step.nodeId}-${index}`} className={index === session.path.length - 1 ? 'current' : ''}>{step.label && <em>{step.label}{step.forced ? '（忽略條件）' : ''}</em>}<b>{item?.readable_id}</b>{item?.title}</li>
      })}</ol> : variables.length ? <table className="playthrough-flags"><tbody>{variables.map((variable) => <tr key={variable.name} className={variable.value !== variable.initial ? 'changed' : ''}><th title={variable.description}>{variable.name}</th><td>{formatValue(variable.value)}</td></tr>)}</tbody></table> : <p className="playthrough-empty">這個專案還沒有定義變數。</p>}
    </section>
    <p className="playthrough-hint">點路線圖上亮起的格子，或按數字鍵選擇；Backspace 上一步、Esc 結束。</p>
  </aside>
}
