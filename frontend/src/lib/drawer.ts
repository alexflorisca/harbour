import { createContext, useContext } from 'react'

/** Opens the navigation drawer on phones, where the sidebar is hidden. */
export const DrawerContext = createContext<() => void>(() => {})

export const useOpenDrawer = () => useContext(DrawerContext)
