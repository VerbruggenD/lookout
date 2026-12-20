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

export type AccountType = "checking" | "savings";

export type SnapshotSource = "manual" | "import";

export type Account = {
  id: number;
  name: string;
  type: AccountType;
  iban: string;
  currency: string;
  is_active: boolean;
  created_at: string;
};

export type AccountCreateInput = {
  name: string;
  type: AccountType;
  iban: string;
  currency?: string;
  is_active?: boolean;
};

export type AccountUpdateInput = {
  name?: string;
  type?: AccountType;
  iban?: string;
  currency?: string;
  is_active?: boolean;
};

export type BalanceSnapshot = {
  id: number;
  account_id: number;
  as_of_date: string;
  balance_cents: number;
  source: SnapshotSource;
  created_at: string;
};

export type SnapshotCreateInput = {
  as_of_date: string;
  balance_cents: number;
  source?: "manual";
};

export type AccountBalance = {
  balance_cents: number | null;
  as_of_date: string | null;
  source: SnapshotSource | null;
};

export type AccountBalanceSummary = AccountBalance & {
  id: number;
  name: string;
  type: AccountType;
  is_active: boolean;
};

export type BalancesResponse = {
  accounts: AccountBalanceSummary[];
  combined_balance_cents: number;
};

export type ForecastKind = "income" | "expense" | "transfer";

export type RecurrenceFrequency = "weekly" | "monthly" | "yearly";

export type RecurrenceRule = {
  frequency: RecurrenceFrequency;
  interval?: number;
  day_of_month?: number | null;
};

export type ForecastItem = {
  id: number;
  account_id: number;
  transfer_to_account_id: number | null;
  kind: ForecastKind;
  description: string;
  amount_cents: number;
  amount_low_cents: number | null;
  amount_high_cents: number | null;
  slack_days: number;
  start_date: string;
  end_date: string | null;
  recurrence_rule: RecurrenceRule | null;
  is_confirmed: boolean;
  created_at: string;
  updated_at: string;
};

export type ForecastItemCreateInput = {
  account_id: number;
  transfer_to_account_id?: number | null;
  kind: ForecastKind;
  description: string;
  amount_cents: number;
  amount_low_cents?: number | null;
  amount_high_cents?: number | null;
  slack_days?: number;
  start_date: string;
  end_date?: string | null;
  recurrence_rule?: RecurrenceRule | null;
  is_confirmed?: boolean;
};

export type ForecastItemUpdateInput = {
  account_id?: number;
  transfer_to_account_id?: number | null;
  kind?: ForecastKind;
  description?: string;
  amount_cents?: number;
  amount_low_cents?: number | null;
  amount_high_cents?: number | null;
  slack_days?: number;
  start_date?: string;
  end_date?: string | null;
  recurrence_rule?: RecurrenceRule | null;
  is_confirmed?: boolean;
};

export type ForecastItemFilters = {
  account_id?: number;
  kind?: ForecastKind;
};

type ValidationDetail = string | Array<{ msg?: string }>;

async function throwApiError(response: Response): Promise<never> {
  const body = (await response.json().catch(() => null)) as {
    detail?: ValidationDetail;
  } | null;
  const detail = body?.detail;
  if (typeof detail === "string") {
    throw new Error(detail);
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item === "string" ? item : item?.msg))
      .filter((message): message is string => typeof message === "string" && message.length > 0);
    if (messages.length > 0) {
      throw new Error(messages.join("; "));
    }
  }
  throw new Error(`Request failed with status ${response.status}`);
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

export function fetchAccounts(): Promise<Account[]> {
  return apiFetch<Account[]>("/api/accounts");
}

export function createAccount(input: AccountCreateInput): Promise<Account> {
  return apiFetch<Account>("/api/accounts", jsonRequest("POST", input));
}

export function updateAccount(id: number, input: AccountUpdateInput): Promise<Account> {
  return apiFetch<Account>(`/api/accounts/${id}`, jsonRequest("PATCH", input));
}

export function deleteAccount(id: number): Promise<void> {
  return apiFetch<void>(`/api/accounts/${id}`, { method: "DELETE" });
}

export function fetchBalances(): Promise<BalancesResponse> {
  return apiFetch<BalancesResponse>("/api/accounts/balances");
}

export function fetchAccountSnapshots(accountId: number): Promise<BalanceSnapshot[]> {
  return apiFetch<BalanceSnapshot[]>(`/api/accounts/${accountId}/snapshots`);
}

export function createAccountSnapshot(
  accountId: number,
  input: SnapshotCreateInput,
): Promise<BalanceSnapshot> {
  return apiFetch<BalanceSnapshot>(
    `/api/accounts/${accountId}/snapshots`,
    jsonRequest("POST", input),
  );
}

export function fetchAccountBalance(accountId: number): Promise<AccountBalance> {
  return apiFetch<AccountBalance>(`/api/accounts/${accountId}/balance`);
}

export function fetchForecastItems(filters: ForecastItemFilters = {}): Promise<ForecastItem[]> {
  const params = new URLSearchParams();
  if (filters.account_id !== undefined) {
    params.set("account_id", String(filters.account_id));
  }
  if (filters.kind !== undefined) {
    params.set("kind", filters.kind);
  }
  const query = params.toString();
  return apiFetch<ForecastItem[]>(`/api/forecast-items${query ? `?${query}` : ""}`);
}

export function createForecastItem(input: ForecastItemCreateInput): Promise<ForecastItem> {
  return apiFetch<ForecastItem>("/api/forecast-items", jsonRequest("POST", input));
}

export function updateForecastItem(
  id: number,
  input: ForecastItemUpdateInput,
): Promise<ForecastItem> {
  return apiFetch<ForecastItem>(`/api/forecast-items/${id}`, jsonRequest("PATCH", input));
}

export function deleteForecastItem(id: number): Promise<void> {
  return apiFetch<void>(`/api/forecast-items/${id}`, { method: "DELETE" });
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
