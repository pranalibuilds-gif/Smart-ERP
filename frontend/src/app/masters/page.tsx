"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { KeyboardForm } from "@/components/KeyboardForm";
import { api } from "@/lib/api";
import { money, quantity } from "@/lib/format";
import type {
  AccountGroup,
  Ledger,
  StockGroup,
  StockItem,
  Unit,
} from "@/lib/types";

type MasterTab = "ledgers" | "items" | "groups" | "units" | "stock-groups";

const tabs: { id: MasterTab; label: string }[] = [
  { id: "ledgers", label: "Ledgers" },
  { id: "items", label: "Stock items" },
  { id: "groups", label: "Account groups" },
  { id: "units", label: "Units" },
  { id: "stock-groups", label: "Stock groups" },
];

export default function MastersPage() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const focusedItemId = searchParams.get("item_id");
  const focusedLedgerId = searchParams.get("ledger_id");
  const [tab, setTab] = useState<MasterTab>(
    focusedItemId ? "items" : "ledgers",
  );
  const [groups, setGroups] = useState<AccountGroup[]>([]);
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [units, setUnits] = useState<Unit[]>([]);
  const [stockGroups, setStockGroups] = useState<StockGroup[]>([]);
  const [items, setItems] = useState<StockItem[]>([]);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const activeTab = focusedItemId
    ? "items"
    : focusedLedgerId
      ? "ledgers"
      : tab;

  const load = useCallback(async () => {
    try {
      const [groupRows, ledgerRows, unitRows, stockGroupRows, itemRows] =
        await Promise.all([
          api<AccountGroup[]>("/masters/groups"),
          api<Ledger[]>("/masters/ledgers"),
          api<Unit[]>("/masters/units"),
          api<StockGroup[]>("/masters/stock-groups"),
          api<StockItem[]>("/masters/items"),
        ]);
      setGroups(groupRows);
      setLedgers(ledgerRows);
      setUnits(unitRows);
      setStockGroups(stockGroupRows);
      setItems(itemRows);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load masters.");
    }
  }, []);

  useEffect(() => {
    void Promise.all([
      api<AccountGroup[]>("/masters/groups"),
      api<Ledger[]>("/masters/ledgers"),
      api<Unit[]>("/masters/units"),
      api<StockGroup[]>("/masters/stock-groups"),
      api<StockItem[]>("/masters/items"),
    ])
      .then(([groupRows, ledgerRows, unitRows, stockGroupRows, itemRows]) => {
        setGroups(groupRows);
        setLedgers(ledgerRows);
        setUnits(unitRows);
        setStockGroups(stockGroupRows);
        setItems(itemRows);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load masters.");
      });
  }, []);

  const filteredLedgers = useMemo(
    () =>
      ledgers.filter((ledger) =>
        (focusedLedgerId ? ledger.id === focusedLedgerId : `${ledger.name} ${ledger.group_name}`
          .toLowerCase()
          .includes(search.toLowerCase())),
      ),
    [focusedLedgerId, ledgers, search],
  );
  const filteredItems = useMemo(
    () =>
      items.filter((item) =>
        focusedItemId
          ? item.id === focusedItemId
          : `${item.name} ${item.sku}`.toLowerCase().includes(search.toLowerCase()),
      ),
    [focusedItemId, items, search],
  );
  async function submit(
    event: React.FormEvent<HTMLFormElement>,
    endpoint: string,
    buildPayload: (form: FormData) => object,
    successText: string,
  ) {
    event.preventDefault();
    const formElement = event.currentTarget;
    setError("");
    setNotice("");
    setBusy(true);
    try {
      await api(endpoint, {
        method: "POST",
        body: JSON.stringify(buildPayload(new FormData(formElement))),
      });
      setNotice(successText);
      formElement.reset();
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save master.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <p className="eyebrow">FOUNDATION</p>
          <h1>Masters</h1>
          <p className="muted">Organize the accounts and inventory behind every voucher.</p>
        </div>
        <span className="count-pill">{ledgers.length} ledgers · {items.length} items</span>
      </div>
      <div className="tabs" role="tablist" aria-label="Master types">
        {tabs.map((item) => (
          <button
            aria-selected={activeTab === item.id}
            className={activeTab === item.id ? "tab active" : "tab"}
            key={item.id}
            onClick={() => {
              setTab(item.id);
              setSearch("");
              setError("");
              setNotice("");
              router.replace("/masters", { scroll: false });
            }}
            role="tab"
            type="button"
          >
            {item.label}
          </button>
        ))}
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {notice && <p className="form-success" role="status">{notice}</p>}

      <div className="master-layout">
        <section className="panel master-table-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR COMPANY</p>
              <h2>{tabs.find((item) => item.id === activeTab)?.label}</h2>
            </div>
            <input
              aria-label="Search masters"
              className="search-input"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search…"
              value={search}
            />
          </div>
          {activeTab === "ledgers" && (
            <div className="table-scroll">
              <table className="data-table">
                <thead><tr><th>Ledger</th><th>Group</th><th>Nature</th><th className="align-right">Opening</th></tr></thead>
                <tbody>
                  {filteredLedgers.map((ledger) => (
                    <tr key={ledger.id}>
                      <td><strong>{ledger.name}</strong></td>
                      <td>{ledger.group_name}</td>
                      <td><span className="tag">{ledger.nature}</span></td>
                      <td className="align-right">{money(ledger.opening_balance)} {ledger.opening_balance_type}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!filteredLedgers.length && <p className="empty-note">No matching ledgers.</p>}
            </div>
          )}
          {activeTab === "items" && (
            <div className="table-scroll">
              <table className="data-table">
                <thead><tr><th>Item</th><th>SKU</th><th>Unit</th><th className="align-right">In stock</th><th className="align-right">Selling price</th></tr></thead>
                <tbody>
                  {filteredItems.map((item) => (
                    <tr key={item.id}>
                      <td><strong>{item.name}</strong></td>
                      <td className="mono">{item.sku}</td>
                      <td>{units.find((unit) => unit.id === item.unit_id)?.symbol ?? "—"}</td>
                      <td className="align-right">{quantity(item.current_stock)}</td>
                      <td className="align-right">{money(item.selling_price)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!filteredItems.length && <p className="empty-note">No matching stock items.</p>}
            </div>
          )}
          {activeTab === "groups" && (
            <div className="simple-list">
              {groups.filter((group) => group.name.toLowerCase().includes(search.toLowerCase())).map((group) => (
                <div className="simple-list-row" key={group.id}>
                  <span><strong>{group.name}</strong><small>{group.parent_id ? "Sub-group" : "Primary group"}</small></span>
                  <span className="tag">{group.nature}</span>
                </div>
              ))}
            </div>
          )}
          {activeTab === "units" && (
            <div className="simple-list">
              {units.filter((unit) => unit.name.toLowerCase().includes(search.toLowerCase())).map((unit) => (
                <div className="simple-list-row" key={unit.id}>
                  <span><strong>{unit.name}</strong><small>Inventory measurement</small></span>
                  <span className="tag">{unit.symbol}</span>
                </div>
              ))}
            </div>
          )}
          {activeTab === "stock-groups" && (
            <div className="simple-list">
              {stockGroups.filter((group) => group.name.toLowerCase().includes(search.toLowerCase())).map((group) => (
                <div className="simple-list-row" key={group.id}>
                  <span><strong>{group.name}</strong><small>Inventory category</small></span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="panel master-form-panel">
          <p className="eyebrow">ADD NEW</p>
          <h2>{formTitle(tab)}</h2>
          {activeTab === "ledgers" && (
            <KeyboardForm className="form-stack" onSubmit={(event) => submit(event, "/masters/ledgers", (form) => ({
              name: form.get("name"),
              group_id: form.get("group_id"),
              opening_balance: form.get("opening_balance") || "0",
              opening_balance_type: form.get("opening_balance_type"),
              gst_or_tax_id: form.get("tax_id") || null,
              state_code: form.get("state_code") || null,
              mobile: form.get("mobile") || null,
              address: form.get("address") || null,
            }), "Ledger created.")}>
              <label className="field"><span>Ledger name</span><input autoFocus name="name" required /></label>
              <label className="field"><span>Account group</span><select name="group_id" required><option value="">Select group</option>{groups.map((group) => <option key={group.id} value={group.id}>{group.name} · {group.nature}</option>)}</select></label>
              <div className="form-row">
                <label className="field"><span>Opening balance</span><input defaultValue="0" min="0" name="opening_balance" step="0.0001" type="number" /></label>
                <label className="field"><span>Balance side</span><select name="opening_balance_type"><option value="DR">Debit</option><option value="CR">Credit</option></select></label>
              </div>
              <label className="field"><span>Tax ID (optional)</span><input name="tax_id" /></label>
              <label className="field"><span>GST state code (optional)</span><input inputMode="numeric" maxLength={2} minLength={2} name="state_code" pattern="[0-9]{2}" placeholder="27" /></label>
              <label className="field"><span>Mobile (optional)</span><input name="mobile" /></label>
              <button className="button button-primary button-wide" disabled={busy}>{busy ? "Saving…" : "Create ledger"}</button>
            </KeyboardForm>
          )}
          {activeTab === "groups" && (
            <KeyboardForm className="form-stack" onSubmit={(event) => submit(event, "/masters/groups", (form) => ({
              name: form.get("name"),
              nature: form.get("nature"),
              parent_id: form.get("parent_id") || null,
            }), "Account group created.")}>
              <label className="field"><span>Group name</span><input autoFocus name="name" required /></label>
              <label className="field"><span>Nature</span><select name="nature"><option value="ASSET">Asset</option><option value="LIABILITY">Liability</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option></select></label>
              <label className="field"><span>Parent group (optional)</span><select name="parent_id"><option value="">Top-level group</option>{groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}</select></label>
              <p className="form-hint">A sub-group must keep the same accounting nature as its parent.</p>
              <button className="button button-primary button-wide" disabled={busy}>{busy ? "Saving…" : "Create account group"}</button>
            </KeyboardForm>
          )}
          {activeTab === "units" && (
            <KeyboardForm className="form-stack" onSubmit={(event) => submit(event, "/masters/units", (form) => ({
              name: form.get("name"),
              symbol: form.get("symbol"),
            }), "Unit created.")}>
              <label className="field"><span>Unit name</span><input autoFocus name="name" placeholder="Piece" required /></label>
              <label className="field"><span>Symbol</span><input name="symbol" placeholder="PCS" required /></label>
              <button className="button button-primary button-wide" disabled={busy}>{busy ? "Saving…" : "Create unit"}</button>
            </KeyboardForm>
          )}
          {activeTab === "stock-groups" && (
            <KeyboardForm className="form-stack" onSubmit={(event) => submit(event, "/masters/stock-groups", (form) => ({
              name: form.get("name"),
            }), "Stock group created.")}>
              <label className="field"><span>Stock group name</span><input autoFocus name="name" required /></label>
              <button className="button button-primary button-wide" disabled={busy}>{busy ? "Saving…" : "Create stock group"}</button>
            </KeyboardForm>
          )}
          {activeTab === "items" && (
            <KeyboardForm className="form-stack" onSubmit={(event) => submit(event, "/masters/items", (form) => ({
              name: form.get("name"),
              sku: form.get("sku"),
              hsn_code: form.get("hsn_code") || null,
              stock_group_id: form.get("stock_group_id") || null,
              unit_id: form.get("unit_id"),
              purchase_price: form.get("purchase_price") || "0",
              selling_price: form.get("selling_price") || "0",
              tax_percent: form.get("tax_percent") || "0",
              reorder_level: form.get("reorder_level") || "0",
              opening_quantity: form.get("opening_quantity") || "0",
              opening_rate: form.get("opening_rate") || "0",
            }), "Stock item created.")}>
              <label className="field"><span>Item name</span><input autoFocus name="name" required /></label>
              <div className="form-row"><label className="field"><span>SKU</span><input name="sku" required /></label><label className="field"><span>HSN code</span><input name="hsn_code" /></label></div>
              <div className="form-row"><label className="field"><span>Unit</span><select name="unit_id" required><option value="">Select unit</option>{units.map((unit) => <option key={unit.id} value={unit.id}>{unit.name} · {unit.symbol}</option>)}</select></label><label className="field"><span>Stock group</span><select name="stock_group_id"><option value="">No group</option>{stockGroups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}</select></label></div>
              <div className="form-row"><label className="field"><span>Purchase price</span><input defaultValue="0" min="0" name="purchase_price" step="0.0001" type="number" /></label><label className="field"><span>Selling price</span><input defaultValue="0" min="0" name="selling_price" step="0.0001" type="number" /></label></div>
              <div className="form-row"><label className="field"><span>Tax %</span><input defaultValue="0" min="0" name="tax_percent" step="0.0001" type="number" /></label><label className="field"><span>Reorder at</span><input defaultValue="0" min="0" name="reorder_level" step="0.0001" type="number" /></label></div>
              <div className="form-row"><label className="field"><span>Opening qty</span><input defaultValue="0" min="0" name="opening_quantity" step="0.0001" type="number" /></label><label className="field"><span>Opening rate</span><input defaultValue="0" min="0" name="opening_rate" step="0.0001" type="number" /></label></div>
              <p className="form-hint">Opening quantity requires a positive rate; it creates the initial FIFO layer.</p>
              <button className="button button-primary button-wide" disabled={busy || units.length === 0}>{busy ? "Saving…" : "Create stock item"}</button>
              {units.length === 0 && <p className="form-hint">Create a unit before adding stock items.</p>}
            </KeyboardForm>
          )}
        </section>
      </div>
    </div>
  );
}

function formTitle(tab: MasterTab): string {
  return {
    ledgers: "Create a ledger",
    items: "Create a stock item",
    groups: "Create an account group",
    units: "Create a unit",
    "stock-groups": "Create a stock group",
  }[tab];
}
