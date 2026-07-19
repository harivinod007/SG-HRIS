import { Link } from 'react-router-dom'

/** The `*` catch-all. Any unmatched URL lands here rather than on a blank screen. */
export default function NotFound() {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center py-24 text-center">
      <img src="/src-logo.svg" alt="" aria-hidden="true" className="mb-5 h-12 w-12 rounded-lg" />
      <p className="tabular text-micro font-bold uppercase tracking-widest text-brand-600">
        Error 404
      </p>
      <h1 className="mt-1.5 text-display text-stone-900">This page does not exist</h1>
      <p className="mt-2 text-meta text-stone-500">
        The address you followed is not part of the HRIS. It may have been moved, or the link
        may be out of date.
      </p>
      <div className="mt-6 flex gap-2">
        <Link to="/" className="btn-primary">
          Back to dashboard
        </Link>
        <Link to="/self-service" className="btn-secondary">
          My workspace
        </Link>
      </div>
    </div>
  )
}
