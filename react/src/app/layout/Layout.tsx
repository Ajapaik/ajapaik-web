import { NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";

import { Icon } from "../../core/components/Icon";
import { SearchBox } from "../../core/components/SearchBox";
import {
  addLocationIcon,
  mapIcon,
  photoAlbumIcon,
  photoLibraryIcon,
} from "../../core/icons/material";
import { withParams } from "../../core/searchParams";
import { LoginModalProvider } from "../auth/LoginModalProvider";
import { UserMenu } from "../auth/UserMenu";
import logo from "./ajapaik-logo.png";

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return `nav-link d-flex align-items-center gap-1${isActive ? " active" : ""}`;
}

/** Searches the albums on the front page and the photos in the gallery, like the legacy header. */
function HeaderSearch() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const target = pathname === "/" ? "/" : pathname.startsWith("/photos") ? "/photos" : null;
  if (!target) {
    return null;
  }
  const label = target === "/" ? "Search albums" : "Search photos";
  return (
    <SearchBox
      key={target}
      value={searchParams.get("q") ?? ""}
      label={label}
      placeholder={label}
      onSearch={(value) =>
        void navigate({
          pathname: target,
          search: withParams(searchParams, { q: value, page: undefined }).toString(),
        })
      }
    />
  );
}

export function Layout() {
  return (
    <LoginModalProvider>
      <div className="d-flex flex-column min-vh-100 bg-body-secondary">
        <header
          className="navbar navbar-expand sticky-top bg-black bg-opacity-75 py-1"
          data-bs-theme="dark"
        >
          <nav className="container-fluid flex-wrap gap-2" aria-label="Main">
            <NavLink to="/" className="navbar-brand py-0">
              <img src={logo} alt="Ajapaik" width={73} height={40} />
            </NavLink>
            <ul className="navbar-nav me-auto">
              <li className="nav-item">
                <NavLink to="/" end className={navLinkClass}>
                  <Icon src={photoAlbumIcon} size={20} />
                  Albums
                </NavLink>
              </li>
              <li className="nav-item">
                <NavLink to="/photos" className={navLinkClass}>
                  <Icon src={photoLibraryIcon} size={20} />
                  Photos
                </NavLink>
              </li>
              <li className="nav-item">
                <NavLink to="/map" className={navLinkClass}>
                  <Icon src={mapIcon} size={20} />
                  Map
                </NavLink>
              </li>
              <li className="nav-item">
                <NavLink to="/geotag" className={navLinkClass}>
                  <Icon src={addLocationIcon} size={20} />
                  Geotag
                </NavLink>
              </li>
            </ul>
            <div data-bs-theme="light">
              <HeaderSearch />
            </div>
            <UserMenu />
          </nav>
        </header>
        <main className="flex-grow-1 p-1">
          <Outlet />
        </main>
      </div>
    </LoginModalProvider>
  );
}
