import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { showError } from './showError'

/** Sends the user to Google to allow what Harbour asks for, and back to the page given (or to Settings). */
export function useGoogleConnect(start: () => Promise<{ url: string }> = () => api.googleConnect()) {
  const navigate = useNavigate()
  return useMutation({
    mutationFn: () => start(),
    onSuccess: ({ url }) => (window.location.href = url),
    onError: (e) => {
      // The server has no Google project yet. Settings is where one is added, so it's a tap away.
      if (!(e instanceof ApiError) || e.status !== 400) return showError(e)
      toast.error(e.message, { action: { label: 'Settings', onClick: () => navigate('/settings?tab=connections') } })
    },
  })
}
