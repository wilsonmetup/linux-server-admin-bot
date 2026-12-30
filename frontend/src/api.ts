// Calls to the private API. The session stays in memory only, and is opened with the data signed by Telegram.
import { telegram } from "./telegram";

const TIMEOUT_MS = 20_000;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(code);
  }
}

let login: Promise<string> | null = null;

async function send(path: string, init: RequestInit): Promise<Response> {
  // AbortSignal.timeout is missing in the older WebViews
  const stop = new AbortController();
  setTimeout(() => stop.abort(), TIMEOUT_MS);
  try {
    return await fetch(path, { ...init, signal: stop.signal });
  } catch {
    throw new ApiError(0, "offline");
  }
}

async function read<T>(response: Response): Promise<T> {
  const body: unknown = await response.json().catch(() => null);
  if (response.ok && body !== null) return body as T;
  const code = (body as { error?: string } | null)?.error;
  throw new ApiError(response.ok ? 0 : response.status, code ?? "offline");
}

async function openSession(): Promise<string> {
  const response = await send("/api/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ init_data: telegram()?.initData ?? "" }),
  });
  return (await read<{ token: string }>(response)).token;
}

function session(): Promise<string> {
  login ??= openSession().catch((error: unknown) => {
    // A refused login stays refused until the page is opened again: asking more would change nothing
    if (!(error instanceof ApiError && [401, 403].includes(error.status))) login = null;
    throw error;
  });
  return login;
}

export function forgetSession() {
  login = null;
}

export async function get<T>(path: string): Promise<T> {
  const current = session();
  const response = await send(path, { headers: { Authorization: `Bearer ${await current}` } });
  if (response.status !== 401) return read<T>(response);
  // Expired: one new login, which works only while the data of Telegram is fresh
  if (login === current) forgetSession();
  return read<T>(await send(path, { headers: { Authorization: `Bearer ${await session()}` } }));
}
