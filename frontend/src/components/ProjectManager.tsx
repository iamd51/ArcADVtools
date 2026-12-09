import { useEffect, useState } from 'react'
import { Blocks, BookOpen, CalendarDays, Check, ChevronDown, FilePlus2, FolderOpen, Gamepad2, Ghost, HardDrive, LoaderCircle, Plus, Save, Trash2, X } from 'lucide-react'
import { browseProjectLocation, createProject, deleteProjectTemplate, fetchProjects, fetchProjectTemplates, openProject, registerProject, saveProjectTemplate } from '../api'
import { useStoryStore } from '../store'
import type { ProjectSummary, ProjectTemplate } from '../types'
import { t } from '../i18n'

const templateIcons = { blank: FilePlus2, 'visual-novel': BookOpen, 'mobile-event': CalendarDays, horror: Ghost }

export function ProjectManager() {
  const graph = useStoryStore((state) => state.graph)
  const load = useStoryStore((state) => state.load)
  const [menuOpen, setMenuOpen] = useState(false)
  const [modalOpen, setModalOpen] = useState(false)
  const [openModalOpen, setOpenModalOpen] = useState(false)
  const [templateModalOpen, setTemplateModalOpen] = useState(false)
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [templates, setTemplates] = useState<ProjectTemplate[]>([])
  const [name, setName] = useState('')
  const [location, setLocation] = useState('')
  const [existingPath, setExistingPath] = useState('')
  const [template, setTemplate] = useState('blank')
  const [templateName, setTemplateName] = useState('')
  const [templateDescription, setTemplateDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [templateError, setTemplateError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = async () => {
    const [projectRows, templateRows] = await Promise.all([fetchProjects(), fetchProjectTemplates()])
    setProjects(projectRows)
    setTemplates(templateRows)
    setTemplate((current) => templateRows.some((item) => item.id === current && item.compatible !== false) ? current : 'blank')
  }

  useEffect(() => { void refresh() }, [graph?.project.id])

  const showNotice = (message: string) => {
    setNotice(message)
    window.setTimeout(() => setNotice(''), 2600)
  }

  const switchProject = async (id: string) => {
    if (id === graph?.project.id) { setMenuOpen(false); return }
    setBusy(true)
    try {
      await openProject(id)
      await load()
      await refresh()
      setMenuOpen(false)
    } finally { setBusy(false) }
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) { setError(t('請輸入專案名稱。')); return }
    if (templates.find((item) => item.id === template)?.compatible === false) { setError(t('這個模板需要較新版本的敘事工坊。')); return }
    setBusy(true)
    setError('')
    try {
      await createProject(name.trim(), template, location.trim())
      await load()
      await refresh()
      setName('')
      setLocation('')
      setModalOpen(false)
      setMenuOpen(false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('建立專案失敗，請確認名稱、模板與本機服務狀態。'))
    } finally { setBusy(false) }
  }

  const browseFolder = async (mode: 'create' | 'open') => {
    setBusy(true)
    setError('')
    try {
      const selected = await browseProjectLocation(mode, mode === 'create' ? location : existingPath)
      if (selected) mode === 'create' ? setLocation(selected) : setExistingPath(selected)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法開啟資料夾選擇器。'))
    } finally { setBusy(false) }
  }

  const submitExisting = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!existingPath.trim()) { setError(t('請選擇或貼上 .storyproject 專案資料夾。')); return }
    setBusy(true)
    setError('')
    try {
      const project = await registerProject(existingPath.trim())
      await load()
      await refresh()
      setExistingPath('')
      setOpenModalOpen(false)
      showNotice(t('已開啟「{name}」', { name: project.name }))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法開啟這個專案。'))
    } finally { setBusy(false) }
  }

  const openTemplateModal = () => {
    const projectName = graph?.project.name ?? t('目前專案')
    setTemplateName(t('{projectName} 骨架', { projectName }))
    setTemplateDescription(t('沿用「{projectName}」的章節、節點路線與變數設定。', { projectName }))
    setTemplateError('')
    setTemplateModalOpen(true)
    setMenuOpen(false)
  }

  const submitTemplate = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!templateName.trim()) { setTemplateError(t('請輸入模板名稱。')); return }
    setBusy(true)
    setTemplateError('')
    try {
      const saved = await saveProjectTemplate(templateName.trim(), templateDescription.trim())
      await refresh()
      setTemplate(saved.id)
      setTemplateModalOpen(false)
      showNotice(t('已建立模板「{name}」', { name: saved.name }))
    } catch {
      setTemplateError(t('保存模板失敗；請確認名稱沒有重複。'))
    } finally { setBusy(false) }
  }

  const removeTemplate = async (item: ProjectTemplate) => {
    if (item.kind !== 'custom' || !window.confirm(t('確定刪除自訂模板「{name}」？既有專案不會受影響。', { name: item.name }))) return
    setBusy(true)
    try {
      await deleteProjectTemplate(item.id)
      if (template === item.id) setTemplate('blank')
      await refresh()
      showNotice(t('已刪除模板「{name}」', { name: item.name }))
    } finally { setBusy(false) }
  }

  const selectedTemplate = templates.find((item) => item.id === template)
  const templateCompatible = selectedTemplate?.compatible !== false

  return (
    <div className="project-manager">
      <button className="project-switcher" onClick={() => setMenuOpen((value) => !value)}><span>{t('專案：')}</span><strong>{graph?.project.name ?? t('載入中')}</strong><ChevronDown size={15} /></button>
      {notice && <div className="project-notice"><Check size={14} />{notice}</div>}
      {menuOpen && <div className="project-menu">
        <div className="project-menu-title">{t('最近專案')}</div>
        <div className="project-menu-list">{projects.map((project) => <button key={`${project.id}-${project.path}`} title={project.path} className={project.active ? 'active' : ''} disabled={busy} onClick={() => void switchProject(project.id)}><BookOpen size={15} /><span><strong>{project.name}</strong><small>{project.template === 'sample' ? t('範例專案') : templates.find((item) => item.id === project.template)?.name ?? t('自訂專案')}</small></span>{project.active && <Check size={15} />}</button>)}</div>
        <div className="project-menu-actions"><button onClick={() => { setModalOpen(true); setMenuOpen(false); setError('') }}><Plus size={16} />{t('建立新專案')}</button><button onClick={() => { setOpenModalOpen(true); setMenuOpen(false); setError('') }}><FolderOpen size={16} />{t('開啟現有專案')}</button><button onClick={openTemplateModal}><Save size={15} />{t('另存目前專案為模板')}</button></div>
      </div>}
      {modalOpen && <div className="project-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setModalOpen(false) }}>
        <form className="project-modal" role="dialog" aria-modal="true" aria-labelledby="new-project-title" onSubmit={submit}>
          <header><div><h2 id="new-project-title">{t('建立新專案')}</h2><p>{t('選擇一個故事骨架，稍後仍可自由修改所有節點。')}</p></div><button type="button" aria-label={t('關閉')} disabled={busy} onClick={() => setModalOpen(false)}><X size={18} /></button></header>
          <label className="project-name-field"><span>{t('專案名稱')}</span><input autoFocus maxLength={80} value={name} onChange={(event) => setName(event.target.value)} placeholder={t('例如：月下列車')} /></label>
          <label className="project-location-field"><span>{t('儲存位置')}</span><div><HardDrive size={16} /><input value={location} onChange={(event) => setLocation(event.target.value)} placeholder={t('留白則儲存在程式的 projects 資料夾')} /><button type="button" disabled={busy} onClick={() => void browseFolder('create')}>{t('瀏覽…')}</button></div><small>{t('程式會在這個位置建立「專案名稱.storyproject」資料夾。')}</small></label>
          <fieldset><legend>{t('起始模板')}</legend><div className="template-grid">{templates.map((item) => { const Icon = item.kind === 'custom' ? Blocks : templateIcons[item.id as keyof typeof templateIcons] ?? Gamepad2; const incompatible = item.compatible === false; return <div className={`template-card ${template === item.id ? 'selected' : ''} ${incompatible ? 'incompatible' : ''}`} title={incompatible ? item.compatibility_error : undefined} key={item.id}><button type="button" className="template-choice" disabled={incompatible} onClick={() => setTemplate(item.id)}><Icon size={20} /><span><strong>{item.kind === 'custom' ? item.name : t(item.name)}</strong><small>{item.kind === 'custom' ? item.description : t(item.description)}</small>{item.kind === 'custom' && (incompatible ? <em className="template-incompatible">{t('需要較新版本 · 格式 v{version}', { version: item.format_version ?? '?' })}</em> : <em>{t('自訂模板 · {chapters} 章 · {nodes} 節點 · v{version}', { chapters: item.chapter_count ?? 0, nodes: item.node_count ?? 0, version: item.format_version ?? 1 })}</em>)}</span>{template === item.id && <Check size={15} />}</button>{item.kind === 'custom' && <button type="button" className="delete-template" title={t('刪除模板 {name}', { name: item.name })} disabled={busy} onClick={() => void removeTemplate(item)}><Trash2 size={13} /></button>}</div> })}</div></fieldset>
          {error && <p className="project-error">{error}</p>}
          <footer><button type="button" className="button" disabled={busy} onClick={() => setModalOpen(false)}>{t('取消')}</button><button type="submit" className="button primary" disabled={busy || !name.trim() || !templateCompatible}>{busy ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />}{t('建立並開啟')}</button></footer>
        </form>
      </div>}
      {openModalOpen && <div className="project-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setOpenModalOpen(false) }}>
        <form className="project-modal open-project-modal" role="dialog" aria-modal="true" aria-labelledby="open-project-title" onSubmit={submitExisting}>
          <header><div><h2 id="open-project-title">{t('開啟現有專案')}</h2><p>{t('專案會留在原本位置，敘事工坊只會記住路徑，不會複製資料。')}</p></div><button type="button" aria-label={t('關閉')} disabled={busy} onClick={() => setOpenModalOpen(false)}><X size={18} /></button></header>
          <label className="project-location-field open-location-field"><span>{t('.storyproject 專案資料夾')}</span><div><FolderOpen size={16} /><input autoFocus value={existingPath} onChange={(event) => setExistingPath(event.target.value)} placeholder={t('例如 D:\\Stories\\月下列車.storyproject')} /><button type="button" disabled={busy} onClick={() => void browseFolder('open')}>{t('瀏覽…')}</button></div><small>{t('必須包含 manifest.json 與 project.db；搬移專案後可在這裡重新選取。')}</small></label>
          {error && <p className="project-error">{error}</p>}
          <footer><button type="button" className="button" disabled={busy} onClick={() => setOpenModalOpen(false)}>{t('取消')}</button><button type="submit" className="button primary" disabled={busy || !existingPath.trim()}>{busy ? <LoaderCircle className="spin" size={16} /> : <FolderOpen size={16} />}{t('開啟專案')}</button></footer>
        </form>
      </div>}
      {templateModalOpen && <div className="project-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setTemplateModalOpen(false) }}>
        <form className="project-modal template-save-modal" role="dialog" aria-modal="true" aria-labelledby="save-template-title" onSubmit={submitTemplate}>
          <header><div><h2 id="save-template-title">{t('另存為自訂模板')}</h2><p>{t('建立可重複使用的故事骨架，不會複製專案內容與素材。')}</p></div><button type="button" aria-label={t('關閉')} disabled={busy} onClick={() => setTemplateModalOpen(false)}><X size={18} /></button></header>
          <div className="template-save-fields"><label><span>{t('模板名稱')}</span><input autoFocus maxLength={80} value={templateName} onChange={(event) => setTemplateName(event.target.value)} /></label><label><span>{t('模板說明')}</span><textarea maxLength={240} rows={3} value={templateDescription} onChange={(event) => setTemplateDescription(event.target.value)} /></label><div className="template-scope"><Blocks size={17} /><span><strong>{t('會保存')}</strong>{t('章節、節點標題與類型、畫布位置、路線連線、條件及變數')}</span></div><div className="template-scope excluded"><X size={17} /><span><strong>{t('不會保存')}</strong>{t('正文、開發腳本、角色地點、圖片、素材與附件')}</span></div></div>
          {templateError && <p className="project-error">{templateError}</p>}
          <footer><button type="button" className="button" disabled={busy} onClick={() => setTemplateModalOpen(false)}>{t('取消')}</button><button type="submit" className="button primary" disabled={busy || !templateName.trim()}>{busy ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}{t('建立模板')}</button></footer>
        </form>
      </div>}
    </div>
  )
}
