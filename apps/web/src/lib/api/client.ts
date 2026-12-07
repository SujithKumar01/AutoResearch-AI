import createClient, { type Middleware } from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type Meta = Schemas["Meta"];
export type Readiness = Schemas["Readiness"];
export type CheckResult = Schemas["CheckResult"];
export type Me = Schemas["MeOut"];
export type Workspace = Schemas["WorkspaceOut"];
export type Project = Schemas["ProjectOut"];
export type Dataset = Schemas["DatasetOut"];
export type Version = Schemas["VersionOut"];
export type Profile = Schemas["ProfileOut"];
export type Preview = Schemas["PreviewOut"];
export type Member = Schemas["MemberOut"];

/** Problem Details body returned by the API on every error (RFC 9457). */
export type Problem = { code: string; title: string; detail?: string | null; status: number; request_id?: string | null;
  errors?: { loc: (string | number)[]; msg: string }[] };

export class ApiError extends Error {
  constructor(public readonly problem: Problem) {
    super(problem.detail || problem.title);
  }
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

/** Ensures a CSRF cookie exists before the first state-changing request (double-submit, ADR-008). */
async function csrfToken(): Promise<string> {
  let token = readCookie("ar_csrf");
  if (!token) {
    await fetch("/api/v1/auth/csrf", { credentials: "same-origin" });
    token = readCookie("ar_csrf");
  }
  return token ?? "";
}

let refreshing: Promise<boolean> | null = null;

/** One shared refresh at a time; concurrent 401s wait for the same rotation. */
async function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    const res = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": await csrfToken() },
    });
    return res.ok;
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

/**
 * fetch used by every API call: same-origin cookies, CSRF header on unsafe methods, and one transparent
 * retry after refreshing an expired access token.
 */
export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const method = (init.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
  const send = async () => {
    const headers = new Headers(input instanceof Request ? input.headers : undefined);
    new Headers(init.headers).forEach((v, k) => headers.set(k, v));
    if (UNSAFE.has(method)) headers.set("X-CSRF-Token", await csrfToken());
    const req = input instanceof Request ? input.clone() : input;
    return fetch(req, { ...init, headers, credentials: "same-origin" });
  };
  const res = await send();
  const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  if (res.status === 401 && !url.includes("/api/v1/auth/")) {
    if (await refreshSession()) return send();
  }
  return res;
}

const throwOnError: Middleware = {
  async onResponse({ response }) {
    if (!response.ok) {
      const problem = (await response.clone().json().catch(() => null)) as Problem | null;
      throw new ApiError(problem ?? { code: "http_error", title: `HTTP ${response.status}`, status: response.status });
    }
    return response;
  },
};

/** Browser client: same-origin requests to /api/v1/*, proxied by Next.js to the API. Throws ApiError. */
export const api = createClient<paths>({ baseUrl: "", fetch: (r) => apiFetch(r) });
api.use(throwOnError);

/** Server-side base URL of the API (Server Components and route handlers only). */
export function apiInternalUrl(): string {
  return process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8100";
}

/** Server client: talks to the API directly over the internal network. */
export function serverApi() {
  return createClient<paths>({ baseUrl: apiInternalUrl() });
}

/** Upload a file with progress (fetch cannot report upload progress, XMLHttpRequest can). */
export function uploadFile(url: string, file: File, onProgress: (fraction: number) => void,
                           idempotencyKey: string): Promise<Schemas["UploadOut"]> {
  return csrfToken().then(
    (token) =>
      new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", url);
        xhr.withCredentials = true;
        xhr.setRequestHeader("Content-Type", file.type && file.type !== "" ? file.type : "text/csv");
        xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
        xhr.setRequestHeader("X-CSRF-Token", token);
        xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
        xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
        xhr.onerror = () => reject(new ApiError({ code: "network_error", title: "Network error", status: 0 }));
        xhr.onload = () => {
          const body = (() => {
            try {
              return JSON.parse(xhr.responseText);
            } catch {
              return null;
            }
          })();
          if (xhr.status >= 200 && xhr.status < 300) resolve(body);
          else reject(new ApiError(body ?? { code: "http_error", title: `HTTP ${xhr.status}`, status: xhr.status }));
        };
        xhr.send(file);
      }),
  );
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const fields = err.problem.errors?.map((e) => `${e.loc.slice(1).join(".")}: ${e.msg}`).join("; ");
    return fields ? `${err.message} ${fields}` : err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong.";
}
