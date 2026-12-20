import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AllocationRulesPage from "./(app)/allocation-rules/page";
import * as api from "@/lib/api";

vi.mock("@/components/require-auth", () => ({
  RequireAuth: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("@/lib/api", async (importOriginal: () => Promise<typeof import("@/lib/api")>) => {
  const actual = await importOriginal();
  return {
    ...actual,
    fetchAllocationRules: vi.fn(),
    fetchForecastItems: vi.fn(),
    fetchVirtualAccounts: vi.fn(),
    createAllocationRule: vi.fn(),
  };
});

const rule: api.AllocationRule = {
  id: 5,
  scenario_id: 1,
  virtual_account_id: 2,
  source_item_id: 3,
  mode: "fixed",
  value: 1250,
  start_date: "2026-01-01",
  end_date: null,
};
const virtualAccount: api.VirtualAccount = {
  id: 2,
  backing_account_id: 1,
  name: "Holiday",
  kind: "savings",
  is_active: true,
  created_at: "2026-01-01",
};
const forecastItem: api.ForecastItem = {
  id: 3,
  account_id: 1,
  transfer_to_account_id: null,
  kind: "income",
  description: "Monthly bonus",
  amount_cents: 50000,
  amount_low_cents: null,
  amount_high_cents: null,
  slack_days: 0,
  start_date: "2026-01-01",
  end_date: null,
  recurrence_rule: null,
  is_confirmed: false,
  created_at: "2026-01-01",
  updated_at: "2026-01-01",
};

afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.fetchAllocationRules).mockResolvedValue([]);
  vi.mocked(api.fetchForecastItems).mockResolvedValue([forecastItem]);
  vi.mocked(api.fetchVirtualAccounts).mockResolvedValue([virtualAccount]);
  vi.mocked(api.createAllocationRule).mockResolvedValue(rule);
});

async function loadPage() {
  render(<AllocationRulesPage />);
  await screen.findByRole("heading", { name: "Create allocation rule" });
}

function setValidForm() {
  fireEvent.change(screen.getByLabelText("Virtual account"), {
    target: { value: "2" },
  });
  fireEvent.change(screen.getByLabelText("Source forecast item"), {
    target: { value: "3" },
  });
  fireEvent.change(screen.getByLabelText(/Value/), {
    target: { value: "1250" },
  });
}

function submitForm() {
  const form = screen.getByRole("heading", { name: "Create allocation rule" })
    .closest("form");
  if (!form) throw new Error("Allocation rule form not found");
  fireEvent.submit(form);
}

describe("allocation rules page", () => {
  it("explains units and renders rules with related names", async () => {
    vi.mocked(api.fetchAllocationRules).mockResolvedValue([rule]);
    await loadPage();

    expect(screen.getByText(/fixed values are in cents/i)).toBeTruthy();
    expect(screen.getByText(/100 bp = 1%, 10000 bp = 100%/i)).toBeTruthy();
    expect(screen.getByText("Monthly bonus to Holiday")).toBeTruthy();
    expect(screen.getByText(/1250 cents \(fixed\)/)).toBeTruthy();
  });

  it("creates a percent rule and adds it to the list", async () => {
    await loadPage();
    vi.mocked(api.createAllocationRule).mockResolvedValue({
      ...rule,
      mode: "percent",
      value: 2500,
      start_date: "2026-02-01",
      end_date: "2026-12-31",
    });
    fireEvent.change(screen.getByLabelText("Allocation mode"), {
      target: { value: "percent" },
    });
    setValidForm();
    fireEvent.change(screen.getByLabelText("Value (basis points)"), {
      target: { value: "2500" },
    });
    fireEvent.change(screen.getByLabelText("Start date"), {
      target: { value: "2026-02-01" },
    });
    fireEvent.change(screen.getByLabelText("End date (optional)"), {
      target: { value: "2026-12-31" },
    });
    submitForm();

    await waitFor(() =>
      expect(api.createAllocationRule).toHaveBeenCalledWith({
        scenario_id: 1,
        virtual_account_id: 2,
        source_item_id: 3,
        mode: "percent",
        value: 2500,
        start_date: "2026-02-01",
        end_date: "2026-12-31",
      }),
    );
    expect(await screen.findByText(/2500 basis points \(25.00%\)/)).toBeTruthy();
  });

  it("rejects invalid scenario, date range, and allocation values", async () => {
    await loadPage();
    setValidForm();
    fireEvent.change(screen.getByLabelText("Scenario ID"), {
      target: { value: "0" },
    });
    submitForm();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Enter a positive whole-number scenario ID.",
    );

    fireEvent.change(screen.getByLabelText("Scenario ID"), {
      target: { value: "1" },
    });
    fireEvent.change(screen.getByLabelText("Start date"), {
      target: { value: "2026-03-02" },
    });
    fireEvent.change(screen.getByLabelText("End date (optional)"), {
      target: { value: "2026-03-01" },
    });
    submitForm();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "The end date must be on or after the start date.",
    );

    fireEvent.change(screen.getByLabelText("End date (optional)"), {
      target: { value: "" },
    });
    fireEvent.change(screen.getByLabelText("Value (cents)"), {
      target: { value: "-1" },
    });
    submitForm();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Enter a positive whole-number value.",
    );
    expect(api.createAllocationRule).not.toHaveBeenCalled();
  });

  it("shows loading, request errors, and an empty list", async () => {
    let resolveRules!: (items: api.AllocationRule[]) => void;
    vi.mocked(api.fetchAllocationRules).mockReturnValue(
      new Promise((resolve) => {
        resolveRules = resolve;
      }),
    );
    render(<AllocationRulesPage />);
    expect(screen.getByRole("status").textContent).toContain("Loading allocation rules");
    resolveRules([]);
    expect(await screen.findByText("No allocation rules yet.")).toBeTruthy();

    cleanup();
    vi.mocked(api.fetchAllocationRules).mockRejectedValueOnce(new Error("Offline"));
    render(<AllocationRulesPage />);
    expect((await screen.findByRole("alert")).textContent).toContain("Offline");
  });
});
