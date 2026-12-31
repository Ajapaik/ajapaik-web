export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, body: unknown) {
    super(`The API responded with ${status}.`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

type ApiResult<T> = { data?: T; error?: unknown; response?: Response };

/** The response data of a generated SDK call; throws `ApiError` for error responses. */
export async function responseData<T>(request: Promise<ApiResult<T>>): Promise<T> {
  const { data, error, response } = await request;
  if (error !== undefined || data === undefined) {
    throw new ApiError(response?.status ?? 0, error);
  }
  return data;
}
