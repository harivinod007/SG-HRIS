import { Component } from 'react'
import type { ErrorInfo, ReactNode } from 'react'

interface State {
  error: Error | null
}

/**
 * Catches render-time crashes anywhere below it and shows a branded recovery card.
 *
 * Without this, a single thrown error in one page unmounts the whole tree and the user is
 * left staring at a white screen with no explanation and no way forward.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Keep the stack in the console for diagnosis; the user sees the card below.
    console.error('Unhandled render error:', error, info.componentStack)
  }

  private handleReset = (): void => {
    this.setState({ error: null })
  }

  render(): ReactNode {
    const { error } = this.state
    if (!error) return this.props.children

    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
        <div className="card w-full max-w-md p-6 text-center">
          <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-brand-50 text-brand-600">
            <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5" aria-hidden="true">
              <path
                d="M12 9v4m0 4h.01M10.3 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.7 3.86a2 2 0 0 0-3.42 0Z"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <h1 className="text-title text-stone-900">This page hit an unexpected error</h1>
          <p className="mt-2 text-meta text-stone-500">
            The rest of the system is unaffected. You can retry this page or return to the
            dashboard.
          </p>
          <p className="mt-3 break-words rounded-lg bg-stone-50 px-3 py-2 text-left font-mono text-micro text-stone-600">
            {error.message}
          </p>
          <div className="mt-5 flex justify-center gap-2">
            <button type="button" className="btn-secondary" onClick={this.handleReset}>
              Try again
            </button>
            <a href="/" className="btn-primary">
              Back to dashboard
            </a>
          </div>
        </div>
      </div>
    )
  }
}
