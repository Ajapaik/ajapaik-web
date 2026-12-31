import { chevronLeftIcon, chevronRightIcon } from "../icons/material";
import { Icon } from "./Icon";

type PaginationProps = {
  page: number;
  maxPage: number;
  onPageChange: (page: number) => void;
  label?: string;
};

/** Previous and next page buttons; nothing when everything fits on one page. */
export function Pagination({ page, maxPage, onPageChange, label = "Pages" }: PaginationProps) {
  if (maxPage <= 1) {
    return null;
  }
  const isFirst = page <= 1;
  const isLast = page >= maxPage;
  return (
    <nav aria-label={label}>
      <ul className="pagination justify-content-center my-4">
        <li className={isFirst ? "page-item disabled" : "page-item"}>
          <button
            type="button"
            className="page-link"
            disabled={isFirst}
            onClick={() => onPageChange(page - 1)}
          >
            <Icon src={chevronLeftIcon} label="Previous page" size={20} />
          </button>
        </li>
        <li className="page-item disabled" aria-current="page">
          <span className="page-link text-body">
            Page {page} of {maxPage}
          </span>
        </li>
        <li className={isLast ? "page-item disabled" : "page-item"}>
          <button
            type="button"
            className="page-link"
            disabled={isLast}
            onClick={() => onPageChange(page + 1)}
          >
            <Icon src={chevronRightIcon} label="Next page" size={20} />
          </button>
        </li>
      </ul>
    </nav>
  );
}
