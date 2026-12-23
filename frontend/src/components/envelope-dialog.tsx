"use client";

import { useState } from "react";
import { Modal } from "@/components/bits";
import {
  createEnvelope,
  createMilestone,
  createPlanned,
  type Envelope,
  type EnvelopeInput,
  type Repeat,
  type RuleMode,
} from "@/lib/api";
import { parseEuroToCents } from "@/lib/money";
import { formatEuro, parsePercentToBp, suggestedMonthly } from "@/lib/plan";
import { attempt } from "@/lib/use-load";

type Choice = "fixed_costs" | "savings_goal" | "one_time_purchase" | "one_time_income";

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
  envelopes,
  firstMonth,
  onClose,
  onCreated,
}: {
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
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const targetCents = parseEuroToCents(target);
  const suggestion =
    type === "one_time_purchase" && targetCents && date
      ? suggestedMonthly(targetCents, 0, firstMonth, date)
      : null;

  const next = () => {
    if (step === 0 && !name.trim()) return setError("Give it a name");
    setError(null);
    setStep(step + 1);
  };

  async function save() {
    setError(null);
    const cents = parseEuroToCents(amount);
    if (type === "one_time_income") {
      if (!cents || cents <= 0 || !date) return setError("Enter an amount and a date");
      setBusy(true);
      const ok = await attempt(
        () =>
          createPlanned({
            title: name.trim(),
            direction: "in",
            amount_cents: cents,
            date,
            envelope_id: incomeTo ? Number(incomeTo) : null,
            repeat: "none",
            end_date: null,
          }),
        setError,
      );
      setBusy(false);
      if (ok) onCreated();
      return;
    }

    const input: EnvelopeInput = { name: name.trim(), kind: type, rule_mode: "fixed", rule_value: 0 };
    if (type === "fixed_costs") {
      if (!cents || cents <= 0) return setError("Enter the monthly amount");
      input.rule_value = cents;
      input.spend_monthly = payMonthly;
    } else if (type === "one_time_purchase") {
      const monthly = cents ?? suggestion;
      if (!targetCents || !date || !monthly) return setError("Enter the price and the date");
      Object.assign(input, { rule_value: monthly, target_cents: targetCents, target_date: date });
    } else {
      input.rule_mode = mode;
      if (mode === "fixed") {
        if (!cents || cents <= 0) return setError("Enter the monthly amount");
        input.rule_value = cents;
      } else if (mode === "percent") {
        const bp = parsePercentToBp(percent);
        if (!bp) return setError("Enter a percentage between 0.01 and 100");
        input.rule_value = bp;
      }
      if (target) {
        if (!targetCents) return setError("The target is not a valid amount");
        input.target_cents = targetCents;
      }
    }

    setBusy(true);
    const ok = await attempt(async () => {
      const envelope = await createEnvelope(input);
      if (type === "one_time_purchase") {
        await createMilestone({ envelope_id: envelope.id, title: `Buy ${input.name}`, date, amount_cents: targetCents! });
        await createPlanned({
          envelope_id: envelope.id, direction: "out", title: `Buy ${input.name}`,
          amount_cents: targetCents!, date, repeat: "none", end_date: null,
        });
      }
      if (type === "savings_goal" && targetCents && date) {
        await createMilestone({ envelope_id: envelope.id, title: input.name, date, amount_cents: targetCents });
      }
      const billCents = parseEuroToCents(billAmount);
      if (type === "fixed_costs" && !payMonthly && billCents && billDate) {
        await createPlanned({
          envelope_id: envelope.id, direction: "out", title: `${input.name} bill`,
          amount_cents: billCents, date: billDate, repeat: billRepeat, end_date: null,
        });
      }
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
                  Per month (€)
                  <input id="env-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="300" />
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
                  Reach it by (optional)
                  <input id="env-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
                </label>
              </div>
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
