import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <div className="py-5 text-center">
      <h1 className="h3">Page not found</h1>
      <Link to="/">Back to the front page</Link>
    </div>
  );
}
