import { toast } from 'sonner'

/** Says why something the user did didn't work, in the server's own words. */
export const showError = (e: unknown) => toast.error((e as Error).message)
