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

export type VirtualAccountKind = "savings" | "spending";
export type VirtualAccount = {
  id: number;
  backing_account_id: number;
  name: string;
  kind: VirtualAccountKind;
  is_active: boolean;
  created_at: string;
};
export type VirtualAccountInput = {
  backing_account_id: number;
  name: string;
  kind: VirtualAccountKind;
  is_active?: boolean;
};
export type VirtualAccountBalance = { balance_cents: number };
export type PotAllocationKind = "allocate" | "release";
export type PotAllocation = {
  id: number;
  virtual_account_id: number;
  date: string;
  amount_cents: number;
  kind: PotAllocationKind;
  note: string | null;
  created_at: string;
};
export type PotAllocationCreateInput = {
  virtual_account_id: number;
  date: string;
  amount_cents: number;
  kind: PotAllocationKind;
  note?: string | null;
};

export type AllocationRuleMode = "fixed" | "percent";
export type AllocationRule = {
  id: number;
  scenario_id: number;
  virtual_account_id: number;
  source_item_id: number;
  mode: AllocationRuleMode;
  /** Cents for fixed rules; basis points for percent rules (10000 = 100%). */
  value: number;
  start_date: string;
  end_date: string | null;
};
export type AllocationRuleInput = Omit<AllocationRule, "id">;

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

export type ProjectionGranularity = "daily" | "weekly";

export type ProjectionExclusionReason =
  | "account_balance_unknown"
  | "transfer_source_balance_unknown"
  | "transfer_target_balance_unknown";

export type ProjectionPoint = {
  date: string;
  balance_cents: number;
};

export type ProjectionAccount = {
  account_id: number;
  name: string;
  points: ProjectionPoint[];
  min_balance_cents: number;
  min_balance_date: string;
  first_below_floor_date: string | null;
};

export type ProjectionExcludedItem = {
  item_id: number;
  reason: ProjectionExclusionReason;
};

export type ProjectionResponse = {
  start_date: string;
  end_date: string;
  granularity: ProjectionGranularity;
  floor_cents: number;
  accounts: ProjectionAccount[];
  combined_points: ProjectionPoint[];
  combined_min_balance_cents: number | null;
  combined_min_balance_date: string | null;
  combined_first_below_floor_date: string | null;
  excluded: ProjectionExcludedItem[];
};

export type ProjectionParams = {
  start_date: string;
  end_date: string;
  granularity?: ProjectionGranularity;
  floor_cents?: number;
};

export type AgendaGoalType = "none" | "pot_target" | "cash_check" | "floor";
export type AgendaEntry = {
  id: number;
  title: string;
  date: string;
  notes: string | null;
  goal_type: AgendaGoalType;
  target_kind: "pot" | "unallocated";
  target_virtual_account_id: number | null;
  target_account_id: number | null;
  goal_amount_cents: number | null;
  window_start: string | null;
  window_end: string | null;
  priority: number;
  created_at: string;
};
export type AgendaEntryInput = {
  title: string;
  date: string;
  notes?: string | null;
  goal_type?: AgendaGoalType;
  target_kind?: "pot" | "unallocated";
  target_virtual_account_id?: number | null;
  target_account_id?: number | null;
  goal_amount_cents?: number | null;
  window_start?: string | null;
  window_end?: string | null;
  priority?: number;
};
export function fetchAgendaEntries(params: { from_date?: string; to_date?: string } = {}): Promise<AgendaEntry[]> {
  const query = new URLSearchParams();
  if (params.from_date) query.set("from_date", params.from_date);
  if (params.to_date) query.set("to_date", params.to_date);
  return apiFetch<AgendaEntry[]>(`/api/agenda-entries${query.size ? `?${query}` : ""}`);
}
export function createAgendaEntry(input: AgendaEntryInput): Promise<AgendaEntry> {
  return apiFetch<AgendaEntry>("/api/agenda-entries", jsonRequest("POST", input));
}
export function updateAgendaEntry(id: number, input: Partial<AgendaEntryInput>): Promise<AgendaEntry> {
  return apiFetch<AgendaEntry>(`/api/agenda-entries/${id}`, jsonRequest("PATCH", input));
}
export function deleteAgendaEntry(id: number): Promise<void> {
  return apiFetch<void>(`/api/agenda-entries/${id}`, { method: "DELETE" });
}

export type TemplatePreview = {
  template_key: "holiday_trip" | "home_cost";
  application_id: string;
  backing_account_id: number;
  virtual_account_id: number | null;
  pot_name: string;
  milestones: Array<{ title: string; date: string; goal_type: "pot_target"; goal_amount_cents: number }>;
  forecast_items: ForecastItemCreateInput[];
  fixed_monthly_savings_cents: number | null;
  payday_date: string | null;
};

export type TemplateApplyResult = {
  application_id: string;
  template_key: "holiday_trip" | "home_cost";
  virtual_account_id: number | null;
  replaced: boolean;
  created_virtual_account: boolean;
  agenda_entry_ids: number[];
  forecast_item_ids: number[];
  allocation_rule_ids: number[];
};

export function previewTemplate(payload: Record<string, unknown>): Promise<TemplatePreview> {
  return apiFetch<TemplatePreview>("/api/templates/preview", jsonRequest("POST", payload));
}

export function applyTemplate(payload: Record<string, unknown>): Promise<TemplateApplyResult> {
  return apiFetch<TemplateApplyResult>("/api/templates/apply", jsonRequest("POST", payload));
}

type ValidationDetail =
  | string
  | Array<{ msg?: string }>
  | { code?: string; message?: string; application_id?: string };

export class ApiError extends Error {
  readonly code: string | null;
  readonly status: number;

  constructor(message: string, status: number, code: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

async function throwApiError(response: Response): Promise<never> {
  const body = (await response.json().catch(() => null)) as {
    detail?: ValidationDetail;
  } | null;
  const detail = body?.detail;
  if (typeof detail === "string") {
    throw new ApiError(detail, response.status);
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item === "string" ? item : item?.msg))
      .filter((message): message is string => typeof message === "string" && message.length > 0);
    if (messages.length > 0) {
      throw new ApiError(messages.join("; "), response.status);
    }
  }
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") {
    throw new ApiError(detail.message, response.status, typeof detail.code === "string" ? detail.code : null);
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

export function fetchVirtualAccounts(): Promise<VirtualAccount[]> {
  return apiFetch<VirtualAccount[]>("/api/virtual-accounts");
}
export function createVirtualAccount(input: VirtualAccountInput): Promise<VirtualAccount> {
  return apiFetch<VirtualAccount>("/api/virtual-accounts", jsonRequest("POST", input));
}
export function updateVirtualAccount(id: number, input: Partial<VirtualAccountInput>): Promise<VirtualAccount> {
  return apiFetch<VirtualAccount>(`/api/virtual-accounts/${id}`, jsonRequest("PATCH", input));
}
export function deleteVirtualAccount(id: number): Promise<void> {
  return apiFetch<void>(`/api/virtual-accounts/${id}`, { method: "DELETE" });
}
export function fetchVirtualAccountBalance(id: number): Promise<VirtualAccountBalance> {
  return apiFetch<VirtualAccountBalance>(`/api/virtual-accounts/${id}/balance`);
}
export function fetchPotAllocations(): Promise<PotAllocation[]> {
  return apiFetch<PotAllocation[]>("/api/pot-allocations");
}
export function createPotAllocation(input: PotAllocationCreateInput): Promise<PotAllocation> {
  return apiFetch<PotAllocation>("/api/pot-allocations", jsonRequest("POST", input));
}
export function fetchAllocationRules(): Promise<AllocationRule[]> {
  return apiFetch<AllocationRule[]>("/api/allocation-rules");
}
export function fetchAllocationRule(id: number): Promise<AllocationRule> {
  return apiFetch<AllocationRule>(`/api/allocation-rules/${id}`);
}
export function createAllocationRule(input: AllocationRuleInput): Promise<AllocationRule> {
  return apiFetch<AllocationRule>("/api/allocation-rules", jsonRequest("POST", input));
}
export function updateAllocationRule(id: number, input: AllocationRuleInput): Promise<AllocationRule> {
  return apiFetch<AllocationRule>(`/api/allocation-rules/${id}`, jsonRequest("PUT", input));
}
export function deleteAllocationRule(id: number): Promise<void> {
  return apiFetch<void>(`/api/allocation-rules/${id}`, { method: "DELETE" });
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

export function fetchProjection(params: ProjectionParams): Promise<ProjectionResponse> {
  const query = new URLSearchParams();
  query.set("start_date", params.start_date);
  query.set("end_date", params.end_date);
  if (params.granularity !== undefined) {
    query.set("granularity", params.granularity);
  }
  if (params.floor_cents !== undefined) {
    query.set("floor_cents", String(params.floor_cents));
  }
  return apiFetch<ProjectionResponse>(`/api/projection?${query.toString()}`);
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
