import clsx from 'clsx'
import { Navigate, Route, Routes } from 'react-router-dom'
import ItemList from '../components/ItemList'
import ItemView from '../components/ItemView'
import { useWideList } from '../components/list/grid'
import { useNav } from '../lib/nav'
import { useIsMobile } from '../lib/useIsMobile'
import { pages } from '../modules'
import AboutPage from '../pages/About'
import AskPage from '../pages/Ask'
import DuplicatesPage from '../pages/Duplicates'
import EvernoteReturn from '../pages/EvernoteReturn'
import HomePage from '../pages/Home'
import NotebooksPage from '../pages/Notebooks'
import OrganisePage from '../pages/Organise'
import ContactsPage from '../pages/Contacts'
import SettingsPage from '../pages/Settings'
import TasksPage from '../pages/Tasks'
import { NothingOpen, type AddReceipt } from './NothingOpen'
import { Slide } from './Slide'

export interface RouteProps {
  newNote: () => void
  /** What that makes here, as on its button: "New note", "New receipt". */
  newLabel: string
  /** Given on the Receipts notebook. */
  addReceipt?: AddReceipt
  onScanList?: () => void
  focused: boolean
  leaveFocus: () => void
  /** Rendered in the side page: notes show one pane at a time there, the list or the open item. */
  side?: boolean
}

/** Every page of the app, for the main area and for the side page beside it. */
export function PageRoutes({ newNote, newLabel, addReceipt, onScanList, focused, leaveFocus, side }: RouteProps) {
  const nav = useNav()
  const mobile = useIsMobile()
  const single = mobile || side
  const wide = useWideList()
  return (
    <Routes>
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/settings/evernote" element={<EvernoteReturn />} />
      <Route path="/ask" element={<AskPage />} />
      <Route path="/home" element={<HomePage />} />
      <Route path="/today" element={<Navigate to="/home" replace />} />
      <Route path="/upcoming" element={<Navigate to="/home" replace />} />
      <Route path="/tasks" element={<TasksPage onScanList={onScanList} />} />
      <Route path="/shopping" element={<TasksPage key="shopping" shopping />} />
      {pages.map((page) => (
        <Route key={page.path} path={page.path} element={page.element} />
      ))}
      <Route path="/about/:id" element={<AboutPage />} />
      <Route path="/contacts" element={<ContactsPage />} />
      <Route path="/notebooks" element={<NotebooksPage />} />
      <Route path="/duplicates" element={<DuplicatesPage />} />
      <Route path="/tidy" element={<OrganisePage />} />
      <Route
        path="*"
        element={
          single ? (
            nav.item ? (
              <main className="min-w-0 flex-1 bg-panel">
                <ItemView key={nav.item} id={nav.item} />
              </main>
            ) : (
              <ItemList onNewNote={newNote} newLabel={newLabel} />
            )
          ) : (
            <>
              <Slide width={focused ? 'w-0' : wide ? 'w-0 flex-1' : 'w-[340px]'} hidden={focused}>
                <ItemList onNewNote={newNote} newLabel={newLabel} />
              </Slide>
              <main className={clsx('min-w-0 flex-1 bg-panel', wide && 'hidden')}>
                {nav.item ? (
                  <ItemView key={nav.item} id={nav.item} onDone={focused ? leaveFocus : undefined} />
                ) : (
                  <NothingOpen onNewNote={newNote} newLabel={newLabel} addReceipt={addReceipt} />
                )}
              </main>
            </>
          )
        }
      />
    </Routes>
  )
}
