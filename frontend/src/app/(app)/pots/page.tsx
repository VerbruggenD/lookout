"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import { ApiError, applyTemplate, createPotAllocation, createVirtualAccount, deleteVirtualAccount, fetchAccounts, fetchForecastItems, fetchPotAllocations, fetchVirtualAccountBalance, fetchVirtualAccounts, previewTemplate, updateVirtualAccount, type Account, type ForecastItem, type PotAllocation, type TemplatePreview, type VirtualAccount, type VirtualAccountKind } from "@/lib/api";
import { formatCents, parseEuroToCents } from "@/lib/money";

function today() { return new Date().toISOString().slice(0, 10); }
function Pots() {
  const [accounts, setAccounts] = useState<Account[]>([]); const [pots, setPots] = useState<VirtualAccount[]>([]); const [ledger, setLedger] = useState<PotAllocation[]>([]); const [balances, setBalances] = useState<Record<number, number | null>>({});
  const [loading, setLoading] = useState(true); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const [name, setName] = useState(""); const [backing, setBacking] = useState(""); const [kind, setKind] = useState<VirtualAccountKind>("savings"); const [editing, setEditing] = useState<number|null>(null);
  const [amount, setAmount] = useState(""); const [date, setDate] = useState(today()); const [note, setNote] = useState(""); const [action, setAction] = useState<"allocate"|"release">("allocate");
  const [templateType, setTemplateType] = useState<"holiday_trip"|"home_cost">("home_cost");
  const [templateName, setTemplateName] = useState("House");
  const [templateTarget, setTemplateTarget] = useState("");
  const [templateDeadline, setTemplateDeadline] = useState("");
  const [templateCadence, setTemplateCadence] = useState("monthly");
  const [templateInterval, setTemplateInterval] = useState("1");
  const [templateMilestones, setTemplateMilestones] = useState("12");
  const [templateMonthlySavings, setTemplateMonthlySavings] = useState("");
  const [templatePayday, setTemplatePayday] = useState(today());
  const [templateExpenses, setTemplateExpenses] = useState<Array<{description:string;amount:string;date:string}>>([]);
  const [templateSourceId, setTemplateSourceId] = useState("");
  const [incomeItems, setIncomeItems] = useState<ForecastItem[]>([]);
  const [templatePreview, setTemplatePreview] = useState<TemplatePreview|null>(null);
  const refresh = useCallback(async () => { const [a,p,l,incomes] = await Promise.all([fetchAccounts(),fetchVirtualAccounts(),fetchPotAllocations(),fetchForecastItems({kind:"income"})]); setAccounts(a); setPots(p); setLedger(l); setIncomeItems(incomes); const bs = await Promise.all(p.map(async x => { try { return [x.id,(await fetchVirtualAccountBalance(x.id)).balance_cents] as const; } catch { return [x.id,null] as const; } })); setBalances(Object.fromEntries(bs)); }, []);
  useEffect(() => { let active=true; Promise.resolve().then(()=>refresh()).catch(e=>{if(active)setError(e instanceof Error?e.message:"Could not load pots")}).finally(()=>{if(active)setLoading(false)}); return ()=>{active=false}; },[refresh]);
  async function run(fn:()=>Promise<unknown>): Promise<boolean> { setBusy(true);setError("");try{await fn();await refresh();return true}catch(e){setError(e instanceof Error?e.message:"Request failed");return false}finally{setBusy(false)} }
  async function save(e:FormEvent){e.preventDefault();if(await run(async()=>{if(editing)await updateVirtualAccount(editing,{name,backing_account_id:Number(backing),kind});else await createVirtualAccount({name,backing_account_id:Number(backing),kind})})){setEditing(null);setName("");setBacking("");setKind("savings")}}
  async function entry(e:FormEvent,potId:number){e.preventDefault();const cents=parseEuroToCents(amount);if(cents===null||cents<=0){setError("Enter a valid positive amount.");return}if(await run(()=>createPotAllocation({virtual_account_id:potId,date,amount_cents:cents,kind:action,note:note||null}))){setAmount("");setNote("")}}
  async function previewStarter(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const accountId = Number(backing);
      if (!accountId) throw new Error("Choose a backing account first.");
      const payload: Record<string, unknown> = { template_type: templateType, backing_account_id: accountId, name: templateName };
      if (templateType === "holiday_trip") {
        payload.target_cents = parseEuroToCents(templateTarget);
        payload.final_deadline = templateDeadline;
        payload.cadence = templateCadence;
        payload.interval = Number(templateInterval);
        payload.number_of_milestones = Number(templateMilestones);
      } else {
        payload.fixed_monthly_savings_cents = parseEuroToCents(templateMonthlySavings);
        payload.payday_date = templatePayday;
        payload.expense_items = templateExpenses.map(expense => ({
          description: expense.description,
          amount_cents: parseEuroToCents(expense.amount),
          date: expense.date,
        }));
        if (templateSourceId) payload.source_forecast_item_id = Number(templateSourceId);
        if (templatePreview?.virtual_account_id) payload.virtual_account_id = templatePreview.virtual_account_id;
      }
      const preview = await previewTemplate(payload);
      setTemplatePreview(preview);
    } catch (requestError) {
      setTemplatePreview(null);
      setError(requestError instanceof Error ? requestError.message : "Could not preview template");
    } finally {
      setBusy(false);
    }
  }
  async function applyStarter() {
    if (!templatePreview) return;
    setBusy(true);
    setError("");
    try {
      const payload: Record<string, unknown> = {
        template_type: templateType,
        backing_account_id: templatePreview.backing_account_id,
        name: templateName,
        replace_confirmed: false,
      };
      if (templatePreview.virtual_account_id) payload.virtual_account_id = templatePreview.virtual_account_id;
      if (templateType === "holiday_trip") {
        payload.target_cents = parseEuroToCents(templateTarget);
        payload.final_deadline = templateDeadline;
        payload.cadence = templateCadence;
        payload.interval = Number(templateInterval);
        payload.number_of_milestones = Number(templateMilestones);
      } else {
        payload.fixed_monthly_savings_cents = parseEuroToCents(templateMonthlySavings);
        payload.payday_date = templatePayday;
        payload.expense_items = templateExpenses.map(expense => ({
          description: expense.description,
          amount_cents: parseEuroToCents(expense.amount),
          date: expense.date,
        }));
        if (templateSourceId) payload.source_forecast_item_id = Number(templateSourceId);
      }
      try {
        await applyTemplate(payload);
      } catch (requestError) {
        if (requestError instanceof ApiError && requestError.code === "replacement_confirmation_required") {
          if (!window.confirm("Existing records generated by this template will be replaced. Replace only generated records and keep unrelated data?")) return;
          payload.replace_confirmed = true;
          await applyTemplate(payload);
        } else {
          throw requestError;
        }
      }
      await refresh();
      setTemplatePreview(null);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not apply template");
    } finally {
      setBusy(false);
    }
  }
  return <section><h1 className="text-2xl font-semibold">Pots</h1><p className="mt-1 text-sm text-slate-600">Virtual account balances and allocation history.</p>{error&&<p role="alert" className="mt-4 rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}{loading?<p className="mt-6">Loading pots…</p>:<>
  <form onSubmit={save} className="mt-6 flex flex-wrap items-end gap-3 rounded-lg border bg-white p-4"><label className="text-sm">Pot name<input required value={name} onChange={e=>setName(e.target.value)} className="mt-1 block rounded border px-3 py-2"/></label><label className="text-sm">Backing account<select required value={backing} onChange={e=>setBacking(e.target.value)} className="mt-1 block rounded border px-3 py-2"><option value="">Choose…</option>{accounts.filter(a=>a.is_active).map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label><label className="text-sm">Kind<select value={kind} onChange={e=>setKind(e.target.value as VirtualAccountKind)} className="mt-1 block rounded border px-3 py-2"><option value="savings">Savings</option><option value="spending">Spending</option></select></label><button disabled={busy} className="rounded bg-slate-900 px-3 py-2 text-white">{editing?"Save pot":"Create pot"}</button></form>
  <form onSubmit={previewStarter} className="mt-6 rounded-lg border bg-white p-4">
    <h2 className="font-semibold">Starter plan template</h2>
    <p className="mt-1 text-sm text-slate-600">Create a useful starter pot and timeline; preview the values before applying.</p>
    <div className="mt-3 flex flex-wrap items-end gap-3">
      <label className="text-sm">Template<select value={templateType} onChange={e=>setTemplateType(e.target.value as "holiday_trip"|"home_cost")} className="mt-1 block rounded border px-3 py-2"><option value="home_cost">Home cost</option><option value="holiday_trip">Holiday / trip</option></select></label>
      <label className="text-sm">Template backing account<select required value={backing} onChange={e=>setBacking(e.target.value)} className="mt-1 block rounded border px-3 py-2"><option value="">Choose…</option>{accounts.filter(a=>a.is_active).map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
      <label className="text-sm">Plan name<input required value={templateName} onChange={e=>setTemplateName(e.target.value)} className="mt-1 block rounded border px-3 py-2"/></label>
      {templateType==="holiday_trip"?<>
        <label className="text-sm">Total target €<input required inputMode="decimal" value={templateTarget} onChange={e=>setTemplateTarget(e.target.value)} className="mt-1 block w-32 rounded border px-3 py-2"/></label>
        <label className="text-sm">Final deadline<input required type="date" value={templateDeadline} onChange={e=>setTemplateDeadline(e.target.value)} className="mt-1 block rounded border px-3 py-2"/></label>
        <label className="text-sm">Cadence<select value={templateCadence} onChange={e=>setTemplateCadence(e.target.value)} className="mt-1 block rounded border px-3 py-2"><option value="monthly">Monthly</option><option value="weekly">Weekly</option><option value="daily">Daily</option></select></label>
        <label className="text-sm">Interval<input required type="number" min="1" value={templateInterval} onChange={e=>setTemplateInterval(e.target.value)} className="mt-1 block w-20 rounded border px-3 py-2"/></label>
        <label className="text-sm">Saving milestones<input required type="number" min="1" value={templateMilestones} onChange={e=>setTemplateMilestones(e.target.value)} className="mt-1 block w-24 rounded border px-3 py-2"/></label>
      </>:<>
        <label className="text-sm">Fixed monthly savings €<input required inputMode="decimal" value={templateMonthlySavings} onChange={e=>setTemplateMonthlySavings(e.target.value)} className="mt-1 block w-40 rounded border px-3 py-2"/></label>
        <label className="text-sm">Payday<input required type="date" value={templatePayday} onChange={e=>setTemplatePayday(e.target.value)} className="mt-1 block rounded border px-3 py-2"/></label>
        <label className="text-sm">Savings source income<select value={templateSourceId} onChange={e=>setTemplateSourceId(e.target.value)} className="mt-1 block rounded border px-3 py-2"><option value="">Choose income…</option>{incomeItems.filter(item=>item.account_id===Number(backing)).map(item=><option key={item.id} value={item.id}>{item.description} (#{item.id})</option>)}</select></label>
        <div className="w-full rounded border border-slate-200 p-3">
          <div className="mb-2 flex items-center justify-between"><strong className="text-sm">Home expenses</strong><button type="button" className="text-sm underline" onClick={()=>setTemplateExpenses(items=>[...items,{description:"",amount:"",date:today()}])}>Add expense</button></div>
          {templateExpenses.map((expense,index)=><div key={index} className="mb-2 flex flex-wrap gap-2">
            <input aria-label={`Expense ${index+1} description`} required placeholder="Description" value={expense.description} onChange={e=>setTemplateExpenses(items=>items.map((item,itemIndex)=>itemIndex===index?{...item,description:e.target.value}:item))} className="rounded border px-2 py-1"/>
            <input aria-label={`Expense ${index+1} amount`} required inputMode="decimal" placeholder="Amount €" value={expense.amount} onChange={e=>setTemplateExpenses(items=>items.map((item,itemIndex)=>itemIndex===index?{...item,amount:e.target.value}:item))} className="w-32 rounded border px-2 py-1"/>
            <input aria-label={`Expense ${index+1} date`} required type="date" value={expense.date} onChange={e=>setTemplateExpenses(items=>items.map((item,itemIndex)=>itemIndex===index?{...item,date:e.target.value}:item))} className="rounded border px-2 py-1"/>
            <button type="button" className="text-sm text-red-700 underline" onClick={()=>setTemplateExpenses(items=>items.filter((_,itemIndex)=>itemIndex!==index))}>Remove</button>
          </div>)}
          {templateExpenses.length===0?<p className="text-xs text-slate-500">No home expenses added.</p>:null}
        </div>
      </>}
      <button disabled={busy} className="rounded border border-slate-900 px-3 py-2">Preview template</button>
    </div>
    {templatePreview?<div className="mt-4 rounded bg-slate-50 p-3 text-sm">
      <div className="flex items-center justify-between"><strong>Preview</strong><button type="button" disabled={busy} onClick={()=>void applyStarter()} className="rounded bg-slate-900 px-3 py-2 text-white">Apply template</button></div>
      {templatePreview.template_key==="holiday_trip"?<>
        <p className="mt-2">{templatePreview.milestones.length} saving milestones</p>
        <ul className="mt-1 list-disc pl-5">{templatePreview.milestones.map((milestone,index)=><li key={index}>{milestone.date}: {milestone.title} — {formatCents(milestone.goal_amount_cents)}</li>)}</ul>
      </>:<>
        <p className="mt-2">{templatePreview.fixed_monthly_savings_cents ? formatCents(templatePreview.fixed_monthly_savings_cents) : "0"} fixed monthly savings; payday virtual pot zero-balance check on {templatePreview.payday_date}</p>
        {templatePreview.forecast_items.length>0?<ul className="mt-1 list-disc pl-5">{templatePreview.forecast_items.map((item,index)=><li key={index}>{item.description}: {formatCents(item.amount_cents)} on {item.start_date}</li>)}</ul>:<p className="mt-1 text-slate-500">No home expenses.</p>}
      </>}
    </div>:null}
  </form>
  {pots.length===0?<p className="mt-6 rounded border bg-white p-6 text-slate-600">No pots yet.</p>:<ul className="mt-6 space-y-4">{pots.map(p=><li key={p.id} className="rounded-lg border bg-white p-4"><div className="flex justify-between"><div><h2 className="font-semibold">{p.name}</h2><p className="text-sm text-slate-500">Backing: {accounts.find(a=>a.id===p.backing_account_id)?.name??"Unknown account"} · {p.kind} · {p.is_active?"Active":"Inactive"}</p></div><strong>{balances[p.id] == null ? "Balance unavailable" : formatCents(balances[p.id] as number)}</strong></div><div className="mt-3 flex gap-3"><button className="text-sm underline" onClick={()=>{setEditing(p.id);setName(p.name);setBacking(String(p.backing_account_id));setKind(p.kind)}}>Edit</button><button disabled={busy} className="text-sm text-red-700 underline" onClick={()=>{if(window.confirm(`Delete pot “${p.name}”? This cannot be undone.`))void run(()=>deleteVirtualAccount(p.id))}}>Delete</button></div><form onSubmit={e=>void entry(e,p.id)} className="mt-4 flex flex-wrap items-end gap-2 border-t pt-3"><select aria-label="Entry type" value={action} onChange={e=>setAction(e.target.value as "allocate"|"release")} className="rounded border p-2"><option value="allocate">Allocate</option><option value="release">Release</option></select><input aria-label="Amount in euros" required inputMode="decimal" placeholder="Amount €" value={amount} onChange={e=>setAmount(e.target.value)} className="w-32 rounded border p-2"/><input aria-label="Entry date" type="date" required value={date} onChange={e=>setDate(e.target.value)} className="rounded border p-2"/><input aria-label="Note" placeholder="Note (optional)" value={note} onChange={e=>setNote(e.target.value)} className="rounded border p-2"/><button disabled={busy} className="rounded bg-slate-800 px-3 py-2 text-white">Save entry</button></form><ul className="mt-3 text-sm">{ledger.filter(x=>x.virtual_account_id===p.id).map(x=><li key={x.id} className="flex justify-between border-t py-2"><span>{x.date} · {x.kind}{x.note?` · ${x.note}`:""}</span><span>{x.kind==="release"?"−":"+"}{formatCents(x.amount_cents)}</span></li>)}</ul></li>)}</ul>}</>}</section>
}
export default function PotsPage(){return <RequireAuth><Pots/></RequireAuth>}
