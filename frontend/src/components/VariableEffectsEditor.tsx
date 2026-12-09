import { ArrowDown, ArrowUp, GitBranch, Plus, Trash2, Variable as VariableIcon } from 'lucide-react'
import { useMemo } from 'react'
import { useStoryStore } from '../store'
import type { Variable, VariableEffect } from '../types'
import { t } from '../i18n'

const OPERATION_OPTIONS: Record<string, { value: VariableEffect['operation']; label: string }[]> = {
  boolean: [{ value: 'set', label: t('設為') }, { value: 'toggle', label: t('切換真假') }],
  integer: [{ value: 'set', label: t('設為') }, { value: 'add', label: t('增加') }, { value: 'subtract', label: t('減少') }],
  string: [{ value: 'set', label: t('設為') }],
}

function defaultValue(variable: Variable) {
  if (variable.data_type === 'boolean') return 'true'
  if (variable.data_type === 'integer') return '1'
  return ''
}

function ValueControl({ effect, variable, onChange }: { effect: VariableEffect; variable: Variable; onChange: (value: string) => void }) {
  if (effect.operation === 'toggle') return <span className="effect-no-value">{t('不需設定值')}</span>
  if (variable.data_type === 'boolean') {
    return <select aria-label={t('旗標值')} value={effect.value} onChange={(event) => onChange(event.target.value)}><option value="true">true</option><option value="false">false</option></select>
  }
  return <input aria-label={t('旗標值')} type={variable.data_type === 'integer' ? 'number' : 'text'} value={effect.value} onChange={(event) => onChange(event.target.value)} placeholder={variable.data_type === 'integer' ? '0' : t('輸入文字')} />
}

export function VariableEffectsEditor({ nodeId }: { nodeId: string }) {
  const variables = useStoryStore((state) => state.graph?.variables ?? [])
  const allEffects = useStoryStore((state) => state.graph?.variable_effects ?? [])
  const updateVariableEffects = useStoryStore((state) => state.updateVariableEffects)
  const effects = useMemo(() => allEffects.filter((effect) => effect.node_id === nodeId).sort((a, b) => a.sort_order - b.sort_order), [allEffects, nodeId])
  const variableById = useMemo(() => new Map(variables.map((variable) => [variable.id, variable])), [variables])

  const replace = (next: VariableEffect[]) => updateVariableEffects(nodeId, next)
  const patch = (id: string, updates: Partial<VariableEffect>) => replace(effects.map((effect) => effect.id === id ? { ...effect, ...updates } : effect))
  const add = () => {
    const variable = variables[0]
    if (!variable) return
    replace([...effects, {
      id: `effect-${crypto.randomUUID()}`, node_id: nodeId, variable_id: variable.id,
      sort_order: effects.length + 1, timing: 'exit', operation: 'set', value: defaultValue(variable),
    }])
  }
  const selectVariable = (effect: VariableEffect, variableId: string) => {
    const variable = variableById.get(variableId)
    if (!variable) return
    patch(effect.id, { variable_id: variableId, operation: 'set', value: defaultValue(variable) })
  }
  const selectOperation = (effect: VariableEffect, operation: VariableEffect['operation']) => {
    const variable = variableById.get(effect.variable_id)
    patch(effect.id, { operation, value: operation === 'toggle' ? '' : effect.value || (variable ? defaultValue(variable) : '') })
  }
  const move = (index: number, direction: -1 | 1) => {
    const target = index + direction
    if (target < 0 || target >= effects.length) return
    const next = [...effects]
    ;[next[index], next[target]] = [next[target], next[index]]
    replace(next)
  }

  return <div className="variable-effects-editor">
    <header>
      <div><GitBranch size={18} /><div><strong>{t('節點旗標變更')}</strong><span>{t('依順序套用，輸出時會保留給企劃與程式使用。')}</span></div></div>
      <button onClick={add} disabled={!variables.length}><Plus size={14} />{t('新增效果')}</button>
    </header>
    {!variables.length ? <div className="effect-empty"><VariableIcon size={25} /><strong>{t('尚未建立專案變數')}</strong><p>{t('請先從左側「變數」新增旗標，再回到這裡設定節點效果。')}</p></div>
      : !effects.length ? <div className="effect-empty"><GitBranch size={25} /><strong>{t('這個節點不會修改旗標')}</strong><p>{t('新增效果後，可設定進入或完成節點時要改變的變數。')}</p><button onClick={add}><Plus size={13} />{t('新增第一個效果')}</button></div>
      : <div className="effect-list">{effects.map((effect, index) => {
        const variable = variableById.get(effect.variable_id) ?? variables[0]
        const operations = OPERATION_OPTIONS[variable.data_type] ?? OPERATION_OPTIONS.string
        return <article key={effect.id} className="effect-row">
          <div className="effect-order"><span>{String(index + 1).padStart(2, '0')}</span><button title={t('向上移')} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={12} /></button><button title={t('向下移')} disabled={index === effects.length - 1} onClick={() => move(index, 1)}><ArrowDown size={12} /></button></div>
          <label>{t('套用時機')}<select value={effect.timing} onChange={(event) => patch(effect.id, { timing: event.target.value as VariableEffect['timing'] })}><option value="enter">{t('進入節點')}</option><option value="exit">{t('完成節點')}</option></select></label>
          <label>{t('變數')}<select value={effect.variable_id} onChange={(event) => selectVariable(effect, event.target.value)}>{variables.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label>{t('操作')}<select value={effect.operation} onChange={(event) => selectOperation(effect, event.target.value as VariableEffect['operation'])}>{operations.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
          <label>{t('值')}<ValueControl effect={effect} variable={variable} onChange={(value) => patch(effect.id, { value })} /></label>
          <button className="effect-delete" title={t('刪除旗標效果')} onClick={() => replace(effects.filter((item) => item.id !== effect.id))}><Trash2 size={14} /></button>
        </article>
      })}</div>}
  </div>
}
