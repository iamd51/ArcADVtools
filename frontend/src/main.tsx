import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { applyInterfaceFontScale, readInterfaceFontScale } from './interfaceFontScale'
import { t } from './i18n'
import './styles/app.css'

applyInterfaceFontScale(readInterfaceFontScale())
document.title = t('敘事工坊')

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><App /></React.StrictMode>,
)
