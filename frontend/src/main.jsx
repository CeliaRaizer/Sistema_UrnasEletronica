import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import ConfirmacaoPage from './ConfirmacaoPage.jsx'
import RastreioPage from './RastreioPage.jsx'
import './index.css'

// /confirmar e /rastreio/<código> são telas públicas do campo (sem login); o resto é o sistema do cartório.
const caminho = window.location.pathname
const Raiz = caminho.startsWith('/confirmar') ? ConfirmacaoPage
  : caminho.startsWith('/rastreio/') ? RastreioPage  // tela pública do motorista (GPS)
  : App

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Raiz />
  </React.StrictMode>,
)
