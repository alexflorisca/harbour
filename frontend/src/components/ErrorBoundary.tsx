import { RotateCcw } from 'lucide-react'
import { Component, type ReactNode } from 'react'
import { forgetSaved } from '../offline/saved'
import { EmptyState } from './EmptyState'

type Props = { children: ReactNode; resetKey?: string }
type State = { error: Error | null; key?: string }

/**
 * Shows a message in place of a part of the app that failed to render, instead of a blank page. A different
 * `resetKey`, such as moving to another page, tries again.
 */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, key: this.props.resetKey }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error }
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.resetKey !== state.key ? { error: null, key: props.resetKey } : null
  }

  componentDidCatch(error: Error) {
    console.error(error)
    // Data kept on the device by an older version may be what this one can't show: start clean after a reload.
    void forgetSaved()
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="flex h-full min-w-0 flex-1 items-center justify-center">
        <EmptyState
          icon={<RotateCcw size={22} />}
          title="This page couldn’t be shown"
          className="py-10"
          action={
            <div className="flex gap-2">
              <button onClick={() => this.setState({ error: null })} className="btn-primary">
                Try again
              </button>
              <button
                onClick={() => window.location.reload()}
                className="btn-outline"
              >
                Reload
              </button>
            </div>
          }
        >
          Something in it went wrong. Try again, or reload the app.
        </EmptyState>
      </div>
    )
  }
}
