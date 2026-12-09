import { useEffect, useMemo, useState } from 'react'
import { Bot, Check, Copy, LoaderCircle, ShieldCheck } from 'lucide-react'
import { fetchMcpSettings, updateMcpSettings } from '../api'
import type { McpMode, McpSettings } from '../types'
import { t } from '../i18n'

const MODE_OPTIONS: { value: McpMode; label: string; description: string }[] = [
  { value: 'off', label: t('關閉@mode'), description: t('AI 代理無法讀取或修改專案') },
  { value: 'read', label: t('只能查詢'), description: t('可讀取路線圖、節點、搜尋與流程檢查') },
  { value: 'write', label: t('可以修改'), description: t('另可預覽並匯入新的章節（寫入前自動備份）') },
]

type SnippetId = 'url' | 'grok' | 'codex' | 'claude-code' | 'json-command' | 'json-url'

function tomlString(value: string) {
  return value.includes("'") ? JSON.stringify(value) : `'${value}'`
}

function buildSnippets(settings: McpSettings): { id: SnippetId; label: string; hint: string; text: string }[] {
  const env = Object.keys(settings.stdio_env).length ? settings.stdio_env : undefined
  const commandEntry = { command: settings.stdio_command, args: settings.stdio_args, ...(settings.stdio_cwd ? { cwd: settings.stdio_cwd } : {}), ...(env ? { env } : {}) }
  const codexCommand = [
    '[mcp_servers.arcadvtools]',
    `command = ${tomlString(settings.stdio_command)}`,
    ...(settings.stdio_args.length ? [`args = [${settings.stdio_args.map(tomlString).join(', ')}]`] : []),
    ...(settings.stdio_cwd ? [`cwd = ${tomlString(settings.stdio_cwd)}`] : []),
    ...(env ? [`env = { ${Object.entries(env).map(([key, value]) => `${key} = ${tomlString(value)}`).join(', ')} }`] : []),
  ].join('\n')
  return [
    { id: 'url', label: t('連線網址'), hint: t('支援 Streamable HTTP 的代理（多數新工具）直接填這個網址。'), text: settings.http_url },
    { id: 'grok', label: 'Grok Build', hint: t('在終端機執行一次即可；也可以把下面的區段加到 ~/.grok/config.toml。之後在 Grok Build 輸入 /mcps 確認已連線。'), text: t('grok mcp add --transport http arcadvtools {http_url}\n\n# 或加到 ~/.grok/config.toml\n[mcp_servers.arcadvtools]\nurl = {v2}', { http_url: settings.http_url, v2: tomlString(settings.http_url) }) },
    { id: 'codex', label: 'Codex', hint: t('加到 ~/.codex/config.toml。網址版較簡單；若你的 Codex 版本不支援網址，改用下面的指令版。'), text: t('[mcp_servers.arcadvtools]\nurl = {v1}\n\n# 指令啟動版\n# {v2}', { v1: tomlString(settings.http_url), v2: codexCommand.split('\n').join('\n# ') }) },
    { id: 'claude-code', label: 'Claude Code', hint: t('在終端機執行一次即可。'), text: `claude mcp add --transport http arcadvtools ${settings.http_url}` },
    { id: 'json-command', label: t('JSON（指令啟動）'), hint: t('Claude Desktop、WorkBuddy、Cherry Studio 等使用 mcpServers 設定的工具；需先開啟敘事工坊。'), text: JSON.stringify({ mcpServers: { arcadvtools: commandEntry } }, null, 2) },
    { id: 'json-url', label: t('JSON（網址）'), hint: t('Cursor 等可用網址連線、使用 mcpServers 設定的工具。'), text: JSON.stringify({ mcpServers: { arcadvtools: { url: settings.http_url } } }, null, 2) },
  ]
}

export function McpSettingsPanel() {
  const [settings, setSettings] = useState<McpSettings | null>(null)
  const [saving, setSaving] = useState<McpMode | null>(null)
  const [error, setError] = useState('')
  const [snippet, setSnippet] = useState<SnippetId>('url')
  const [copied, setCopied] = useState('')

  useEffect(() => {
    fetchMcpSettings().then(setSettings).catch(() => setError(t('無法讀取 AI 代理連線設定。')))
  }, [])

  const snippets = useMemo(() => settings ? buildSnippets(settings) : [], [settings])
  const active = snippets.find((item) => item.id === snippet) ?? snippets[0]

  const selectMode = async (mode: McpMode) => {
    if (!settings || mode === settings.mode) return
    setSaving(mode)
    setError('')
    try { setSettings(await updateMcpSettings(mode)) }
    catch { setError(t('設定沒有儲存，請再試一次。')) }
    finally { setSaving(null) }
  }

  const copy = async (text: string, id: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(id)
      setTimeout(() => setCopied((current) => current === id ? '' : current), 1600)
    } catch { setError(t('無法複製，請手動選取文字。')) }
  }

  return (
    <section className="mcp-settings" aria-labelledby="mcp-settings-title">
      <header>
        <span><Bot size={20} /></span>
        <div><strong id="mcp-settings-title">{t('AI 代理連線（MCP）')}</strong><p>{t('讓 Grok Build、Codex、Claude、WorkBuddy 等支援 MCP 的 AI 代理讀取路線圖、把大綱整理成新章節，或用試玩引擎驗證路線。')}</p></div>
      </header>
      {!settings ? <div className="mcp-loading">{error || <><LoaderCircle className="spin" size={16} />{t('讀取中…')}</>}</div> : <>
        <div className="mcp-modes" role="radiogroup" aria-label={t('AI 代理權限')}>
          {MODE_OPTIONS.map((option) => <button key={option.value} type="button" role="radio" aria-checked={settings.mode === option.value} className={settings.mode === option.value ? 'active' : ''} disabled={Boolean(saving)} onClick={() => void selectMode(option.value)}>
            <strong>{saving === option.value ? <LoaderCircle className="spin" size={12} /> : settings.mode === option.value ? <Check size={12} /> : null}{option.label}</strong>
            <small>{option.description}</small>
          </button>)}
        </div>
        {settings.mode !== 'off' && <>
          <div className="mcp-snippet-tabs" role="tablist" aria-label={t('連線設定')}>
            {snippets.map((item) => <button key={item.id} type="button" role="tab" aria-selected={item.id === active?.id} className={item.id === active?.id ? 'active' : ''} onClick={() => setSnippet(item.id)}>{item.label}</button>)}
          </div>
          {active && <div className="mcp-snippet">
            <p>{active.hint}</p>
            <pre aria-label={t('{label} 設定內容', { label: active.label })}>{active.text}</pre>
            <button type="button" onClick={() => void copy(active.text, active.id)}>{copied === active.id ? <Check size={12} /> : <Copy size={12} />}{copied === active.id ? t('已複製') : t('複製')}</button>
          </div>}
          <div className="mcp-safety"><ShieldCheck size={15} /><span>{t('只接受這台電腦上的連線。AI 代理每次匯入前都會先預覽，寫入時只新增章節並自動備份；畫面會立即顯示變更，並可一鍵復原。')}</span></div>
        </>}
        {error && <p className="mcp-error" role="alert">{error}</p>}
      </>}
    </section>
  )
}
