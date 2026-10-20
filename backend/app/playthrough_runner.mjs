// Command-line runner around the shared playthrough engine, used by the MCP verification tools.
// Reads {graph, task} JSON from stdin and writes one JSON result to stdout.
//   task.kind === 'simulate': follow task.choices from task.start
//   task.kind === 'explore':  breadth-first search over every choice and flag state
import {
  buildPlaythroughModel, choose, defaultStartNodeId, formatValue, getChoices, isRouteEnd, startPlaythrough,
} from './playthrough_engine.mjs'

function readStdin() {
  return new Promise((resolve, reject) => {
    const chunks = []
    process.stdin.on('data', (chunk) => chunks.push(chunk))
    process.stdin.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')))
    process.stdin.on('error', reject)
  })
}

const describe = (model, id) => {
  const node = model.nodes.get(id)
  return node ? { id: node.readable_id, title: node.title, type: node.node_type } : { id, title: '', type: '' }
}
const flags = (values) => Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value]))

function resolveNode(model, reference) {
  if (!reference) return null
  const text = String(reference).trim().toLowerCase()
  for (const node of model.nodes.values()) {
    if (node.id === reference || String(node.readable_id).toLowerCase() === text) return node.id
  }
  const titled = [...model.nodes.values()].filter((node) => node.title === String(reference).trim())
  if (titled.length === 1) return titled[0].id
  throw new Error(`找不到節點「${reference}」`)
}

function pickChoice(model, choices, wanted) {
  if (typeof wanted === 'number' || /^\d+$/.test(String(wanted))) {
    return choices[Number(wanted) - 1] ?? null
  }
  const text = String(wanted).trim()
  const lower = text.toLowerCase()
  return choices.find((choice) => String(choice.edge.label || '').trim() === text)
    ?? choices.find((choice) => choice.target && (String(choice.target.readable_id).toLowerCase() === lower || choice.target.id === text || choice.target.title === text))
    ?? choices.find((choice) => String(choice.edge.label || '').includes(text) || (choice.target && choice.target.title.includes(text)))
    ?? null
}

const choiceInfo = (model, choice, index) => ({
  number: index + 1, label: choice.label, to: describe(model, choice.edge.target_node_id),
  available: choice.available, ...(choice.reason ? { reason: choice.reason } : {}),
})

function simulate(model, task) {
  const start = resolveNode(model, task.start) ?? defaultStartNodeId(model)
  let session = startPlaythrough(model, start)
  if (!session) throw new Error('專案沒有可以開始的節點')
  const steps = [{ node: describe(model, session.nodeId), flag_changes: session.changes.map(changeInfo) }]
  const wanted = Array.isArray(task.choices) ? task.choices : []
  let stoppedBecause = ''
  for (let index = 0; index < wanted.length; index += 1) {
    let choices = getChoices(model, session)
    let picked = choices.length ? pickChoice(model, choices, wanted[index]) : null
    // Walk through single, unconditional exits until the requested choice shows up.
    let hops = 0
    while (!picked && choices.length === 1 && choices[0].available && hops < 200) {
      session = choose(model, session, choices[0].edge.id)
      steps[steps.length - 1].chose = choices[0].label
      steps.push({ node: describe(model, session.nodeId), flag_changes: session.changes.map(changeInfo), auto: true })
      choices = getChoices(model, session)
      picked = choices.length ? pickChoice(model, choices, wanted[index]) : null
      hops += 1
    }
    if (!choices.length) { stoppedBecause = `第 ${index + 1} 個選擇之前路線已經結束`; break }
    if (!picked) {
      stoppedBecause = `在 ${describe(model, session.nodeId).id} 找不到選項「${wanted[index]}」`
      break
    }
    if (!picked.available && !task.ignore_conditions) {
      stoppedBecause = `在 ${describe(model, session.nodeId).id} 無法選擇「${picked.label}」：${picked.reason}`
      break
    }
    session = choose(model, session, picked.edge.id, { ignoreConditions: Boolean(task.ignore_conditions) })
    steps[steps.length - 1].chose = picked.label
    steps.push({ node: describe(model, session.nodeId), flag_changes: session.changes.map(changeInfo) })
  }
  // Follow single, unconditional exits automatically so short choice lists still reach the next decision.
  let guard = 0
  while (!stoppedBecause && task.auto_continue !== false && guard < 200) {
    const choices = getChoices(model, session)
    if (choices.length !== 1 || !choices[0].available) break
    session = choose(model, session, choices[0].edge.id)
    steps[steps.length - 1].chose = choices[0].label
    steps.push({ node: describe(model, session.nodeId), flag_changes: session.changes.map(changeInfo), auto: true })
    guard += 1
  }
  const node = model.nodes.get(session.nodeId)
  return {
    steps, stopped_because: stoppedBecause || null,
    ended: isRouteEnd(model, session), at_ending: Boolean(node && node.node_type === 'ending'),
    current: describe(model, session.nodeId), flags: flags(session.values),
    next_choices: getChoices(model, session).map((choice, index) => choiceInfo(model, choice, index)),
  }
}

const changeInfo = (change) => ({ flag: change.name, from: formatValue(change.before), to: formatValue(change.after), when: change.timing === 'enter' ? '進入' : '完成' })

function pathOf(model, session) {
  return session.path.map((step) => ({ node: describe(model, step.nodeId).id, ...(step.label ? { via: step.label } : {}) }))
}

function explore(model, task) {
  const start = resolveNode(model, task.start) ?? defaultStartNodeId(model)
  const goal = resolveNode(model, task.goal)
  const maxStates = Math.min(Number(task.max_states) || 5000, 20000)
  const first = startPlaythrough(model, start)
  if (!first) throw new Error('專案沒有可以開始的節點')
  const seen = new Set()
  const queue = [first]
  const visitedNodes = new Map()
  const endings = new Map()
  const deadEnds = new Map()
  const edgeSeen = new Map()
  const unknown = new Map()
  let goalPath = null
  let truncated = false
  const key = (session) => `${session.nodeId}|${JSON.stringify(session.values)}`
  for (let index = 0; index < queue.length; index += 1) {
    const session = queue[index]
    const stateKey = key(session)
    if (seen.has(stateKey)) continue
    if (seen.size >= maxStates) { truncated = true; break }
    seen.add(stateKey)
    if (!visitedNodes.has(session.nodeId)) visitedNodes.set(session.nodeId, session)
    if (goal && !goalPath && session.nodeId === goal) goalPath = { path: pathOf(model, session), flags: flags(session.values) }
    const node = model.nodes.get(session.nodeId)
    if (isRouteEnd(model, session)) {
      const bucket = node && node.node_type === 'ending' ? endings : deadEnds
      const entry = bucket.get(session.nodeId) ?? { count: 0, example: session }
      entry.count += 1
      bucket.set(session.nodeId, entry)
      continue
    }
    for (const choice of getChoices(model, session)) {
      const record = edgeSeen.get(choice.edge.id) ?? { choice, available: false, reason: choice.reason }
      if (choice.available) record.available = true
      edgeSeen.set(choice.edge.id, record)
      if (choice.unknown) unknown.set(choice.edge.id, choice)
      if (choice.available) queue.push(choose(model, session, choice.edge.id))
    }
    if (session.path.length > 400) { truncated = true; break }
  }
  const allEndings = [...model.nodes.values()].filter((node) => node.node_type === 'ending')
  return {
    start: describe(model, start), states_explored: seen.size, truncated,
    endings_reached: [...endings.entries()].map(([id, entry]) => ({ ending: describe(model, id), routes: entry.count, example_path: pathOf(model, entry.example), flags: flags(entry.example.values) })),
    endings_unreachable: allEndings.filter((node) => !endings.has(node.id)).map((node) => describe(model, node.id)),
    dead_ends: [...deadEnds.entries()].map(([id, entry]) => ({ node: describe(model, id), example_path: pathOf(model, entry.example) })),
    nodes_never_visited: model.ordered.filter((node) => !visitedNodes.has(node.id)).map((node) => describe(model, node.id)),
    choices_never_available: [...edgeSeen.values()].filter((record) => !record.available).map((record) => ({
      from: describe(model, record.choice.edge.source_node_id).id, to: describe(model, record.choice.edge.target_node_id).id,
      label: record.choice.label, reason: record.reason,
    })),
    unjudgeable_conditions: [...unknown.values()].map((choice) => ({ from: describe(model, choice.edge.source_node_id).id, to: describe(model, choice.edge.target_node_id).id, reason: choice.reason })),
    goal: goal ? { node: describe(model, goal), reachable: Boolean(goalPath), ...(goalPath ?? {}) } : null,
  }
}

try {
  const input = JSON.parse(await readStdin())
  const model = buildPlaythroughModel(input.graph)
  const result = input.task.kind === 'explore' ? explore(model, input.task) : simulate(model, input.task)
  process.stdout.write(JSON.stringify({ ok: true, result }))
} catch (error) {
  process.stdout.write(JSON.stringify({ ok: false, error: error instanceof Error ? error.message : String(error) }))
}
