import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react'
import { useStoryStore } from '../store'
import { locale, t } from '../i18n'
import type { ValidationIssue } from '../types'

// Message templates for the backend's issue codes (backend/app/main.py: project_issues).
const ISSUE_MESSAGES: Record<string, string> = {
  失效跳轉: '連線 {edge} 指向不存在的節點。',
  未知節點類型: '{id} 使用不支援的節點類型「{type}」。',
  孤立節點: '{id} {title} 沒有任何入口。',
  死路: '{id} {title} 不是結局但沒有出口。',
  不可達結局: '從起始節點無法到達 {id}。',
  未定義變數: '條件引用了尚未定義的變數「{name}」。',
  變數未被修改: '條件使用了「{name}」，但目前沒有任何節點修改它；流程只會使用初始值。',
  循環: '此路線包含循環，發布前請確認是刻意設計。',
  編號重複: '節點編號 {id} 重複。',
}

function issueMessage(issue: ValidationIssue): string {
  const template = ISSUE_MESSAGES[issue.code]
  if (locale === 'zh-TW' || !template || !issue.params) return issue.message
  return t(template, issue.params)
}

export function ValidationDrawer() {
  const open = useStoryStore((state) => state.issuePanelOpen)
  const issues = useStoryStore((state) => state.issues)
  const close = useStoryStore((state) => state.closeIssues)
  const selectNode = useStoryStore((state) => state.selectNode)
  if (!open) return null
  return (
    <div className="validation-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) close() }}>
      <section className="validation-drawer">
        <header><div><CheckCircle2 size={20} /><strong>{t('流程檢查結果')}</strong></div><button onClick={close}><XCircle size={19} /></button></header>
        <div className="validation-summary"><strong>{issues.length}</strong><span>{t('項需要注意')}</span><p>{t('警告不會阻止儲存；修正後可再次執行檢查。')}</p></div>
        <div className="issue-list">{issues.map((issue, index) => (
          <button key={`${issue.code}-${index}`} onClick={() => { if (issue.entity_id) selectNode(issue.entity_id); close() }}>
            {issue.severity === 'error' ? <XCircle className="error" size={18} /> : issue.severity === 'warning' ? <AlertTriangle className="warning" size={18} /> : <Info className="info" size={18} />}
            <span><strong>{t(issue.code)}</strong><small>{issueMessage(issue)}</small></span>
          </button>
        ))}</div>
        {!issues.length && <div className="no-issues"><CheckCircle2 size={34} /><strong>{t('沒有發現問題')}</strong><p>{t('目前路線可正常發布。')}</p></div>}
      </section>
    </div>
  )
}
