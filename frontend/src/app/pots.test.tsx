import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import PotsPage from "./(app)/pots/page";
import * as api from "@/lib/api";

vi.mock("@/components/require-auth", () => ({ RequireAuth: ({ children }: { children: React.ReactNode }) => children }));
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, fetchAccounts: vi.fn(), fetchVirtualAccounts: vi.fn(), fetchPotAllocations: vi.fn(), fetchForecastItems: vi.fn(), fetchVirtualAccountBalance: vi.fn(), createVirtualAccount: vi.fn(), updateVirtualAccount: vi.fn(), createPotAllocation: vi.fn(), deleteVirtualAccount: vi.fn(), previewTemplate: vi.fn(), applyTemplate: vi.fn() };
});

const account = { id: 1, name: "Checking", type: "checking" as const, iban: "BE00", currency: "EUR", is_active: true, created_at: "2026-01-01" };
const pot = { id: 2, backing_account_id: 1, name: "Holiday", kind: "savings" as const, is_active: true, created_at: "2026-01-01" };
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.fetchAccounts).mockResolvedValue([account]);
  vi.mocked(api.fetchVirtualAccounts).mockResolvedValue([pot]);
  vi.mocked(api.fetchPotAllocations).mockResolvedValue([]);
  vi.mocked(api.fetchForecastItems).mockResolvedValue([]);
  vi.mocked(api.fetchVirtualAccountBalance).mockResolvedValue({ balance_cents: 5000 });
  vi.mocked(api.createVirtualAccount).mockResolvedValue(pot);
  vi.mocked(api.updateVirtualAccount).mockResolvedValue(pot);
  vi.mocked(api.createPotAllocation).mockResolvedValue({ id: 3, virtual_account_id: 2, date: "2026-01-01", amount_cents: 100, kind: "allocate", note: null, created_at: "2026-01-01" });
  vi.mocked(api.deleteVirtualAccount).mockResolvedValue();
  vi.mocked(api.previewTemplate).mockResolvedValue({
    template_key: "home_cost",
    application_id: "home_cost:house",
    backing_account_id: 1,
    virtual_account_id: null,
    pot_name: "House",
    milestones: [],
    forecast_items: [],
    fixed_monthly_savings_cents: 120000,
    payday_date: "2026-12-20",
  });
  vi.mocked(api.applyTemplate).mockResolvedValue({
    application_id: "home_cost:house",
    template_key: "home_cost",
    virtual_account_id: 2,
    replaced: false,
    created_virtual_account: true,
    agenda_entry_ids: [],
    forecast_item_ids: [],
    allocation_rule_ids: [],
  });
});
async function loaded() { render(<PotsPage />); await screen.findByRole("heading", { name: "Holiday" }); }

describe("pots page", () => {
  it("clears create form after successful mutation", async () => {
    await loaded(); fireEvent.change(screen.getByLabelText("Pot name"), { target: { value: "Trip" } }); fireEvent.change(screen.getByLabelText("Backing account"), { target: { value: "1" } }); fireEvent.click(screen.getByRole("button", { name: "Create pot" }));
    await waitFor(() => expect(api.createVirtualAccount).toHaveBeenCalled());
    await waitFor(() => expect((screen.getByLabelText("Pot name") as HTMLInputElement).value).toBe(""));
  });
  it("preserves edit form values and editing mode after failed mutation", async () => {
    vi.mocked(api.updateVirtualAccount).mockRejectedValueOnce(new Error("Save failed")); await loaded(); fireEvent.click(screen.getByRole("button", { name: "Edit" })); fireEvent.change(screen.getByLabelText("Pot name"), { target: { value: "Changed" } }); fireEvent.click(screen.getByRole("button", { name: "Save pot" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Save failed"); expect((screen.getByLabelText("Pot name") as HTMLInputElement).value).toBe("Changed"); expect(screen.getByRole("button", { name: "Save pot" })).toBeTruthy();
  });
  it("shows unavailable when balance request fails", async () => {
    vi.mocked(api.fetchVirtualAccountBalance).mockRejectedValueOnce(new Error("Offline")); await loaded(); expect(screen.getByText("Balance unavailable")).toBeTruthy();
  });
  it("asks before deleting and only deletes on confirmation", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false); await loaded(); fireEvent.click(screen.getByRole("button", { name: "Delete" })); expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Holiday")); expect(api.deleteVirtualAccount).not.toHaveBeenCalled(); confirm.mockReturnValue(true); fireEvent.click(screen.getByRole("button", { name: "Delete" })); await waitFor(() => expect(api.deleteVirtualAccount).toHaveBeenCalledWith(2)); confirm.mockRestore();
  });
  it("shows home template preview details and expense inputs", async () => {
    await loaded();
    fireEvent.change(screen.getByLabelText("Template backing account"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Fixed monthly savings €"), { target: { value: "1200" } });
    fireEvent.click(screen.getByRole("button", { name: "Add expense" }));
    fireEvent.change(screen.getByLabelText("Expense 1 description"), { target: { value: "Notary" } });
    fireEvent.change(screen.getByLabelText("Expense 1 amount"), { target: { value: "2500" } });
    fireEvent.change(screen.getByLabelText("Expense 1 date"), { target: { value: "2027-04-15" } });
    vi.mocked(api.previewTemplate).mockResolvedValueOnce({
      template_key: "home_cost",
      application_id: "home_cost:house",
      backing_account_id: 1,
      virtual_account_id: null,
      pot_name: "House",
      milestones: [],
      forecast_items: [{ account_id: 1, kind: "expense", description: "Notary", amount_cents: 250000, start_date: "2027-04-15", is_confirmed: true }],
      fixed_monthly_savings_cents: 120000,
      payday_date: "2026-12-20",
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview template" }));
    expect(await screen.findByText(/Notary: €2,500\.00 on 2027-04-15/)).toBeTruthy();
  });
  it("confirms literal replacement before applying", async () => {
    await loaded();
    fireEvent.change(screen.getByLabelText("Template backing account"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Fixed monthly savings €"), { target: { value: "1200" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview template" }));
    await screen.findByText(/fixed monthly savings/);

    vi.mocked(api.applyTemplate)
      .mockRejectedValueOnce(new api.ApiError("Replace?", 409, "replacement_confirmation_required"))
      .mockResolvedValueOnce({
        application_id: "home_cost:house",
        template_key: "home_cost",
        virtual_account_id: 2,
        replaced: true,
        created_virtual_account: false,
        agenda_entry_ids: [],
        forecast_item_ids: [],
        allocation_rule_ids: [],
      });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    fireEvent.click(screen.getByRole("button", { name: "Apply template" }));

    await waitFor(() => expect(api.applyTemplate).toHaveBeenCalledTimes(2));
    expect(confirm).toHaveBeenCalledOnce();
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Replace only generated records"));
    confirm.mockRestore();
  });
  it("shows structured template ownership errors", async () => {
    await loaded();
    fireEvent.change(screen.getByLabelText("Template backing account"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Fixed monthly savings €"), { target: { value: "1200" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview template" }));
    await screen.findByText(/fixed monthly savings/);
    vi.mocked(api.applyTemplate).mockRejectedValueOnce(
      new api.ApiError("Cannot replace unrelated rules", 409, "replacement_ownership_conflict"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Apply template" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Cannot replace unrelated rules");
  });
  it("previews holiday milestones", async () => {
    await loaded();
    fireEvent.change(screen.getByLabelText("Template"), { target: { value: "holiday_trip" } });
    fireEvent.change(screen.getByLabelText("Template backing account"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Plan name"), { target: { value: "Summer trip" } });
    fireEvent.change(screen.getByLabelText("Total target €"), { target: { value: "100.01" } });
    fireEvent.change(screen.getByLabelText("Final deadline"), { target: { value: "2027-06-30" } });
    vi.mocked(api.previewTemplate).mockResolvedValueOnce({
      template_key: "holiday_trip",
      application_id: "holiday_trip:summer-trip",
      backing_account_id: 1,
      virtual_account_id: null,
      pot_name: "Summer trip",
      milestones: [
        { title: "Summer trip saving milestone 1", date: "2027-05-31", goal_type: "pot_target", goal_amount_cents: 3333 },
        { title: "Summer trip saving milestone 2", date: "2027-06-30", goal_type: "pot_target", goal_amount_cents: 10001 },
      ],
      forecast_items: [],
      fixed_monthly_savings_cents: null,
      payday_date: null,
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview template" }));
    expect(await screen.findByText(/2027-05-31: Summer trip saving milestone 1/)).toBeTruthy();
  });
  it("persists fixed savings, payday, source, and expense inputs in apply payload", async () => {
    vi.mocked(api.fetchForecastItems).mockResolvedValueOnce([
      {
        id: 9,
        account_id: 1,
        transfer_to_account_id: null,
        kind: "income",
        description: "Salary",
        amount_cents: 300000,
        amount_low_cents: null,
        amount_high_cents: null,
        slack_days: 0,
        start_date: "2027-01-25",
        end_date: null,
        recurrence_rule: null,
        is_confirmed: true,
        created_at: "2027-01-01",
        updated_at: "2027-01-01",
      },
    ]);
    await loaded();
    fireEvent.change(screen.getByLabelText("Template backing account"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Fixed monthly savings €"), { target: { value: "1200" } });
    fireEvent.change(screen.getByLabelText("Payday"), { target: { value: "2027-01-25" } });
    fireEvent.change(screen.getByLabelText("Savings source income"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Add expense" }));
    fireEvent.change(screen.getByLabelText("Expense 1 description"), { target: { value: "Notary" } });
    fireEvent.change(screen.getByLabelText("Expense 1 amount"), { target: { value: "2500" } });
    fireEvent.change(screen.getByLabelText("Expense 1 date"), { target: { value: "2027-04-15" } });
    vi.mocked(api.previewTemplate).mockResolvedValueOnce({
      template_key: "home_cost",
      application_id: "home_cost:house",
      backing_account_id: 1,
      virtual_account_id: null,
      pot_name: "House",
      milestones: [],
      forecast_items: [{ account_id: 1, kind: "expense", description: "Notary", amount_cents: 250000, start_date: "2027-04-15", is_confirmed: true }],
      fixed_monthly_savings_cents: 120000,
      payday_date: "2027-01-25",
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview template" }));
    await screen.findByText(/€1,200\.00 fixed monthly savings/);
    fireEvent.click(screen.getByRole("button", { name: "Apply template" }));
    await waitFor(() => expect(api.applyTemplate).toHaveBeenCalled());
    expect(api.applyTemplate).toHaveBeenCalledWith(expect.objectContaining({
      fixed_monthly_savings_cents: 120000,
      payday_date: "2027-01-25",
      source_forecast_item_id: 9,
      expense_items: [
        { description: "Notary", amount_cents: 250000, date: "2027-04-15" },
      ],
    }));
  });
});
