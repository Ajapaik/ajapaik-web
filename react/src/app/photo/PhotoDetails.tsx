import type { ReactNode } from "react";
import { Link } from "react-router";

import type { PhotoDetail } from "../../core/api/generated/types.gen";

function Detail({ term, children }: { term: string; children: ReactNode }) {
  return (
    <>
      <dt className="col-sm-3">{term}</dt>
      <dd className="col-sm-9">{children}</dd>
    </>
  );
}

function ExternalLink({ href, children }: { href?: string | null; children: string }) {
  return href ? (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ) : (
    children
  );
}

/** The texts of a photo: what it depicts, who made it and where it comes from. */
export function PhotoDetails({ photo }: { photo: PhotoDetail }) {
  const { work, item } = photo;
  const description = work.description ?? work.display_text;
  const date = work.dating.text ?? work.dating.date;
  const source = [item.source?.name, item.source_key].filter(Boolean).join(" ");
  return (
    <dl className="row mb-0">
      {description && <Detail term="Description">{description}</Detail>}
      {work.author.name && <Detail term="Author">{work.author.name}</Detail>}
      {date && <Detail term="Date">{date}</Detail>}
      {work.location.address && <Detail term="Location">{work.location.address}</Detail>}
      {source && (
        <Detail term="Source">
          <ExternalLink href={item.source_url}>{source}</ExternalLink>
        </Detail>
      )}
      {item.licence && (
        <Detail term="Licence">
          <ExternalLink href={item.licence.url}>{item.licence.name}</ExternalLink>
        </Detail>
      )}
      {photo.albums.length > 0 && (
        <Detail term="Albums">
          <ul className="list-inline mb-0">
            {photo.albums.map((album) => (
              <li key={album.id} className="list-inline-item">
                <Link to={`/photos?album=${album.id}`}>{album.name}</Link>
              </li>
            ))}
          </ul>
        </Detail>
      )}
    </dl>
  );
}
