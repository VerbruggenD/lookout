// API calls are always relative so one build works behind any reverse proxy
// that routes /api to the backend (see README). Money is integer cents and
// percentages are basis points (8000 = 80%).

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

export type Person = { id: number; name: string; net_income_cents: number; save_bp: number; sort_order: number };
export type PersonInput = { name: string; net_income_cents: number; save_bp: number };

export type EnvelopeKind = "fixed_costs" | "savings_goal" | "one_time_purchase" | "buffer";
export type RuleMode = "fixed" | "percent" | "remainder" | "none";
export type Envelope = {
  id: number;
  name: string;
  kind: EnvelopeKind;
  rule_mode: RuleMode;
  /** Cents for fixed rules, basis points for percent rules, 0 otherwise. */
  rule_value: number;
  priority: number;
  color: string;
  target_cents: number | null;
  target_date: string | null;
  start_date: string | null;
  opening_balance_cents: number;
  is_archived: boolean;
  /** Fixed costs paid out every month (a loan) instead of saved up. */
  spend_monthly: boolean;
  balance_cents: number;
  locked: boolean;
};
export type EnvelopeInput = {
  name: string;
  kind: Exclude<EnvelopeKind, "buffer">;
  rule_mode: Exclude<RuleMode, "none">;
  rule_value: number;
  color?: string | null;
  target_cents?: number | null;
  target_date?: string | null;
  start_date?: string | null;
  /** Money already saved for it: moved out of Buffer, so the total stays the same. */
  from_buffer_cents?: number;
  spend_monthly?: boolean;
};
export type EnvelopeUpdate = Partial<Omit<EnvelopeInput, "kind" | "from_buffer_cents">> & {
  /** Buffer only, before the first month close: the starting point. */
  opening_balance_cents?: number;
};

export type Milestone = { id: number; envelope_id: number; title: string; date: string; amount_cents: number };
export type MilestoneInput = Omit<Milestone, "id">;

export type Direction = "in" | "out";
export type Repeat = "none" | "monthly" | "yearly";
export type PlannedItem = {
  id: number;
  envelope_id: number | null;
  direction: Direction;
  title: string;
  amount_cents: number;
  date: string;
  repeat: Repeat;
  end_date: string | null;
};
export type PlannedInput = Omit<PlannedItem, "id">;

export type RealAccount = { id: number; name: string; sort_order: number; is_active: boolean };

export type ProjectionItem = {
  envelope_id: number;
  balance_cents: number;
  allocated_cents: number;
  income_cents: number;
  spent_cents: number;
  rebalance_cents: number;
  shortfall_cents: number;
};
export type ProjectionMonth = {
  month: string;
  actual: boolean;
  /** Set on the "Now" point the dashboard adds: today's balances, not a month's end. */
  now?: boolean;
  savings_cents: number;
  free_cents: number;
  total_cents: number;
  items: ProjectionItem[];
};
export type MilestoneStatus = "reached" | "close" | "short" | "outside" | "past";
export type ProjectionMilestone = Milestone & {
  projected_cents: number | null;
  status: MilestoneStatus;
  extra_per_month_cents: number;
};
export type ProjectionExpense = {
  planned_item_id: number;
  envelope_id: number;
  title: string;
  month: string;
  amount_cents: number;
};
export type Projection = {
  /** Budget months start on this day (10 = "December" runs 10 Dec – 9 Jan). */
  month_start_day: number;
  /** The budget month today falls in. */
  current_month: string;
  past_envelopes: Envelope[];
  first_month: string;
  last_closed_month: string | null;
  monthly_savings_cents: number;
  envelopes: Envelope[];
  months: ProjectionMonth[];
  milestones: ProjectionMilestone[];
  expenses: ProjectionExpense[];
};

export type ClosePreview = {
  month: string;
  savings_cents: number;
  envelopes: { envelope_id: number; start_cents: number; income_cents: number; allocated_cents: number }[];
  planned_expenses: { planned_item_id: number | null; envelope_id: number; title: string; amount_cents: number }[];
  auto_buffer_limit_cents: number;
};
export type CloseInput = {
  month: string;
  balances: { real_account_id: number; balance_cents: number }[];
  spent: { envelope_id: number; amount_cents: number; planned_item_id?: number | null; note?: string | null }[];
  adjustments: { envelope_id: number; amount_cents: number }[];
};
export type MonthClose = {
  id: number;
  month: string;
  actual_total_cents: number;
  planned_total_cents: number;
  difference_cents: number;
  balances: { real_account_id: number; balance_cents: number }[];
};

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

export const fetchPeople = () => apiFetch<Person[]>("/api/people");
export const createPerson = (input: PersonInput) => apiFetch<Person>("/api/people", jsonRequest("POST", input));
export const updatePerson = (id: number, input: Partial<PersonInput>) =>
  apiFetch<Person>(`/api/people/${id}`, jsonRequest("PATCH", input));
export const deletePerson = (id: number) => apiFetch<void>(`/api/people/${id}`, { method: "DELETE" });

export const fetchEnvelopes = () => apiFetch<Envelope[]>("/api/envelopes");
export const createEnvelope = (input: EnvelopeInput) =>
  apiFetch<Envelope>("/api/envelopes", jsonRequest("POST", input));
export const updateEnvelope = (id: number, input: EnvelopeUpdate) =>
  apiFetch<Envelope>(`/api/envelopes/${id}`, jsonRequest("PATCH", input));
export const deleteEnvelope = (id: number) => apiFetch<void>(`/api/envelopes/${id}`, { method: "DELETE" });
export const reorderEnvelopes = (ids: number[]) =>
  apiFetch<Envelope[]>("/api/envelopes/order", jsonRequest("PUT", { ids }));
export const createTransfer = (from: number, to: number, amountCents: number) =>
  apiFetch<Envelope[]>(
    "/api/transfers",
    jsonRequest("POST", { from_envelope_id: from, to_envelope_id: to, amount_cents: amountCents }),
  );

export const fetchMilestones = () => apiFetch<Milestone[]>("/api/milestones");
export const createMilestone = (input: MilestoneInput) =>
  apiFetch<Milestone>("/api/milestones", jsonRequest("POST", input));
export const updateMilestone = (id: number, input: Partial<MilestoneInput>) =>
  apiFetch<Milestone>(`/api/milestones/${id}`, jsonRequest("PATCH", input));
export const deleteMilestone = (id: number) => apiFetch<void>(`/api/milestones/${id}`, { method: "DELETE" });

export const fetchPlanned = () => apiFetch<PlannedItem[]>("/api/planned");
export const createPlanned = (input: PlannedInput) =>
  apiFetch<PlannedItem>("/api/planned", jsonRequest("POST", input));
export const updatePlanned = (id: number, input: Partial<PlannedInput>) =>
  apiFetch<PlannedItem>(`/api/planned/${id}`, jsonRequest("PATCH", input));
export const deletePlanned = (id: number) => apiFetch<void>(`/api/planned/${id}`, { method: "DELETE" });

export const fetchRealAccounts = () => apiFetch<RealAccount[]>("/api/real-accounts");
export const createRealAccount = (name: string) =>
  apiFetch<RealAccount>("/api/real-accounts", jsonRequest("POST", { name }));
export const updateRealAccount = (id: number, input: { name?: string; is_active?: boolean }) =>
  apiFetch<RealAccount>(`/api/real-accounts/${id}`, jsonRequest("PATCH", input));
export const deleteRealAccount = (id: number) =>
  apiFetch<void>(`/api/real-accounts/${id}`, { method: "DELETE" });

export type Household = { month_start_day: number };
export const fetchHousehold = () => apiFetch<Household>("/api/household");
export const updateHousehold = (input: Household) =>
  apiFetch<Household>("/api/household", jsonRequest("PATCH", input));

export const fetchProjection = (months = 12) => apiFetch<Projection>(`/api/projection?months=${months}`);

export const fetchCloses = () => apiFetch<MonthClose[]>("/api/closes");
/** `month` is "YYYY-MM". */
export const fetchClosePreview = (month: string) =>
  apiFetch<ClosePreview>(`/api/closes/preview?month=${encodeURIComponent(month)}`);
export const createClose = (input: CloseInput) => apiFetch<MonthClose>("/api/closes", jsonRequest("POST", input));
export const undoLatestClose = () => apiFetch<void>("/api/closes/latest", { method: "DELETE" });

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
