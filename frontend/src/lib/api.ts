// API calls are always relative so one build works behind any reverse proxy
// that routes /api to the backend (see README).

export type AuthUser = {
  id: number;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  is_verified: boolean;
};

export type UserCreateInput = {
  email: string;
  password: string;
  is_superuser?: boolean;
  is_active?: boolean;
  is_verified?: boolean;
};

export type UserUpdateInput = {
  email?: string;
  password?: string;
  is_active?: boolean;
  is_superuser?: boolean;
  is_verified?: boolean;
};

async function throwApiError(response: Response): Promise<never> {
  const body = (await response.json().catch(() => null)) as { detail?: string } | null;
  throw new Error(body?.detail ?? `Request failed with status ${response.status}`);
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "include",
    ...init,
  });

  if (!response.ok) {
    return throwApiError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

function jsonRequest(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export function fetchMe(): Promise<AuthUser> {
  return apiFetch<AuthUser>("/api/users/me");
}

export function updateMe(input: UserUpdateInput): Promise<AuthUser> {
  return apiFetch<AuthUser>("/api/users/me", jsonRequest("PATCH", input));
}

export function fetchUsers(): Promise<AuthUser[]> {
  return apiFetch<AuthUser[]>("/api/users");
}

export function createUser(input: UserCreateInput): Promise<AuthUser> {
  return apiFetch<AuthUser>("/api/users", jsonRequest("POST", input));
}

export function updateUser(id: number, input: UserUpdateInput): Promise<AuthUser> {
  return apiFetch<AuthUser>(`/api/users/${id}`, jsonRequest("PATCH", input));
}

export function deleteUser(id: number): Promise<void> {
  return apiFetch<void>(`/api/users/${id}`, { method: "DELETE" });
}

export async function login(email: string, password: string): Promise<void> {
  const response = await fetch("/api/auth/cookie/login", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username: email, password }),
  });

  if (!response.ok) {
    await throwApiError(response);
  }
}

export async function logout(): Promise<void> {
  await fetch("/api/auth/cookie/logout", {
    method: "POST",
    credentials: "include",
  });
}
