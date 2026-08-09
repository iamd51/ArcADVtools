import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { applyInterfaceFontScale, readInterfaceFontScale } from './interfaceFontScale'
import './styles/app.css'

applyInterfaceFontScale(readInterfaceFontScale())

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><App /></React.StrictMode>,
)
