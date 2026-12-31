import { NavLink, Outlet } from "react-router";

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return isActive ? "nav-link active" : "nav-link";
}

export function Layout() {
  return (
    <>
      <header className="navbar navbar-expand bg-dark" data-bs-theme="dark">
        <nav className="container-xxl" aria-label="Main">
          <NavLink to="/" className="navbar-brand fw-bold">
            Ajapaik
          </NavLink>
          <ul className="navbar-nav">
            <li className="nav-item">
              <NavLink to="/" end className={navLinkClass}>
                Albums
              </NavLink>
            </li>
            <li className="nav-item">
              <NavLink to="/photos" className={navLinkClass}>
                Photos
              </NavLink>
            </li>
          </ul>
        </nav>
      </header>
      <main className="container-xxl py-4">
        <Outlet />
      </main>
    </>
  );
}
