import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import { CSPProvider } from '@base-ui/react/csp-provider'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import App from './App'
import './i18n'
import './index.css'

// 401'de tekrar deneme yok (api.ts girişe yönlendirir); diğer hatalarda bir kez.
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: (n, e: unknown) => (e as { status?: number })?.status !== 401 && n < 1 } },
})

// disableStyleElements: Base UI satır içi <style> üretmez (CSP style-src 'self', app/core/security_headers.py).
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <CSPProvider disableStyleElements>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter basename="/app">
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </CSPProvider>
  </StrictMode>,
)
