import type { ReactNode } from "react";

type QueryStatusProps = {
  isPending: boolean;
  error: Error | null;
  onRetry?: () => void;
  children: ReactNode;
};

/** A spinner while loading, an error message on failure, otherwise the children. */
export function QueryStatus({ isPending, error, onRetry, children }: QueryStatusProps) {
  if (isPending) {
    return (
      <div className="d-flex justify-content-center py-5">
        <div className="spinner-border text-secondary" role="status">
          <span className="visually-hidden">Loading…</span>
        </div>
      </div>
    );
  }
  if (error) {
    return (
      <div className="alert alert-danger d-flex align-items-center gap-2" role="alert">
        <span>Something went wrong while loading.</span>
        {onRetry && (
          <button type="button" className="btn btn-sm btn-outline-danger" onClick={onRetry}>
            Try again
          </button>
        )}
      </div>
    );
  }
  return children;
}
