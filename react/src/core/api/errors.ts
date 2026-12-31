import { ApiError } from "./request";

export type FormErrors = {
  /** Errors about the whole form, e.g. wrong credentials. */
  form: string[];
  /** Errors by field name. */
  fields: Record<string, string[]>;
};

const GENERIC_ERROR = "Something went wrong. Please try again.";

function messages(value: unknown): string[] {
  if (typeof value === "string") {
    return [value];
  }
  return Array.isArray(value) ? value.filter((item) => typeof item === "string") : [];
}

/**
 * The messages of a DRF validation error (`{"field": ["message"], "non_field_errors": [...]}`)
 * or of another error response (`{"detail": "message"}`).
 */
export function formErrors(error: unknown): FormErrors {
  const body = error instanceof ApiError ? error.body : undefined;
  if (!body || typeof body !== "object") {
    return { form: [GENERIC_ERROR], fields: {} };
  }
  const result: FormErrors = { form: [], fields: {} };
  for (const [name, value] of Object.entries(body)) {
    if (name === "detail" || name === "non_field_errors") {
      result.form.push(...messages(value));
    } else {
      result.fields[name] = messages(value);
    }
  }
  if (result.form.length === 0 && Object.keys(result.fields).length === 0) {
    result.form.push(GENERIC_ERROR);
  }
  return result;
}
