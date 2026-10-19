// Run with: node --test backend/tests/playthrough_engine.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildPlaythroughModel, choose, defaultStartNodeId, describeVariables, evaluateCondition, getChoices, isRouteEnd, startPlaythrough, stepBack,
} from '../app/playthrough_engine.mjs'

const node = (id, readable_id, node_type = 'scene', extra = {}) => ({ id, readable_id, node_type, title: id, chapter_id: 'c1', position_x: 0, position_y: 0, ...extra })
const edge = (id, source, target, label = '', extra = {}) => ({ id, source_node_id: source, target_node_id: target, label, edge_type: 'normal', condition_expression: '', ...extra })

const graph = {
  chapters: [{ id: 'c1', sort_order: 0 }],
  nodes: [
    node('start', 'SC001'),
    node('choice', 'CH001', 'choice'),
    node('tunnel', 'SC002', 'scene', { position_y: 10 }),
    node('inn', 'SC003', 'scene', { position_y: 50 }),
    node('gate', 'IF001', 'condition', { condition_expression: 'has_key == true' }),
    node('escape', 'ED001', 'ending'),
    node('lost', 'ED002', 'ending'),
    node('memo', 'NT001', 'note'),
  ],
  edges: [
    edge('e1', 'start', 'choice'),
    edge('e2', 'choice', 'tunnel', '進入'),
    edge('e3', 'choice', 'inn', '離開'),
    edge('e4', 'tunnel', 'gate'),
    edge('e5', 'inn', 'gate'),
    edge('e6', 'gate', 'escape', '是'),
    edge('e7', 'gate', 'lost', '否'),
    edge('e8', 'inn', 'escape', '硬闖', { condition_expression: 'courage >= 2 and not cursed' }),
    edge('e9', 'start', 'memo'),
    edge('e10', 'start', 'lost', '', { edge_type: 'reference' }),
  ],
  variables: [
    { id: 'v1', name: 'has_key', data_type: 'boolean', initial_value: 'false' },
    { id: 'v2', name: 'courage', data_type: 'integer', initial_value: '0' },
    { id: 'v3', name: 'cursed', data_type: 'boolean', initial_value: 'false' },
  ],
  variable_effects: [
    { node_id: 'tunnel', variable_id: 'v1', operation: 'set', value: 'true', timing: 'exit', sort_order: 1 },
    { node_id: 'inn', variable_id: 'v2', operation: 'add', value: '2', timing: 'enter', sort_order: 1 },
  ],
}

test('condition expressions', () => {
  const values = { has_key: true, courage: 3, name: '鈴蘭' }
  assert.equal(evaluateCondition('has_key == true && courage >= 2', values).result, true)
  assert.equal(evaluateCondition('not has_key or courage < 2', values).result, false)
  assert.equal(evaluateCondition('name == "鈴蘭"', values).result, true)
  assert.equal(evaluateCondition('（courage > 5）', values).result, false)
  assert.equal(evaluateCondition('', values).result, true)
  const unknown = evaluateCondition('missing == 1', values)
  assert.equal(unknown.result, null)
  assert.match(unknown.error, /missing/)
  assert.equal(evaluateCondition('courage >', values).result, null)
})

test('walks a branch, applies flags and evaluates condition nodes', () => {
  const model = buildPlaythroughModel(graph)
  assert.equal(defaultStartNodeId(model), 'start')
  let session = startPlaythrough(model, null)
  // Reference edges and design notes are not story choices.
  assert.deepEqual(getChoices(model, session).map((choice) => choice.target.id), ['choice'])
  session = choose(model, session, 'e1')
  assert.deepEqual(getChoices(model, session).map((choice) => choice.label), ['進入', '離開'])

  const viaTunnel = choose(model, choose(model, session, 'e2'), 'e4')
  assert.equal(viaTunnel.values.has_key, true)
  assert.deepEqual(viaTunnel.changes.map((change) => [change.name, change.after]), [['has_key', true]])
  const gate = getChoices(model, viaTunnel)
  assert.deepEqual(gate.map((choice) => [choice.target.id, choice.available]), [['escape', true], ['lost', false]])
  assert.match(gate[1].reason, /has_key = true/)
  const ended = choose(model, viaTunnel, 'e6')
  assert.equal(ended.nodeId, 'escape')
  assert.ok(isRouteEnd(model, ended))
  assert.deepEqual(ended.path.map((step) => step.nodeId), ['start', 'choice', 'tunnel', 'gate', 'escape'])

  // Blocked choices are ignored unless conditions are explicitly ignored.
  assert.equal(choose(model, viaTunnel, 'e7'), viaTunnel)
  assert.equal(choose(model, viaTunnel, 'e7', { ignoreConditions: true }).path.at(-1).forced, true)

  const atInn = choose(model, session, 'e3')
  assert.equal(atInn.values.courage, 2)
  const innChoices = getChoices(model, atInn)
  assert.equal(innChoices.find((choice) => choice.edge.id === 'e8').available, true)
  assert.equal(stepBack(atInn), session)
  assert.equal(describeVariables(model, atInn).find((item) => item.name === 'courage').value, 2)
})

test('choice-node conditions that the choice itself makes true stay selectable', () => {
  const model = buildPlaythroughModel({
    nodes: [node('ask', 'CH001', 'choice'), node('yes', 'SC010'), node('no', 'SC011'), node('locked', 'SC012')],
    edges: [
      edge('y', 'ask', 'yes', '是', { condition_expression: 'route == true' }),
      edge('n', 'ask', 'no', '否', { condition_expression: 'route == false' }),
      edge('l', 'ask', 'locked', '密道', { condition_expression: 'has_key == true' }),
    ],
    variables: [{ id: 'r', name: 'route', data_type: 'boolean', initial_value: 'false' }, { id: 'k', name: 'has_key', data_type: 'boolean', initial_value: 'false' }],
    variable_effects: [{ node_id: 'yes', variable_id: 'r', operation: 'set', value: 'true', timing: 'enter', sort_order: 1 }],
  })
  const choices = getChoices(model, startPlaythrough(model, 'ask'))
  assert.deepEqual(choices.map((choice) => [choice.label, choice.available]), [['是', true], ['否', true], ['密道', false]])
})
