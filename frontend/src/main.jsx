import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import App from './App.jsx'
import ErrorPage from './components/ErrorPage.jsx'
import '@fontsource-variable/anek-latin'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorPage>
      <App />
    </ErrorPage>
  </StrictMode>,
)
