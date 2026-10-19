// The playthrough engine lives in backend/app so the offline HTML export can inline the exact same code.
export {
  buildPlaythroughModel, choose, defaultStartNodeId, describeVariables, evaluateCondition, formatValue, getChoices, isRouteEnd, startPlaythrough, stepBack,
} from '../../backend/app/playthrough_engine.mjs'
export type { PlaythroughChoice, PlaythroughModel, PlaythroughSession } from '../../backend/app/playthrough_engine.mjs'
