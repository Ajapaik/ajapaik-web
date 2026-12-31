import { useId, type InputHTMLAttributes, type ReactNode } from "react";

type InputFieldGroupProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  /** Keep the label for screen readers only. */
  hideLabel?: boolean;
  /** Shown after the input, e.g. a button. */
  addon?: ReactNode;
  helpText?: string;
  /** Validation errors, e.g. from `formErrors()`; they mark the input invalid. */
  errors?: string[];
};

/** A labelled text input with an optional addon, styled as a Bootstrap input group. */
export function InputFieldGroup({
  label,
  hideLabel = false,
  addon,
  helpText,
  errors,
  id,
  className,
  ...inputProps
}: InputFieldGroupProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const helpId = `${inputId}-help`;
  const errorId = `${inputId}-error`;
  const hasErrors = errors !== undefined && errors.length > 0;
  const describedBy = [helpText && helpId, hasErrors && errorId].filter(Boolean).join(" ");
  return (
    <div className={className}>
      <label htmlFor={inputId} className={hideLabel ? "visually-hidden" : "form-label"}>
        {label}
      </label>
      <div className={hasErrors ? "input-group has-validation" : "input-group"}>
        <input
          id={inputId}
          className={hasErrors ? "form-control is-invalid" : "form-control"}
          aria-invalid={hasErrors || undefined}
          aria-describedby={describedBy || undefined}
          {...inputProps}
        />
        {addon}
        {hasErrors && (
          <div id={errorId} className="invalid-feedback">
            {errors.join(" ")}
          </div>
        )}
      </div>
      {helpText && (
        <div id={helpId} className="form-text">
          {helpText}
        </div>
      )}
    </div>
  );
}
