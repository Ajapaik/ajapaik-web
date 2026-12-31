import { useEffect, useId, useRef, type MouseEvent, type ReactNode } from "react";

import styles from "./Modal.module.css";

type ModalProps = {
  title: string;
  onClose: () => void;
  children: ReactNode;
  size?: "sm" | "lg" | "xl";
};

/**
 * A Bootstrap-styled modal on the native `<dialog>`, which traps focus and closes on Escape.
 * The close button and a click outside the content close it too.
 */
export function Modal({ title, onClose, children, size = "xl" }: ModalProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    const previouslyFocused = document.activeElement;
    dialog?.showModal();
    document.body.classList.add("modal-open");
    return () => {
      dialog?.close();
      document.body.classList.remove("modal-open");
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
      className={`modal d-block ${styles.dialog}`}
      aria-labelledby={titleId}
      onClick={handleBackdropClick}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <div className={`modal-dialog modal-dialog-scrollable modal-${size}`}>
        <div className="modal-content">
          <div className="modal-header">
            <h2 id={titleId} className="modal-title fs-5">
              {title}
            </h2>
            <button type="button" className="btn-close" aria-label="Close" onClick={onClose} />
          </div>
          <div className="modal-body">{children}</div>
        </div>
      </div>
    </dialog>
  );
}
