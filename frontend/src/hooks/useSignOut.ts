import { useNavigate } from 'react-router-dom'
import { useAuth } from '../app/useAuth'

/** Signs out, then goes to the login page without a "return to" target. */
export function useSignOut() {
  const { signOut } = useAuth()
  const navigate = useNavigate()
  return async () => {
    await signOut()
    navigate('/login', { replace: true })
  }
}
