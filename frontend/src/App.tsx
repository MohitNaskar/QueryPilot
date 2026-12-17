import { RouterProvider } from 'react-router-dom'
import { AuthProvider } from './app/AuthProvider'
import { PreferencesProvider } from './app/PreferencesProvider'
import { router } from './app/router'
import { useAuth } from './app/useAuth'
import { AskProvider } from './features/ask/AskProvider'

/** The answer thread and preferences belong to one user, so they reset when the user changes. */
function Routes() {
  const { user } = useAuth()
  const scope = user?.id ?? 'signed-out'
  return (
    <PreferencesProvider key={`prefs-${scope}`}>
      <AskProvider key={`ask-${scope}`}>
        <RouterProvider router={router} />
      </AskProvider>
    </PreferencesProvider>
  )
}

function App() {
  return (
    <AuthProvider>
      <Routes />
    </AuthProvider>
  )
}

export default App
