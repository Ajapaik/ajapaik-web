/** A positive integer query parameter, or `fallback` when it is missing or invalid. */
export function readPositiveInt(params: URLSearchParams, name: string, fallback: number): number;
export function readPositiveInt(
  params: URLSearchParams,
  name: string,
  fallback?: undefined,
): number | undefined;
export function readPositiveInt(
  params: URLSearchParams,
  name: string,
  fallback?: number,
): number | undefined {
  const value = Number(params.get(name));
  return Number.isInteger(value) && value > 0 ? value : fallback;
}

/** A copy of `params` with the given values set; empty values are removed. */
export function withParams(
  params: URLSearchParams,
  values: Record<string, string | number | undefined>,
): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const [name, value] of Object.entries(values)) {
    if (value === undefined || value === "") {
      next.delete(name);
    } else {
      next.set(name, String(value));
    }
  }
  return next;
}
