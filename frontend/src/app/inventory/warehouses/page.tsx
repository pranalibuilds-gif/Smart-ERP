"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuthCompany } from "@/context/AuthCompanyContext";
import { useCompanyRole } from "@/hooks/useCompanyRole";
import {
  api,
  createStockTransfer,
  createWarehouse,
  listWarehouses,
  updateWarehouse,
} from "@/lib/api";
import { todayForCompany } from "@/lib/format";
import type { StockItem, StockTransferInput, Warehouse } from "@/lib/types";

const initialTransfer: StockTransferInput = {
  transfer_date: "",
  item_id: "",
  quantity: "",
  source_warehouse_id: "",
  destination_warehouse_id: "",
};

export default function WarehousesPage() {
  const { activeCompany } = useAuthCompany();
  const { role, loading: roleLoading } = useCompanyRole();
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [items, setItems] = useState<StockItem[]>([]);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [transfer, setTransfer] = useState<StockTransferInput>(() => ({
    ...initialTransfer,
    transfer_date: todayForCompany(activeCompany?.fy_start, activeCompany?.fy_end),
  }));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const canWrite = role === "OWNER" || role === "ACCOUNTANT";

  const load = useCallback(async () => {
    setError("");
    try {
      const [warehouseRows, itemRows] = await Promise.all([
        listWarehouses(),
        api<StockItem[]>("/masters/items"),
      ]);
      setWarehouses(warehouseRows);
      setItems(itemRows.filter((item) => item.is_active));
      setTransfer((current) => ({
        ...current,
        source_warehouse_id:
          current.source_warehouse_id ||
          warehouseRows.find((warehouse) => warehouse.is_default)?.id ||
          "",
        destination_warehouse_id:
          current.destination_warehouse_id ||
          warehouseRows.find((warehouse) => !warehouse.is_default && warehouse.is_active)?.id ||
          "",
        item_id: current.item_id || itemRows[0]?.id || "",
      }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load warehouses.");
    }
  }, []);

  useEffect(() => {
    let active = true;
    void Promise.all([listWarehouses(), api<StockItem[]>("/masters/items")])
      .then(([warehouseRows, itemRows]) => {
        if (!active) return;
        setWarehouses(warehouseRows);
        setItems(itemRows.filter((item) => item.is_active));
        setTransfer((current) => ({
          ...current,
          source_warehouse_id:
            current.source_warehouse_id ||
            warehouseRows.find((warehouse) => warehouse.is_default)?.id ||
            "",
          destination_warehouse_id:
            current.destination_warehouse_id ||
            warehouseRows.find((warehouse) => !warehouse.is_default && warehouse.is_active)?.id ||
            "",
          item_id: current.item_id || itemRows[0]?.id || "",
        }));
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load warehouses.");
      });
    return () => {
      active = false;
    };
  }, []);

  async function submitWarehouse(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await createWarehouse({ name, code });
      setName("");
      setCode("");
      setNotice("Warehouse created.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create warehouse.");
    } finally {
      setBusy(false);
    }
  }

  async function makeDefault(warehouse: Warehouse) {
    setError("");
    try {
      await updateWarehouse(warehouse.id, { is_default: true });
      setNotice(`${warehouse.name} is now the default warehouse.`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update warehouse.");
    }
  }

  async function submitTransfer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await createStockTransfer(transfer);
      setNotice(`Transfer ${result.voucher_number} posted. Inventory value moved: ${result.total_value}.`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not transfer stock.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page-stack">
      <div className="page-heading"><div><p className="eyebrow">INVENTORY CONTROL</p><h1>Warehouses & stock transfers</h1><p className="muted">Move FIFO inventory between locations without accounting entries or P&amp;L impact.</p></div></div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">LOCATIONS</p><h2>Company warehouses</h2></div></div>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Name</th><th>Code</th><th>Status</th><th>Stock summary</th>{canWrite && <th />}</tr></thead>
          <tbody>{warehouses.map((warehouse) => <tr key={warehouse.id}>
            <td><strong>{warehouse.name}</strong>{warehouse.is_default && <span className="tag default-tag">Default</span>}</td>
            <td className="mono">{warehouse.code}</td>
            <td><span className={`status-badge ${warehouse.is_active ? "success-badge" : "muted-badge"}`}>{warehouse.is_active ? "Active" : "Inactive"}</span></td>
            <td><Link className="table-link" href={`/reports/stock-summary?warehouse_id=${encodeURIComponent(warehouse.id)}`}>View stock →</Link></td>
            {canWrite && <td>{!warehouse.is_default && warehouse.is_active && <button className="text-button" onClick={() => void makeDefault(warehouse)} type="button">Make default</button>}</td>}
          </tr>)}</tbody>
        </table></div>
        {canWrite && (
          <form className="form-row warehouse-create-form" data-hotkey-form onSubmit={(event) => void submitWarehouse(event)}>
            <label className="field"><span>Warehouse name</span><input onChange={(event) => setName(event.target.value)} required value={name} /></label>
            <label className="field"><span>Code</span><input onChange={(event) => setCode(event.target.value.toUpperCase())} pattern="[A-Za-z0-9][A-Za-z0-9_-]*" required value={code} /></label>
            <button className="button button-primary" disabled={busy || roleLoading} type="submit">Add warehouse</button>
          </form>
        )}
      </section>
      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">FIFO TRANSFER</p><h2>Transfer stock</h2></div><span className="tag">Non-posting to P&amp;L</span></div>
        {canWrite ? (
          <form className="form-grid transfer-form" data-hotkey-form onSubmit={(event) => void submitTransfer(event)}>
            <label className="field"><span>Transfer date</span><input onChange={(event) => setTransfer((old) => ({ ...old, transfer_date: event.target.value }))} required type="date" value={transfer.transfer_date} /></label>
            <label className="field"><span>Item</span><select onChange={(event) => setTransfer((old) => ({ ...old, item_id: event.target.value }))} required value={transfer.item_id}><option value="">Select item</option>{items.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.sku}</option>)}</select></label>
            <label className="field"><span>Quantity</span><input min="0.0001" onChange={(event) => setTransfer((old) => ({ ...old, quantity: event.target.value }))} required step="0.0001" type="number" value={transfer.quantity} /></label>
            <label className="field"><span>From warehouse</span><select onChange={(event) => setTransfer((old) => ({ ...old, source_warehouse_id: event.target.value }))} required value={transfer.source_warehouse_id}><option value="">Select source</option>{warehouses.filter((warehouse) => warehouse.is_active).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select></label>
            <label className="field"><span>To warehouse</span><select onChange={(event) => setTransfer((old) => ({ ...old, destination_warehouse_id: event.target.value }))} required value={transfer.destination_warehouse_id}><option value="">Select destination</option>{warehouses.filter((warehouse) => warehouse.is_active).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select></label>
            <label className="field"><span>Narration</span><input onChange={(event) => setTransfer((old) => ({ ...old, narration: event.target.value }))} value={transfer.narration ?? ""} /></label>
            <button className="button button-primary" disabled={busy || transfer.source_warehouse_id === transfer.destination_warehouse_id} type="submit">{busy ? "Transferring…" : "Post stock transfer"}</button>
          </form>
        ) : <p className="muted">Warehouse transfers require the inventory write permission.</p>}
      </section>
    </div>
  );
}
