import type { RouteObject } from "react-router";

import { AlbumsPage } from "./albums/AlbumsPage";
import { GalleryPage } from "./gallery/GalleryPage";
import { Layout } from "./layout/Layout";
import { NotFoundPage } from "./layout/NotFoundPage";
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
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
