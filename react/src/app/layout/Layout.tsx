import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";

import { Icon } from "../../core/components/Icon";
import { SearchBox } from "../../core/components/SearchBox";
import {
  addLocationIcon,
  infoIcon,
  mapIcon,
  photoAlbumIcon,
  photoLibraryIcon,
} from "../../core/icons/material";
import { withParams } from "../../core/searchParams";
import { LoginModalProvider } from "../auth/LoginModalProvider";
import { UserMenu } from "../auth/UserMenu";
import { AboutModal } from "./AboutModal";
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
  const [showAbout, setShowAbout] = useState(false);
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
            <ul className="navbar-nav">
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
            <div className="ms-auto d-flex align-items-center gap-2">
              <button
                type="button"
                className="btn btn-link link-light p-0"
                aria-label="About Ajapaik"
                title="About Ajapaik"
                onClick={() => setShowAbout(true)}
              >
                <Icon src={infoIcon} size={28} />
              </button>
              <a
                href="https://www.facebook.com/ajapaik"
                target="_blank"
                rel="noopener noreferrer"
                className="link-light"
                aria-label="Ajapaik on Facebook"
                title="Ajapaik on Facebook"
              >
                <svg aria-hidden="true" width="28" height="28" viewBox="0 0 24 24">
                  <path
                    fill="currentColor"
                    d="M17,2V2H17V6H15C14.31,6 14,6.81 14,7.5V10H14L17,10V14H14V22H10V14H7V10H10V6A4,4 0 0,1 14,2H17Z"
                  />
                </svg>
              </a>
              <UserMenu />
            </div>
          </nav>
        </header>
        <main className="flex-grow-1 p-1">
          <Outlet />
        </main>
        {showAbout && <AboutModal onClose={() => setShowAbout(false)} />}
      </div>
    </LoginModalProvider>
  );
}
