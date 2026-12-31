import { useEffect, useId, useRef, useState, type MouseEvent, type ReactNode } from "react";

import styles from "./Modal.module.css";

type ModalProps = {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** Buttons and links at the bottom of the modal. */
  footer?: ReactNode;
  /** "md" is Bootstrap's default modal width. */
  size?: "sm" | "md" | "lg" | "xl";
};

// Modals can stack, e.g. the login modal over a photo; the page stays locked until the last one closes.
let openModalCount = 0;

/**
 * A Bootstrap-styled modal on the native `<dialog>`, which traps focus and closes on Escape.
 * The close button and a click outside the content close it too. A modal opened over another one
 * stacks on top of it, with a lighter backdrop; closing it closes only that modal.
 */
export function Modal({ title, onClose, children, footer, size = "xl" }: ModalProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [isStacked] = useState(() => openModalCount > 0);

  useEffect(() => {
    const dialog = dialogRef.current;
    const previouslyFocused = document.activeElement;
    dialog?.showModal();
    openModalCount += 1;
    document.body.classList.add("modal-open");
    return () => {
      dialog?.close();
      openModalCount -= 1;
      if (openModalCount === 0) {
        document.body.classList.remove("modal-open");
      }
      if (previouslyFocused instanceof HTMLElement) {
        previouslyFocused.focus();
      }
    };
  }, []);

  // The dialog fills the screen, so a click on the dialog itself is outside the content.
  function handleBackdropClick(event: MouseEvent<HTMLDialogElement>) {
    if (event.target === event.currentTarget) {
      onClose();
    }
  }

  return (
    // Escape is handled natively through the cancel event, so no key handler is needed.
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
    <dialog
      ref={dialogRef}
      className={`modal d-block ${styles.dialog}${isStacked ? ` ${styles.stacked}` : ""}`}
      aria-labelledby={titleId}
      onClick={handleBackdropClick}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <div
        className={`modal-dialog modal-dialog-scrollable${size === "md" ? "" : ` modal-${size}`}`}
      >
        <div className="modal-content">
          <div className="modal-header">
            <h2 id={titleId} className="modal-title fs-5">
              {title}
            </h2>
            <button type="button" className="btn-close" aria-label="Close" onClick={onClose} />
          </div>
          <div className="modal-body">{children}</div>
          {footer && <div className="modal-footer">{footer}</div>}
        </div>
      </div>
    </dialog>
  );
}
