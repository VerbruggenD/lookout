"use client";

import { useState } from "react";
import { Modal } from "@/components/bits";
import {
  createEnvelope,
  createMilestone,
  createPlanned,
  type Envelope,
  type Projection,
  type Repeat,
  type RuleMode,
} from "@/lib/api";
import { asksSaved, bufferAfter, buildEnvelope, purchaseSuggestion, type Choice, type EnvelopeForm } from "@/lib/envelope-form";
import { parseEuroToCents } from "@/lib/money";
import { formatEuro, periodOf } from "@/lib/plan";
import { bufferHeadroom, monthlyRoom } from "@/lib/headroom";
import { HeadroomNote } from "@/components/headroom";
import { attempt } from "@/lib/use-load";

const TYPES: { key: Choice; title: string; text: string }[] = [
  { key: "fixed_costs", title: "Fixed costs", text: "Loan, energy. Fixed € a month, locked." },
  { key: "savings_goal", title: "Savings goal", text: "Vacation, renovation. Fixed, % or the rest." },
  { key: "one_time_purchase", title: "One-time purchase", text: "New phone. Target and date." },
  { key: "one_time_income", title: "One-time income", text: "Holiday pay, bonus. Amount and date." },
];

const MODES: { key: Exclude<RuleMode, "none">; title: string; text: string }[] = [
  { key: "fixed", title: "Fixed €", text: "The same amount every month" },
  { key: "percent", title: "% of free savings", text: "A share of what is left after locked envelopes" },
  { key: "remainder", title: "The rest", text: "Shares whatever is left, evenly" },
];

/** Three screens: name → type → amount and date. Creates the rows behind the scenes. */
export function NewEnvelopeDialog({
  plan,
  envelopes,
  firstMonth,
  onClose,
  onCreated,
}: {
  plan: Projection;
  envelopes: Envelope[];
  firstMonth: string;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [type, setType] = useState<Choice>("savings_goal");
  const [mode, setMode] = useState<Exclude<RuleMode, "none">>("fixed");
  const [amount, setAmount] = useState("");
  const [percent, setPercent] = useState("");
  const [target, setTarget] = useState("");
  const [date, setDate] = useState("");
  const [billAmount, setBillAmount] = useState("");
  const [billDate, setBillDate] = useState("");
  const [billRepeat, setBillRepeat] = useState<Repeat>("yearly");
  const [incomeTo, setIncomeTo] = useState("");
  const [payMonthly, setPayMonthly] = useState(true);
  const [saved, setSaved] = useState("");
  const [startDate, setStartDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const form: EnvelopeForm = {
    name, type, mode, amount, percent, target, date, startDate, saved, payMonthly, billAmount, billDate, billRepeat,
    incomeTo,
  };
  const suggestion = purchaseSuggestion(form, firstMonth);
  const showSaved = asksSaved(form);
  const bufferNow = envelopes.find((e) => e.kind === "buffer")?.balance_cents ?? 0;
  const bufferLeft = bufferAfter(form, bufferNow);
  const incomeHeadroom =
    type === "one_time_income" && date
      ? bufferHeadroom(plan, {
          dayIso: date,
          direction: "in",
          envelopeId: incomeTo ? Number(incomeTo) : null,
          cents: parseEuroToCents(amount) ?? 0,
        })
      : null;
  const purchaseMonthly = type === "one_time_purchase" ? (amount.trim() ? parseEuroToCents(amount) : suggestion) : null;
  const startMonth = startDate ? periodOf(startDate, plan.month_start_day) : plan.first_month;
  const room =
    type === "one_time_purchase" && date
      ? monthlyRoom(plan, startMonth > plan.first_month ? startMonth : plan.first_month, periodOf(date, plan.month_start_day))
      : null;
  // Buffer in the purchase month, as it stands (the price itself is paid from the new envelope).
  const purchaseHeadroom =
    type === "one_time_purchase" && date
      ? bufferHeadroom(plan, { dayIso: date, direction: "in", envelopeId: -1, cents: 0 })
      : null;

  const next = () => {
    if (step === 0 && !name.trim()) return setError("Give it a name");
    setError(null);
    setStep(step + 1);
  };

  async function save() {
    setError(null);
    const built = buildEnvelope(form, firstMonth);
    if (!built.ok) return setError(built.error);
    const plan = built.plan;
    setBusy(true);
    const ok = await attempt(async () => {
      if (plan.kind === "income") {
        await createPlanned(plan.planned);
        return;
      }
      const envelope = await createEnvelope(plan.envelope);
      if (plan.milestone) await createMilestone({ ...plan.milestone, envelope_id: envelope.id });
      for (const item of plan.planned ?? []) await createPlanned({ ...item, envelope_id: envelope.id });
    }, setError);
    setBusy(false);
    if (ok) onCreated();
  }

  return (
    <Modal title="New envelope" onClose={onClose}>
      <div className="steps" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <span key={i} className={i <= step ? "on" : undefined} />
        ))}
      </div>

      {step === 0 && (
        <label className="field">
          Name
          <input id="env-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Vacation" onKeyDown={(e) => e.key === "Enter" && next()} />
        </label>
      )}

      {step === 1 && (
        <div className="tiles" role="radiogroup" aria-label="Type">
          {TYPES.map((t) => (
            <button key={t.key} type="button" role="radio" aria-checked={type === t.key} className={`tile${type === t.key ? " on" : ""}`} onClick={() => setType(t.key)}>
              <b>{t.title}</b>
              <span className="small mute">{t.text}</span>
            </button>
          ))}
        </div>
      )}

      {step === 2 && (
        <div className="form">
          {type === "fixed_costs" && (
            <>
              <div className="tiles" role="radiogroup" aria-label="How it is paid">
                <button type="button" role="radio" aria-checked={payMonthly} className={`tile${payMonthly ? " on" : ""}`} onClick={() => setPayMonthly(true)}>
                  <b>Paid every month</b>
                  <span className="small mute">Loan, rent. Gone each month, nothing builds up.</span>
                </button>
                <button type="button" role="radio" aria-checked={!payMonthly} className={`tile${!payMonthly ? " on" : ""}`} onClick={() => setPayMonthly(false)}>
                  <b>Saved for bills</b>
                  <span className="small mute">Energy, insurance. Builds up until the bill comes.</span>
                </button>
              </div>
              <label className="field">
                Per month (€)
                <input id="env-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder={payMonthly ? "1450" : "220"} />
              </label>
              {!payMonthly && <p className="small mute">Optional: a bill paid from it</p>}
              {!payMonthly && <div className="form inline">
                <label className="field">
                  Bill (€)
                  <input id="env-bill" inputMode="decimal" value={billAmount} onChange={(e) => setBillAmount(e.target.value)} placeholder="1300" />
                </label>
                <label className="field">
                  First date
                  <input id="env-bill-date" type="date" value={billDate} onChange={(e) => setBillDate(e.target.value)} />
                </label>
                <label className="field">
                  Repeats
                  <select id="env-bill-repeat" value={billRepeat} onChange={(e) => setBillRepeat(e.target.value as Repeat)}>
                    <option value="none">Once</option>
                    <option value="monthly">Monthly</option>
                    <option value="yearly">Yearly</option>
                  </select>
                </label>
              </div>}
            </>
          )}

          {type === "savings_goal" && (
            <>
              <div className="tiles" role="radiogroup" aria-label="How it saves">
                {MODES.map((m) => (
                  <button key={m.key} type="button" role="radio" aria-checked={mode === m.key} className={`tile${mode === m.key ? " on" : ""}`} onClick={() => setMode(m.key)}>
                    <b>{m.title}</b>
                    <span className="small mute">{m.text}</span>
                  </button>
                ))}
              </div>
              {mode === "fixed" && (
                <label className="field">
                  Per month (€, empty for nothing monthly)
                  <input id="env-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0" />
                </label>
              )}
              {mode === "percent" && (
                <label className="field">
                  Share of free savings (%)
                  <input id="env-percent" inputMode="decimal" value={percent} onChange={(e) => setPercent(e.target.value)} placeholder="40" />
                </label>
              )}
              <div className="form inline">
                <label className="field">
                  Target (€, optional)
                  <input id="env-target" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="7500" />
                </label>
                <label className="field">
                  Goal date (optional)
                  <input id="env-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
                </label>
              </div>
              {date && (
                <p className="small mute">
                  It saves until that month, is spent then, and disappears after you close that month.
                </p>
              )}
            </>
          )}

          {type === "one_time_purchase" && (
            <>
              <div className="form inline">
                <label className="field">
                  Price (€)
                  <input id="env-target" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} placeholder="900" />
                </label>
                <label className="field">
                  Buy on
                  <input id="env-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
                </label>
              </div>
              <label className="field">
                Per month (€)
                <input id="env-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder={suggestion ? String(Math.ceil(suggestion / 100)) : "300"} />
              </label>
              {suggestion !== null && <p className="small">Suggested: <b>{formatEuro(suggestion)} / month</b></p>}
              {room && purchaseMonthly !== null && (
                <p className="small" role="status">
                  Each month at least <b>{formatEuro(room.cents)}</b> now goes to Buffer and &ldquo;the rest&rdquo;
                  envelopes. Saving {formatEuro(purchaseMonthly)} for this leaves{" "}
                  <b style={{ color: room.cents - purchaseMonthly < 0 ? "var(--hot)" : "var(--ok)" }}>
                    {formatEuro(room.cents - purchaseMonthly)}
                  </b>
                  {room.cents - purchaseMonthly < 0 ? " — other envelopes would get less." : "."}
                </p>
              )}
              <HeadroomNote headroom={purchaseHeadroom} />
            </>
          )}

          {type === "one_time_income" && (
            <div className="form inline">
              <label className="field">
                Amount (€)
                <input id="env-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="2400" />
              </label>
              <label className="field">
                Date
                <input id="env-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </label>
              <label className="field">
                Goes to
                <select id="env-income-to" value={incomeTo} onChange={(e) => setIncomeTo(e.target.value)}>
                  <option value="">The waterfall</option>
                  {envelopes.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}
          {type === "one_time_income" && <HeadroomNote headroom={incomeHeadroom} />}

          {type !== "one_time_income" && (
            <label className="field">
              {type === "fixed_costs" && payMonthly ? "First payment on (optional)" : "Start saving on (optional)"}
              <input id="env-start" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              <span className="small mute">Leave empty to start now. Until then it takes nothing.</span>
            </label>
          )}

          {showSaved && (
            <label className="field">
              Already saved for this today (€)
              <input id="env-saved" inputMode="decimal" value={saved} onChange={(e) => setSaved(e.target.value)} placeholder="0" />
              <span className="small mute">
                Comes out of Buffer ({formatEuro(bufferNow)} now), so your total stays the same. Leave empty if none.
              </span>
              {bufferLeft !== null && (
                <span className={`small${bufferLeft < 0 ? " error" : ""}`}>
                  Buffer after: {formatEuro(bufferLeft)}
                  {bufferLeft < 0 && " — set your starting point on the Month close page first, or take less."}
                </span>
              )}
            </label>
          )}
        </div>
      )}

      {error && <p className="error" role="alert">{error}</p>}
      <div className="spread">
        <button type="button" onClick={() => (step === 0 ? onClose() : setStep(step - 1))}>
          {step === 0 ? "Cancel" : "Back"}
        </button>
        {step < 2 ? (
          <button type="button" className="primary" onClick={next}>
            Next
          </button>
        ) : (
          <button type="button" className="primary" disabled={busy} onClick={() => void save()}>
            {type === "one_time_income" ? "Add income" : "Create envelope"}
          </button>
        )}
      </div>
    </Modal>
  );
}
