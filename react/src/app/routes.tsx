import type { RouteObject } from "react-router";

import { AlbumsPage } from "./albums/AlbumsPage";
import { GalleryPage } from "./gallery/GalleryPage";
import { GeotaggingPage } from "./geotagging/GeotaggingPage";
import { Layout } from "./layout/Layout";
import { NotFoundPage } from "./layout/NotFoundPage";
import { MapPage } from "./map/MapPage";
import { PhotoModal } from "./photo/PhotoModal";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <AlbumsPage /> },
      {
        path: "photos",
        element: <GalleryPage />,
        children: [{ path: ":photoId", element: <PhotoModal /> }],
      },
      {
        path: "map",
        element: <MapPage />,
        children: [{ path: ":photoId", element: <PhotoModal /> }],
      },
      { path: "geotag", element: <GeotaggingPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
