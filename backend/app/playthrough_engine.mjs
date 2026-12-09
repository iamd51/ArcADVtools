// ArcADVtools playthrough engine.
// One dependency-free implementation shared by the desktop app (imported as an ES module) and the
// offline HTML export (inlined by backend/app/main.py, which turns every `export function` into a member
// of a `ArcPlaythrough` object). Keep this file free of imports; export only with `export function`.

const NON_FLOW_NODE_TYPES = new Set(['note', 'info'])
const NON_FLOW_EDGE_TYPES = new Set(['reference'])
const YES_LABEL = /^(是|成立|符合|有|yes|y|true|ok|通過|成功)$/i
const NO_LABEL = /^(否|不成立|不符合|沒有|無|no|n|false|失敗|未通過)$/i
const OPERATION_LABELS = { set: '設為', toggle: '切換', add: '增加', subtract: '減少' }

function parseValue(raw, type) {
  const text = String(raw == null ? '' : raw).trim()
  if (type === 'boolean') return /^(true|1|是|yes|on)$/i.test(text)
  if (type === 'integer') {
    const number = Number(text)
    return Number.isFinite(number) ? Math.trunc(number) : 0
  }
  return text
}

export function formatValue(value) {
  if (value === true) return 'true'
  if (value === false) return 'false'
  if (typeof value === 'string') return value === '' ? '（空字串）' : `「${value}」`
  return String(value)
}

// --- Condition expressions -------------------------------------------------------------------
// Supports identifiers, numbers, quoted strings, true/false, == != = > < >= <=, and/or/not, && || !, ( ).

function tokenize(source) {
  const tokens = []
  let index = 0
  const text = String(source)
  while (index < text.length) {
    const char = text[index]
    if (/\s/.test(char)) { index += 1; continue }
    const two = text.slice(index, index + 2)
    if (['==', '!=', '>=', '<=', '&&', '||'].includes(two)) { tokens.push({ type: 'op', value: two }); index += 2; continue }
    if ('=><!'.includes(char)) { tokens.push({ type: 'op', value: char === '=' ? '==' : char }); index += 1; continue }
    if (char === '＝') { tokens.push({ type: 'op', value: '==' }); index += 1; continue }
    if (char === '(' || char === ')' || char === '（' || char === '）') { tokens.push({ type: char === '(' || char === '（' ? 'lparen' : 'rparen' }); index += 1; continue }
    if (char === '"' || char === "'" || char === '「') {
      const close = char === '「' ? '」' : char
      const end = text.indexOf(close, index + 1)
      if (end < 0) throw new Error('字串沒有結束引號')
      tokens.push({ type: 'value', value: text.slice(index + 1, end) })
      index = end + 1
      continue
    }
    const number = /^-?\d+(\.\d+)?/.exec(text.slice(index))
    if (number) { tokens.push({ type: 'value', value: Number(number[0]) }); index += number[0].length; continue }
    const word = /^[\p{L}\p{N}_.]+/u.exec(text.slice(index))
    if (word) {
      const lower = word[0].toLowerCase()
      if (lower === 'true' || lower === 'false') tokens.push({ type: 'value', value: lower === 'true' })
      else if (lower === 'and') tokens.push({ type: 'op', value: '&&' })
      else if (lower === 'or') tokens.push({ type: 'op', value: '||' })
      else if (lower === 'not') tokens.push({ type: 'op', value: '!' })
      else tokens.push({ type: 'name', value: word[0] })
      index += word[0].length
      continue
    }
    throw new Error(`無法辨識的符號「${char}」`)
  }
  return tokens
}

function parseExpression(tokens) {
  let position = 0
  const peek = () => tokens[position]
  const take = () => tokens[position++]
  const isOp = (value) => peek() && peek().type === 'op' && peek().value === value
  function orExpression() {
    let node = andExpression()
    while (isOp('||')) { take(); node = { kind: 'or', left: node, right: andExpression() } }
    return node
  }
  function andExpression() {
    let node = notExpression()
    while (isOp('&&')) { take(); node = { kind: 'and', left: node, right: notExpression() } }
    return node
  }
  function notExpression() {
    if (isOp('!')) { take(); return { kind: 'not', value: notExpression() } }
    return comparison()
  }
  function comparison() {
    const left = primary()
    const token = peek()
    if (token && token.type === 'op' && ['==', '!=', '>', '<', '>=', '<='].includes(token.value)) {
      take()
      return { kind: 'compare', op: token.value, left, right: primary() }
    }
    return left
  }
  function primary() {
    const token = take()
    if (!token) throw new Error('條件不完整')
    if (token.type === 'lparen') {
      const node = orExpression()
      if (!peek() || peek().type !== 'rparen') throw new Error('缺少右括號')
      take()
      return node
    }
    if (token.type === 'value') return { kind: 'value', value: token.value }
    if (token.type === 'name') return { kind: 'name', name: token.value }
    throw new Error('條件格式不正確')
  }
  const tree = orExpression()
  if (position < tokens.length) throw new Error('條件後面有多餘內容')
  return tree
}

function evaluateTree(node, values, names) {
  switch (node.kind) {
    case 'value': return node.value
    case 'name':
      if (!Object.prototype.hasOwnProperty.call(values, node.name)) throw new Error(`未定義的變數「${node.name}」`)
      names.add(node.name)
      return values[node.name]
    case 'not': return !truthy(evaluateTree(node.value, values, names))
    case 'and': return truthy(evaluateTree(node.left, values, names)) && truthy(evaluateTree(node.right, values, names))
    case 'or': return truthy(evaluateTree(node.left, values, names)) || truthy(evaluateTree(node.right, values, names))
    case 'compare': {
      let left = evaluateTree(node.left, values, names)
      let right = evaluateTree(node.right, values, names)
      if (typeof left === 'boolean' && typeof right === 'string') right = /^(true|是)$/i.test(right)
      if (typeof right === 'boolean' && typeof left === 'string') left = /^(true|是)$/i.test(left)
      if (typeof left === 'number' && typeof right === 'string' && right.trim() !== '' && Number.isFinite(Number(right))) right = Number(right)
      if (typeof right === 'number' && typeof left === 'string' && left.trim() !== '' && Number.isFinite(Number(left))) left = Number(left)
      switch (node.op) {
        case '==': return left === right
        case '!=': return left !== right
        case '>': return left > right
        case '<': return left < right
        case '>=': return left >= right
        default: return left <= right
      }
    }
    default: throw new Error('條件格式不正確')
  }
}

function truthy(value) {
  if (typeof value === 'string') return value !== '' && !/^(false|0|否)$/i.test(value)
  return Boolean(value)
}

/** Evaluate a condition. Returns { result: true | false | null, error, names } — null means it could not be judged. */
export function evaluateCondition(expression, values) {
  const text = String(expression == null ? '' : expression).trim()
  if (!text) return { result: true, error: '', names: [] }
  const names = new Set()
  try {
    const result = truthy(evaluateTree(parseExpression(tokenize(text)), values || {}, names))
    return { result, error: '', names: Array.from(names) }
  } catch (error) {
    return { result: null, error: error instanceof Error ? error.message : String(error), names: Array.from(names) }
  }
}

// --- Model and sessions ----------------------------------------------------------------------

/** Build a read-only model from a project graph (app graph or offline-export data share this shape). */
export function buildPlaythroughModel(graph) {
  const nodes = new Map()
  for (const node of graph.nodes || []) nodes.set(node.id, node)
  const variables = new Map()
  for (const variable of graph.variables || []) variables.set(variable.id, variable)
  const effects = new Map()
  for (const effect of graph.variable_effects || []) {
    const list = effects.get(effect.node_id) || []
    list.push(effect)
    effects.set(effect.node_id, list)
  }
  for (const list of effects.values()) list.sort((left, right) => (left.sort_order || 0) - (right.sort_order || 0))
  const outgoing = new Map()
  const incoming = new Map()
  for (const edge of graph.edges || []) {
    const source = nodes.get(edge.source_node_id)
    const target = nodes.get(edge.target_node_id)
    if (!source || !target || NON_FLOW_EDGE_TYPES.has(edge.edge_type)) continue
    if (NON_FLOW_NODE_TYPES.has(source.node_type) || NON_FLOW_NODE_TYPES.has(target.node_type)) continue
    outgoing.set(source.id, [...(outgoing.get(source.id) || []), edge])
    incoming.set(target.id, (incoming.get(target.id) || 0) + 1)
  }
  const chapterOrder = new Map((graph.chapters || []).map((chapter, index) => [chapter.id, Number.isFinite(chapter.sort_order) ? chapter.sort_order : index]))
  const ordered = [...nodes.values()]
    .filter((node) => !NON_FLOW_NODE_TYPES.has(node.node_type))
    .sort((left, right) => (chapterOrder.get(left.chapter_id) ?? 0) - (chapterOrder.get(right.chapter_id) ?? 0)
      || String(left.readable_id).localeCompare(String(right.readable_id)))
  for (const list of outgoing.values()) {
    list.sort((left, right) => {
      const a = nodes.get(left.target_node_id)
      const b = nodes.get(right.target_node_id)
      return (a.position_y - b.position_y) || (a.position_x - b.position_x)
    })
  }
  return { nodes, variables, effects, outgoing, incoming, ordered }
}

/** SC001 when it exists, otherwise the first story node that nothing leads into. */
export function defaultStartNodeId(model) {
  const sc001 = model.ordered.find((node) => node.readable_id === 'SC001')
  if (sc001) return sc001.id
  const root = model.ordered.find((node) => !model.incoming.get(node.id))
  return (root || model.ordered[0] || { id: null }).id
}

function initialValues(model) {
  const values = {}
  for (const variable of model.variables.values()) values[variable.name] = parseValue(variable.initial_value, variable.data_type)
  return values
}

function applyEffects(model, nodeId, timing, values) {
  const next = { ...values }
  const changes = []
  for (const effect of model.effects.get(nodeId) || []) {
    if ((effect.timing || 'exit') !== timing) continue
    const variable = model.variables.get(effect.variable_id)
    if (!variable) continue
    const before = next[variable.name]
    let after = before
    if (effect.operation === 'toggle') after = !truthy(before)
    else if (effect.operation === 'add') after = (Number(before) || 0) + parseValue(effect.value, 'integer')
    else if (effect.operation === 'subtract') after = (Number(before) || 0) - parseValue(effect.value, 'integer')
    else after = parseValue(effect.value, variable.data_type)
    next[variable.name] = after
    changes.push({ name: variable.name, before, after, operation: OPERATION_LABELS[effect.operation] || effect.operation, timing })
  }
  return { values: next, changes }
}

/** Start a playthrough. Sessions are immutable: every step returns a new object. */
export function startPlaythrough(model, startNodeId) {
  const nodeId = model.nodes.has(startNodeId) ? startNodeId : defaultStartNodeId(model)
  if (!nodeId) return null
  const entered = applyEffects(model, nodeId, 'enter', initialValues(model))
  return { nodeId, values: entered.values, changes: entered.changes, path: [{ nodeId, edgeId: null, label: '' }], previous: null }
}

function conditionNodeVerdict(model, edge, values) {
  const source = model.nodes.get(edge.source_node_id)
  if (!source || source.node_type !== 'condition' || !String(source.condition_expression || '').trim()) return null
  const label = String(edge.label || '').trim()
  const wantsYes = YES_LABEL.test(label)
  const wantsNo = NO_LABEL.test(label)
  if (!wantsYes && !wantsNo) return null
  const outcome = evaluateCondition(source.condition_expression, values)
  if (outcome.result === null) return { available: true, reason: `無法判斷節點條件：${outcome.error}`, expression: source.condition_expression, names: outcome.names }
  const available = wantsYes ? outcome.result : !outcome.result
  return { available, reason: available ? '' : `節點條件「${source.condition_expression}」${outcome.result ? '成立' : '不成立'}`, expression: source.condition_expression, names: outcome.names }
}

// On a player-choice node, an edge condition often records what the choice *means*
// (e.g. CH001 →「是」with route_mountain == true, set when entering the target). Such a condition counts as
// met when taking the edge makes it true; prerequisites that the move does not change still block it.
function satisfiedByChoosing(model, session, edge, expression) {
  const source = model.nodes.get(edge.source_node_id)
  if (!source || source.node_type !== 'choice') return false
  const exited = applyEffects(model, session.nodeId, 'exit', session.values)
  const entered = applyEffects(model, edge.target_node_id, 'enter', exited.values)
  return evaluateCondition(expression, entered.values).result === true
}

/** Outgoing choices from the current node, with availability under the current flag values. */
export function getChoices(model, session) {
  if (!session) return []
  return (model.outgoing.get(session.nodeId) || []).map((edge) => {
    const target = model.nodes.get(edge.target_node_id)
    let available = true
    let reason = ''
    let expression = ''
    let names = []
    const own = String(edge.condition_expression || '').trim()
    if (own) {
      const outcome = evaluateCondition(own, session.values)
      expression = own
      names = outcome.names
      if (outcome.result === null) reason = `無法判斷條件：${outcome.error}`
      else if (!outcome.result && !satisfiedByChoosing(model, session, edge, own)) { available = false; reason = `條件「${own}」不成立` }
    } else {
      const verdict = conditionNodeVerdict(model, edge, session.values)
      if (verdict) ({ available, reason, expression, names } = verdict)
    }
    const current = names.map((name) => `${name} = ${formatValue(session.values[name])}`).join('、')
    return {
      edge, target, available, expression, unknown: reason.startsWith('無法判斷'),
      reason: reason && current ? `${reason}（目前 ${current}）` : reason,
      label: String(edge.label || '').trim() || (target ? `${target.readable_id} ${target.title}` : '繼續'),
    }
  })
}

/** Follow one edge: apply the current node's exit effects, then the target's enter effects. */
export function choose(model, session, edgeId, { ignoreConditions = false } = {}) {
  const choice = getChoices(model, session).find((item) => item.edge.id === edgeId)
  if (!choice || !choice.target || (!choice.available && !ignoreConditions)) return session
  const exited = applyEffects(model, session.nodeId, 'exit', session.values)
  const entered = applyEffects(model, choice.target.id, 'enter', exited.values)
  return {
    nodeId: choice.target.id,
    values: entered.values,
    changes: [...exited.changes, ...entered.changes],
    path: [...session.path, { nodeId: choice.target.id, edgeId, label: String(choice.edge.label || '').trim(), forced: !choice.available }],
    previous: session,
  }
}

export function stepBack(session) {
  return session && session.previous ? session.previous : session
}

/** True when the route stops here: an ending node, or no outgoing story edges. */
export function isRouteEnd(model, session) {
  if (!session) return true
  const node = model.nodes.get(session.nodeId)
  return Boolean(node && node.node_type === 'ending') || !(model.outgoing.get(session.nodeId) || []).length
}

export function describeVariables(model, session) {
  return [...model.variables.values()].map((variable) => ({
    name: variable.name, type: variable.data_type, description: variable.description || '',
    value: session ? session.values[variable.name] : parseValue(variable.initial_value, variable.data_type),
    initial: parseValue(variable.initial_value, variable.data_type),
  }))
}

