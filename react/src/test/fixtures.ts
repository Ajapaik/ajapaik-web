import type {
  AlbumCard,
  AlbumPage,
  GalleryPage,
  GalleryPhoto,
  Media,
  PhotoDetail,
  PhotoStats,
  Session,
} from "../core/api/generated/types.gen";

export function session(displayName?: string): Session {
  return {
    is_authenticated: displayName !== undefined,
    language: "en",
    user:
      displayName === undefined
        ? null
        : {
            id: 1,
            display_name: displayName,
            profile_url: "/user/1/",
            permissions: { is_staff: false, is_superuser: false, can_import_csv: false },
            settings: {
              preferred_language: "en",
              newsletter_consent: false,
              wikimedia_commons_rephoto_upload_consent: false,
            },
          },
  };
}

function media(photoId: number): Media {
  return {
    iiif_service_url: `/iiif/3/${photoId}`,
    version: "",
    width: 800,
    height: 600,
    aspect_ratio: 800 / 600,
  };
}

const stats: PhotoStats = {
  view_count: 0,
  like_count: 0,
  comment_count: 0,
  rephoto_count: 0,
  geotag_count: 0,
  dating_count: 0,
  transcription_count: 0,
  annotation_count: 0,
};

const pagination = { page: 1, page_size: 20, max_page: 1, total: 1 };

const noLocation = {
  lat: null,
  lon: null,
  azimuth: null,
  address: null,
  confidence: null,
  azimuth_confidence: null,
};

export function galleryPhoto(id: number, displayText: string): GalleryPhoto {
  return {
    id,
    canonical_url: `/photo/${id}/`,
    work: {
      display_text: displayText,
      author: { name: null, is_uploader: false },
      dating: { text: "1930", date: null },
      location: noLocation,
    },
    media: media(id),
    stats,
    viewer: null,
  };
}

export function galleryPage(
  photos: GalleryPhoto[],
  overrides: Partial<GalleryPage> = {},
): GalleryPage {
  return {
    results: photos,
    pagination: { ...pagination, total: photos.length },
    album: null,
    rephotos_by: null,
    ...overrides,
  };
}

export function albumCard(id: number, name: string, photoCount: number): AlbumCard {
  return {
    id,
    name,
    type: "curated",
    film_stills: false,
    cover: { photo_id: id * 10, media: media(id * 10) },
    stats: { photos: photoCount, geotagged_photos: 0, rephotos: 0, comments: 0 },
  };
}

export function albumPage(albums: AlbumCard[]): AlbumPage {
  return { results: albums, pagination: { ...pagination, total: albums.length } };
}

export function photoDetail(id: number, description: string): PhotoDetail {
  return {
    id,
    canonical_url: `/photo/${id}/`,
    created_at: "2026-01-01T00:00:00Z",
    work: {
      title: null,
      display_text: description,
      description,
      description_original_language: null,
      author: { name: "J. Riet", is_uploader: false },
      dating: { text: "1930", date: null },
      location: { ...noLocation, address: "Tartu" },
      scene: null,
      viewpoint_elevation: null,
      keywords: null,
      people: [],
    },
    item: {
      source: { id: 1, name: "ERM" },
      source_key: "Fk 123",
      source_url: "https://example.com/fk-123",
      licence: { id: 17, name: "CC BY 4.0", url: "https://creativecommons.org/licenses/by/4.0/" },
      types: null,
      source_texts: {
        title: null,
        comment: null,
        event_description_set_note: null,
        text_on_object: null,
        legends_and_descriptions: null,
      },
      reverse_side: null,
      video: null,
    },
    media: media(id),
    uploader: null,
    albums: [{ id: 5, name: "Tartu", type: "curated" }],
    stats,
    viewer: null,
  };
}
