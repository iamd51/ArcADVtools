import type { ProjectGraph, ScriptBlock } from '../types'

export const seedGraph: ProjectGraph = {
  project: {
    id: 'project-yumachi',
    name: '幽町奇譚',
    description: '雨夜抵達山間小鎮，追查一間民宿隱藏的真相。',
  },
  chapters: [
    { id: 'chapter-prologue', title: '序章', sort_order: 0, status: 'final' },
    { id: 'chapter-1', title: '第一章　失蹤', sort_order: 1, status: 'in_progress' },
    { id: 'chapter-2', title: '第二章　回音', sort_order: 2, status: 'draft' },
    { id: 'chapter-ending', title: '結局', sort_order: 3, status: 'draft' },
  ],
  nodes: [
    {
      id: 'node-sc001', chapter_id: 'chapter-1', readable_id: 'SC001', node_type: 'scene',
      title: '車站', summary: '深夜的無人車站。雨聲吞沒了末班車離去的聲音。', purpose: '建立孤立感，讓玩家第一次看見幽町。',
      status: 'final', location: '幽町車站', time: '深夜', characters: '主角', developer_notes: '雨勢偏大，月台只留一盞燈。',
      cover_url: '/assets/station.png', position_x: 50, position_y: 180,
    },
    {
      id: 'node-sc002', chapter_id: 'chapter-1', readable_id: 'SC002', node_type: 'scene',
      title: '民宿', summary: '主角抵達村裡唯一的民宿，發現行李早已被送來。', purpose: '建立民宿的詭異氛圍，引出進山的選擇。',
      status: 'in_progress', location: '山間民宿「白雲庵」', time: '夜晚', characters: '主角、房東', developer_notes: '房東語氣親切但眼神奇怪。',
      cover_url: '/assets/inn.png', position_x: 290, position_y: 160,
    },
    {
      id: 'node-ch001', chapter_id: 'chapter-1', readable_id: 'CH001', node_type: 'choice',
      title: '是否進山', summary: '要進山調查嗎？', purpose: '讓玩家決定先探查線索或留在村內。',
      status: 'in_progress', location: '民宿門前', time: '夜晚', characters: '主角、房東', developer_notes: '選擇後設定 route_mountain。',
      position_x: 540, position_y: 220,
    },
    {
      id: 'node-sc010', chapter_id: 'chapter-1', readable_id: 'SC010', node_type: 'scene',
      title: '進山調查', summary: '往山路前進，調查失蹤地點。', purpose: '取得舊神社與失蹤案的線索。',
      status: 'in_progress', location: '舊參道', time: '深夜', characters: '主角', developer_notes: '林間霧氣逐漸加重。',
      cover_url: '/assets/ruins.png', position_x: 790, position_y: 60,
    },
    {
      id: 'node-sc011', chapter_id: 'chapter-1', readable_id: 'SC011', node_type: 'scene',
      title: '留在村內', summary: '留在村內打聽消息，察覺居民在隱瞞某件事。', purpose: '提供房東與村史線索。',
      status: 'in_progress', location: '幽町商店街', time: '深夜', characters: '主角、房東', developer_notes: '沿用雨夜氣氛。',
      cover_url: '/assets/inn.png', position_x: 790, position_y: 310,
    },
    {
      id: 'node-sc020', chapter_id: 'chapter-2', readable_id: 'SC020', node_type: 'scene',
      title: '祠堂遺跡', summary: '在祠堂遺跡前發現搜索隊留下的痕跡。', purpose: '讓兩條支線重新匯合。',
      status: 'review', location: '祠堂遺跡', time: '破曉前', characters: '主角、房東', developer_notes: '切換低頻環境音。',
      cover_url: '/assets/ruins.png', position_x: 1050, position_y: 185,
    },
    {
      id: 'node-if002', chapter_id: 'chapter-2', readable_id: 'IF002', node_type: 'condition',
      title: '持有護身符', summary: '條件：變數「護身符」為真', purpose: '依玩家是否取得道具改變揭露內容。',
      status: 'draft', location: '祠堂遺跡', time: '破曉前', characters: '主角', developer_notes: '未定義變數警告示範。',
      condition_expression: '護身符 == true', position_x: 560, position_y: 500,
    },
    {
      id: 'node-ed01', chapter_id: 'chapter-ending', readable_id: 'ED01', node_type: 'ending',
      title: '真相', summary: '揭開幽町與失蹤事件的真相。', purpose: '完成真結局。',
      status: 'draft', location: '祠堂遺跡', time: '黎明', characters: '主角、房東', developer_notes: '片尾前保留五秒黑畫面。',
      position_x: 1060, position_y: 450,
    },
  ],
  edges: [
    { id: 'e1', source_node_id: 'node-sc001', target_node_id: 'node-sc002', label: '', edge_type: 'normal', condition_expression: '' },
    { id: 'e2', source_node_id: 'node-sc002', target_node_id: 'node-ch001', label: '', edge_type: 'normal', condition_expression: '' },
    { id: 'e3', source_node_id: 'node-ch001', target_node_id: 'node-sc010', label: '是', edge_type: 'choice', condition_expression: 'route_mountain == true' },
    { id: 'e4', source_node_id: 'node-ch001', target_node_id: 'node-sc011', label: '否', edge_type: 'choice', condition_expression: 'route_mountain == false' },
    { id: 'e5', source_node_id: 'node-sc010', target_node_id: 'node-sc020', label: '', edge_type: 'normal', condition_expression: '' },
    { id: 'e6', source_node_id: 'node-sc011', target_node_id: 'node-sc020', label: '', edge_type: 'normal', condition_expression: '' },
    { id: 'e7', source_node_id: 'node-sc002', target_node_id: 'node-if002', label: '', edge_type: 'condition', condition_expression: 'investigated_inn == true' },
    { id: 'e8', source_node_id: 'node-if002', target_node_id: 'node-sc020', label: '', edge_type: 'condition', condition_expression: '護身符 == true' },
    { id: 'e9', source_node_id: 'node-sc020', target_node_id: 'node-ed01', label: '', edge_type: 'normal', condition_expression: '' },
  ],
  variables: [
    { id: 'var-route', name: 'route_mountain', data_type: 'boolean', initial_value: 'false', description: '是否選擇進山。' },
    { id: 'var-investigated', name: 'investigated_inn', data_type: 'boolean', initial_value: 'false', description: '是否調查過民宿。' },
  ],
  variable_effects: [
    { id: 'effect-route-true', node_id: 'node-sc010', variable_id: 'var-route', sort_order: 1, operation: 'set', value: 'true', timing: 'enter' },
    { id: 'effect-route-false', node_id: 'node-sc011', variable_id: 'var-route', sort_order: 1, operation: 'set', value: 'false', timing: 'enter' },
    { id: 'effect-investigated', node_id: 'node-sc011', variable_id: 'var-investigated', sort_order: 2, operation: 'set', value: 'true', timing: 'exit' },
  ],
  characters: [
    { id: 'character-protagonist', name: '主角', role: '主角', description: '受邀前往幽町調查失蹤事件。', notes: '', status: 'in_progress' },
    { id: 'character-landlord', name: '房東', role: '重要配角', description: '白雲庵的經營者。', notes: '', status: 'in_progress' },
  ],
  locations: [
    { id: 'location-station', name: '幽町車站', region: '幽町外圍', description: '深夜的無人車站。', notes: '', status: 'final' },
    { id: 'location-inn', name: '山間民宿「白雲庵」', region: '幽町村內', description: '村裡唯一的民宿。', notes: '', status: 'in_progress' },
    { id: 'location-ruins', name: '祠堂遺跡', region: '幽町山區', description: '搜索隊最後留下痕跡的地方。', notes: '', status: 'draft' },
  ],
}

export const seedScripts: Record<string, ScriptBlock[]> = {
  'node-sc002': [
    { id: 'sb1', node_id: 'node-sc002', sort_order: 1, block_type: 'ACT', speaker: '主角', text: '推開房門。行李箱已經放在床邊。', expression: '', command: '', background: '民宿房間_夜', sound: '門開聲', notes: '' },
    { id: 'sb2', node_id: 'node-sc002', sort_order: 2, block_type: 'TALK', speaker: '主角', text: '我的行李怎麼會在這裡？', expression: '困惑', command: '', background: '民宿房間_夜', sound: '', notes: '' },
    { id: 'sb3', node_id: 'node-sc002', sort_order: 3, block_type: 'TALK', speaker: '房東', text: '你昨天不是已經送過來了嗎？', expression: '微笑', command: '', background: '民宿房間_夜', sound: '', notes: '語氣平靜' },
    { id: 'sb4', node_id: 'node-sc002', sort_order: 4, block_type: 'TALK', speaker: '主角', text: '可是……我不記得有人幫我拿啊。', expression: '遲疑', command: '', background: '民宿房間_夜', sound: '', notes: '' },
    { id: 'sb5', node_id: 'node-sc002', sort_order: 5, block_type: 'NARRATION', speaker: '', text: '房東微微一笑，表情難以捉摸。', expression: '', command: '', background: '民宿房間_夜', sound: '環境音', notes: '' },
  ],
}
