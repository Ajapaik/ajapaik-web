import { useId, type InputHTMLAttributes, type ReactNode } from "react";

type InputFieldGroupProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  /** Keep the label for screen readers only. */
  hideLabel?: boolean;
  /** Shown after the input, e.g. a button. */
  addon?: ReactNode;
  helpText?: string;
};

/** A labelled text input with an optional addon, styled as a Bootstrap input group. */
export function InputFieldGroup({
  label,
  hideLabel = false,
  addon,
  helpText,
  id,
  className,
  ...inputProps
}: InputFieldGroupProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const helpId = `${inputId}-help`;
  return (
    <div className={className}>
      <label htmlFor={inputId} className={hideLabel ? "visually-hidden" : "form-label"}>
        {label}
      </label>
      <div className="input-group">
        <input
          id={inputId}
          className="form-control"
          aria-describedby={helpText ? helpId : undefined}
          {...inputProps}
        />
        {addon}
      </div>
      {helpText && (
        <div id={helpId} className="form-text">
          {helpText}
        </div>
      )}
    </div>
  );
}
