import { useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import StockStatusBadge from "../components/StockStatusBadge";
import {
  fetchBatches,
  fetchConsumptionHistory,
  fetchFacilities,
  fetchIncomingShipments,
  fetchInventory,
} from "../services/api";

export default function InventoryPage() {
  const [facilities, setFacilities] = useState([]);
  const [inventory, setInventory] = useState([]);
  const [facilityFilter, setFacilityFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [searchTerm, setSearchTerm] = useState("");

  const [selectedItem, setSelectedItem] = useState(null);
  const [itemBatches, setItemBatches] = useState([]);
  const [itemShipments, setItemShipments] = useState([]);
  const [itemConsumption, setItemConsumption] = useState({ summary: null, records: [] });
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchFacilities()
      .then(setFacilities)
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    async function loadInventory() {
      setLoading(true);
      setError("");
      try {
        const rows = await fetchInventory({
          facility_id: facilityFilter || undefined,
          category: categoryFilter || undefined,
          stock_status: statusFilter || undefined,
          search: searchTerm.trim() || undefined,
        });
        if (!active) return;
        setInventory(rows);
        if (rows.length > 0) {
          setSelectedItem((prev) =>
            prev && rows.some((r) => r.id === prev.id) ? prev : rows[0]
          );
        } else {
          setSelectedItem(null);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load inventory");
      } finally {
        if (active) setLoading(false);
      }
    }
    loadInventory();
    return () => {
      active = false;
    };
  }, [facilityFilter, categoryFilter, statusFilter, searchTerm]);

  useEffect(() => {
    if (!selectedItem) return;
    let active = true;
    async function loadDetails() {
      setDetailLoading(true);
      try {
        const [batches, shipments, consumption] = await Promise.all([
          fetchBatches({
            facility_id: selectedItem.facility_id,
            medicine_id: selectedItem.medicine_id,
          }),
          fetchIncomingShipments({
            facility_id: selectedItem.facility_id,
            medicine_id: selectedItem.medicine_id,
          }),
          fetchConsumptionHistory({
            facility_id: selectedItem.facility_id,
            medicine_id: selectedItem.medicine_id,
            days: 90,
          }),
        ]);
        if (!active) return;
        setItemBatches(batches);
        setItemShipments(shipments);
        setItemConsumption(consumption);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load item details");
      } finally {
        if (active) setDetailLoading(false);
      }
    }
    loadDetails();
    return () => {
      active = false;
    };
  }, [selectedItem]);

  const categories = useMemo(() => {
    const unique = new Set(inventory.map((item) => item.medicine_category));
    return Array.from(unique).sort();
  }, [inventory]);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="grid gap-3 md:grid-cols-4">
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search medicine, SKU, or facility..."
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-brand-500 focus:outline-none"
          />

          <select
            value={facilityFilter}
            onChange={(e) => setFacilityFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Facilities</option>
            {facilities.map((fac) => (
              <option key={fac.id} value={fac.id}>
                {fac.code} — {fac.name}
              </option>
            ))}
          </select>

          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Stock Statuses</option>
            <option value="critical">Critical</option>
            <option value="low">Low Stock</option>
            <option value="healthy">Healthy</option>
            <option value="surplus">Surplus</option>
          </select>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-5">
        <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 xl:col-span-3">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">
              Facility Inventory Records ({inventory.length})
            </h2>
            <span className="text-xs text-slate-400">Select a row to inspect batches &amp; usage</span>
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Loading inventory from API...
            </div>
          ) : inventory.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-400">
              No inventory records match the selected filters.
            </div>
          ) : (
            <div className="max-h-[560px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2.5 pr-3">Facility</th>
                    <th className="py-2.5 pr-3">Medicine</th>
                    <th className="py-2.5 pr-3 text-right">On Hand</th>
                    <th className="py-2.5 pr-3 text-right">Safety / Min</th>
                    <th className="py-2.5 pr-3 text-right">Near Exp</th>
                    <th className="py-2.5 pr-3 text-right">Incoming</th>
                    <th className="py-2.5 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {inventory.map((row) => {
                    const isSelected = selectedItem?.id === row.id;
                    return (
                      <tr
                        key={row.id}
                        onClick={() => setSelectedItem(row)}
                        className={`cursor-pointer transition ${
                          isSelected ? "bg-brand-500/10" : "hover:bg-slate-800/40"
                        }`}
                      >
                        <td className="py-2.5 pr-3 font-mono text-xs font-semibold text-brand-100">
                          {row.facility_code}
                        </td>
                        <td className="py-2.5 pr-3">
                          <p className="font-medium text-white">{row.medicine_name}</p>
                          <p className="text-xs text-slate-400">
                            {row.medicine_sku} · {row.medicine_category}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-semibold text-white">
                          {row.quantity_on_hand} {row.medicine_unit}
                        </td>
                        <td className="py-2.5 pr-3 text-right text-xs text-slate-400">
                          {row.safety_stock} / {row.minimum_stock}
                        </td>
                        <td className="py-2.5 pr-3 text-right text-xs text-amber-300">
                          {row.near_expiry_quantity > 0 ? row.near_expiry_quantity : "—"}
                        </td>
                        <td className="py-2.5 pr-3 text-right text-xs text-cyan-300">
                          {row.incoming_quantity > 0 ? `+${row.incoming_quantity}` : "—"}
                        </td>
                        <td className="py-2.5 text-right">
                          <StockStatusBadge status={row.stock_status} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="space-y-5 xl:col-span-2">
          {selectedItem ? (
            <>
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-mono text-xs text-brand-500">
                      {selectedItem.facility_code} · {selectedItem.medicine_sku}
                    </p>
                    <h3 className="mt-1 text-base font-semibold text-white">
                      {selectedItem.medicine_name}
                    </h3>
                    <p className="text-xs text-slate-400">{selectedItem.facility_name}</p>
                  </div>
                  <StockStatusBadge status={selectedItem.stock_status} />
                </div>

                <div className="mt-4 grid grid-cols-3 gap-2 text-xs">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">On Hand</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {selectedItem.quantity_on_hand} {selectedItem.medicine_unit}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Reorder Point</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {selectedItem.reorder_point}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Max Capacity</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {selectedItem.max_capacity}
                    </p>
                  </div>
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <h4 className="text-sm font-semibold text-white">
                  Batches ({itemBatches.length})
                </h4>
                <div className="mt-3 space-y-2">
                  {detailLoading ? (
                    <p className="text-xs text-slate-400">Loading batches...</p>
                  ) : (
                    itemBatches.map((batch) => (
                      <div
                        key={batch.id}
                        className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                      >
                        <div>
                          <p className="font-mono font-medium text-white">{batch.batch_number}</p>
                          <p className="text-slate-400">
                            Exp: {batch.expiry_date} ({batch.days_until_expiry}d)
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="font-semibold text-white">
                            {batch.quantity} {batch.medicine_unit}
                          </p>
                          <div className="mt-1">
                            <StockStatusBadge status={batch.status} />
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <h4 className="text-sm font-semibold text-white">
                  Incoming Shipments ({itemShipments.length})
                </h4>
                <div className="mt-3 space-y-2">
                  {itemShipments.length === 0 ? (
                    <p className="text-xs text-slate-400">No incoming shipments for this SKU.</p>
                  ) : (
                    itemShipments.map((s) => (
                      <div
                        key={s.id}
                        className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                      >
                        <div>
                          <p className="font-mono font-medium text-white">
                            {s.purchase_order_number}
                          </p>
                          <p className="text-slate-400">ETA: {s.expected_delivery_date}</p>
                        </div>
                        <div className="text-right">
                          <p className="font-semibold text-white">
                            +{s.quantity} {selectedItem.medicine_unit}
                          </p>
                          <div className="mt-1">
                            <StockStatusBadge status={s.status} />
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h4 className="text-sm font-semibold text-white">90-Day Consumption</h4>
                  {itemConsumption.summary && (
                    <span className="text-xs text-slate-400">
                      Avg {itemConsumption.summary.average_daily}/day
                    </span>
                  )}
                </div>
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={itemConsumption.records}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis
                        dataKey="date"
                        stroke="#94a3b8"
                        fontSize={10}
                        tickFormatter={(val) => val.slice(5)}
                        minTickGap={20}
                      />
                      <YAxis stroke="#94a3b8" fontSize={10} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0f172a",
                          borderColor: "#334155",
                          borderRadius: "0.5rem",
                          color: "#f8fafc",
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="quantity_consumed"
                        name="Consumed"
                        stroke="#06b6d4"
                        strokeWidth={2}
                        fill="#06b6d4"
                        fillOpacity={0.2}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
              Select an inventory record to view batch, shipment, and consumption details.
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
