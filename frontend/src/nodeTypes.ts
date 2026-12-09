import type { StoryNodeType } from './types'
import { t } from './i18n'

export interface StoryNodeTypeDefinition {
  value: StoryNodeType
  label: string
  shortLabel: string
  description: string
  prefix: string
  color: string
}

export const STORY_NODE_TYPE_OPTIONS: StoryNodeTypeDefinition[] = [
  { value: 'scene', label: t('普通劇情'), shortLabel: t('劇情'), description: t('對話、探索與敘事段落'), prefix: 'SC', color: '#2574df' },
  { value: 'choice', label: t('玩家選項'), shortLabel: t('選項'), description: t('由玩家決定分支方向'), prefix: 'CH', color: '#e59a00' },
  { value: 'condition', label: t('條件判定'), shortLabel: t('條件'), description: t('依變數或旗標切換路線'), prefix: 'IF', color: '#64748b' },
  { value: 'battle', label: t('戰鬥／關卡'), shortLabel: t('戰鬥'), description: t('戰鬥、關卡或挑戰流程'), prefix: 'BT', color: '#dc5a43' },
  { value: 'minigame', label: t('小遊戲／互動'), shortLabel: t('互動'), description: t('操作型玩法與互動事件'), prefix: 'MG', color: '#7c5ce0' },
  { value: 'cutscene', label: t('過場演出'), shortLabel: t('過場'), description: t('不可操作的鏡頭與演出'), prefix: 'CS', color: '#0f8f83' },
  { value: 'junction', label: t('流程匯合'), shortLabel: t('匯合'), description: t('整理多條支線的轉接點'), prefix: 'JN', color: '#47718f' },
  { value: 'ending', label: t('結局'), shortLabel: t('結局'), description: t('一條故事路線的終點'), prefix: 'ED', color: '#dc3f4b' },
  { value: 'note', label: t('設計備註'), shortLabel: t('備註'), description: t('不參與流程檢查的工作註記'), prefix: 'NT', color: '#9a6b24' },
]

const LEGACY_INFO: StoryNodeTypeDefinition = {
  value: 'info', label: t('舊版資訊'), shortLabel: t('資訊'), description: t('由舊版本保留的設計資訊'), prefix: 'NT', color: '#7b8798',
}

const definitions = new Map<StoryNodeType, StoryNodeTypeDefinition>([
  ...STORY_NODE_TYPE_OPTIONS.map((item) => [item.value, item] as const),
  ['info', LEGACY_INFO],
])

export function getStoryNodeType(type: StoryNodeType): StoryNodeTypeDefinition {
  return definitions.get(type) ?? definitions.get('scene')!
}
