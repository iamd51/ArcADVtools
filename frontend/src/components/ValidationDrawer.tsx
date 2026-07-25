import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react'
import { useStoryStore } from '../store'

export function ValidationDrawer() {
  const open = useStoryStore((state) => state.issuePanelOpen)
  const issues = useStoryStore((state) => state.issues)
  const close = useStoryStore((state) => state.closeIssues)
  const selectNode = useStoryStore((state) => state.selectNode)
  if (!open) return null
  return (
    <div className="validation-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) close() }}>
      <section className="validation-drawer">
        <header><div><CheckCircle2 size={20} /><strong>流程檢查結果</strong></div><button onClick={close}><XCircle size={19} /></button></header>
        <div className="validation-summary"><strong>{issues.length}</strong><span>項需要注意</span><p>警告不會阻止儲存；修正後可再次執行檢查。</p></div>
        <div className="issue-list">{issues.map((issue, index) => (
          <button key={`${issue.code}-${index}`} onClick={() => { if (issue.entity_id) selectNode(issue.entity_id); close() }}>
            {issue.severity === 'error' ? <XCircle className="error" size={18} /> : issue.severity === 'warning' ? <AlertTriangle className="warning" size={18} /> : <Info className="info" size={18} />}
            <span><strong>{issue.code}</strong><small>{issue.message}</small></span>
          </button>
        ))}</div>
        {!issues.length && <div className="no-issues"><CheckCircle2 size={34} /><strong>沒有發現問題</strong><p>目前路線可正常發布。</p></div>}
      </section>
    </div>
  )
}
