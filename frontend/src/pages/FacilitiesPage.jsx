import { useEffect, useState } from "react";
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
  fetchMedicines,
} from "../services/api";

export default function FacilitiesPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [selectedFacilityId, setSelectedFacilityId] = useState(null);
  const [selectedMedicineId, setSelectedMedicineId] = useState("");
  const [facilityInventory, setFacilityInventory] = useState([]);
  const [facilityBatches, setFacilityBatches] = useState([]);
  const [facilityShipments, setFacilityShipments] = useState([]);
  const [consumptionData, setConsumptionData] = useState({ summary: null, records: [] });
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function loadInitial() {
      setLoading(true);
      setError("");
      try {
        const [facList, medList] = await Promise.all([fetchFacilities(), fetchMedicines()]);
        if (!active) return;
        setFacilities(facList);
        setMedicines(medList);
        if (facList.length > 0) {
          setSelectedFacilityId(facList[0].id);
        }
        if (medList.length > 0) {
          setSelectedMedicineId(String(medList[0].id));
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load facilities");
      } finally {
        if (active) setLoading(false);
      }
    }
    loadInitial();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedFacilityId) return;
    let active = true;

    async function loadFacilityDetails() {
      setDetailLoading(true);
      try {
        const [invRows, batchRows, shipmentRows, consumption] = await Promise.all([
          fetchInventory({ facility_id: selectedFacilityId }),
          fetchBatches({ facility_id: selectedFacilityId, expiring_within_days: 45 }),
          fetchIncomingShipments({ facility_id: selectedFacilityId }),
          selectedMedicineId
            ? fetchConsumptionHistory({
                facility_id: selectedFacilityId,
                medicine_id: selectedMedicineId,
                days: 90,
              })
            : Promise.resolve({ summary: null, records: [] }),
        ]);
        if (!active) return;
        setFacilityInventory(invRows);
        setFacilityBatches(batchRows);
        setFacilityShipments(shipmentRows);
        setConsumptionData(consumption);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load facility details");
      } finally {
        if (active) setDetailLoading(false);
      }
    }

    loadFacilityDetails();
    return () => {
      active = false;
    };
  }, [selectedFacilityId, selectedMedicineId]);

  const selectedFacility = facilities.find((f) => f.id === selectedFacilityId) || null;

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
        Loading healthcare facilities from database...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {facilities.map((facility) => {
          const isSelected = facility.id === selectedFacilityId;
          return (
            <button
              key={facility.id}
              type="button"
              onClick={() => setSelectedFacilityId(facility.id)}
              className={`rounded-xl border p-5 text-left transition ${
                isSelected
                  ? "border-brand-500 bg-slate-900 shadow-lg shadow-cyan-950/30"
                  : "border-slate-800 bg-slate-900/70 hover:border-slate-700"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs font-semibold text-brand-500">
                  {facility.code}
                </span>
                <span className="text-xs text-slate-400">{facility.bed_capacity} beds</span>
              </div>
              <h2 className="mt-3 text-base font-semibold text-white">{facility.name}</h2>
              <p className="mt-0.5 text-xs text-slate-400">
                {facility.facility_type} · {facility.city}
              </p>

              <div className="mt-4 grid grid-cols-2 gap-2 border-t border-slate-800 pt-3 text-xs">
                <div>
                  <p className="text-slate-400">Total Units</p>
                  <p className="font-semibold text-white">
                    {facility.total_units.toLocaleString()}
                  </p>
                </div>
                <div>
                  <p className="text-slate-400">Tracked SKUs</p>
                  <p className="font-semibold text-white">{facility.total_skus}</p>
                </div>
                <div>
                  <p className="text-slate-400">Critical / Low</p>
                  <p className="font-semibold text-rose-300">
                    {facility.critical_stock_count} / {facility.low_stock_count}
                  </p>
                </div>
                <div>
                  <p className="text-slate-400">Near Expiry</p>
                  <p className="font-semibold text-amber-300">
                    {facility.near_expiry_batches_count} batches
                  </p>
                </div>
              </div>
            </button>
          );
        })}
      </section>

      {selectedFacility && (
        <section className="space-y-6">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-brand-500">
                  90-Day Daily Consumption Pattern · {selectedFacility.code}
                </p>
                <h3 className="mt-1 text-lg font-semibold text-white">
                  {selectedFacility.name}
                </h3>
              </div>
              <div className="flex items-center gap-3">
                <label className="text-xs text-slate-400" htmlFor="facility-med-select">
                  Medicine:
                </label>
                <select
                  id="facility-med-select"
                  value={selectedMedicineId}
                  onChange={(e) => setSelectedMedicineId(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
                >
                  {medicines.map((med) => (
                    <option key={med.id} value={med.id}>
                      {med.sku} — {med.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {consumptionData.summary && (
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                  <p className="text-xs text-slate-400">90-Day Total</p>
                  <p className="mt-1 text-base font-semibold text-white">
                    {consumptionData.summary.total_consumed.toLocaleString()}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                  <p className="text-xs text-slate-400">Daily Average</p>
                  <p className="mt-1 text-base font-semibold text-brand-100">
                    {consumptionData.summary.average_daily}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                  <p className="text-xs text-slate-400">Min Daily</p>
                  <p className="mt-1 text-base font-semibold text-white">
                    {consumptionData.summary.min_daily}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                  <p className="text-xs text-slate-400">Max Daily</p>
                  <p className="mt-1 text-base font-semibold text-white">
                    {consumptionData.summary.max_daily}
                  </p>
                </div>
              </div>
            )}

            <div className="mt-5 h-64 w-full">
              {detailLoading ? (
                <div className="flex h-full items-center justify-center text-sm text-slate-400">
                  Loading consumption series...
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={consumptionData.records}>
                    <defs>
                      <linearGradient id="facilityConsumptionFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#06b6d4" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis
                      dataKey="date"
                      stroke="#94a3b8"
                      fontSize={11}
                      tickFormatter={(val) => val.slice(5)}
                      minTickGap={24}
                    />
                    <YAxis stroke="#94a3b8" fontSize={11} />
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
                      name="Units Consumed"
                      stroke="#06b6d4"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#facilityConsumptionFill)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
              <h3 className="text-base font-semibold text-white">
                Incoming Shipments ({facilityShipments.length})
              </h3>
              <p className="mt-0.5 text-xs text-slate-400">
                Scheduled and in-transit supplier orders for {selectedFacility.code}
              </p>
              <div className="mt-4 space-y-2.5">
                {facilityShipments.length === 0 ? (
                  <p className="text-sm text-slate-400">No incoming shipments recorded.</p>
                ) : (
                  facilityShipments.map((shipment) => (
                    <div
                      key={shipment.id}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-3 text-sm"
                    >
                      <div>
                        <p className="font-medium text-white">{shipment.medicine_name}</p>
                        <p className="text-xs text-slate-400">
                          {shipment.purchase_order_number} · {shipment.supplier_name} · ETA{" "}
                          {shipment.expected_delivery_date}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="font-semibold text-white">
                          +{shipment.quantity} {shipment.medicine_unit}
                        </p>
                        <div className="mt-1">
                          <StockStatusBadge status={shipment.status} />
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
              <h3 className="text-base font-semibold text-white">
                Batches Expiring Within 45 Days ({facilityBatches.length})
              </h3>
              <p className="mt-0.5 text-xs text-slate-400">
                Lot-level visibility for {selectedFacility.code}
              </p>
              <div className="mt-4 space-y-2.5">
                {facilityBatches.length === 0 ? (
                  <p className="text-sm text-slate-400">
                    No batches expiring within the next 45 days.
                  </p>
                ) : (
                  facilityBatches.map((batch) => (
                    <div
                      key={batch.id}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-3 text-sm"
                    >
                      <div>
                        <p className="font-medium text-white">{batch.medicine_name}</p>
                        <p className="font-mono text-xs text-slate-400">
                          {batch.batch_number} · Exp {batch.expiry_date} ({batch.days_until_expiry}d)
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
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
            <h3 className="text-base font-semibold text-white">
              Facility Stock Posture ({facilityInventory.length} SKUs)
            </h3>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2.5 pr-4">Medicine</th>
                    <th className="py-2.5 pr-4">Category</th>
                    <th className="py-2.5 pr-4 text-right">On Hand</th>
                    <th className="py-2.5 pr-4 text-right">Safety</th>
                    <th className="py-2.5 pr-4 text-right">Minimum</th>
                    <th className="py-2.5 pr-4 text-right">Near Expiry</th>
                    <th className="py-2.5 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {facilityInventory.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-800/30">
                      <td className="py-2.5 pr-4">
                        <span className="font-medium text-white">{item.medicine_name}</span>
                        <span className="ml-2 font-mono text-xs text-slate-500">
                          {item.medicine_sku}
                        </span>
                      </td>
                      <td className="py-2.5 pr-4 text-slate-300">{item.medicine_category}</td>
                      <td className="py-2.5 pr-4 text-right font-semibold text-white">
                        {item.quantity_on_hand} {item.medicine_unit}
                      </td>
                      <td className="py-2.5 pr-4 text-right text-slate-400">{item.safety_stock}</td>
                      <td className="py-2.5 pr-4 text-right text-slate-400">{item.minimum_stock}</td>
                      <td className="py-2.5 pr-4 text-right text-amber-300">
                        {item.near_expiry_quantity > 0 ? item.near_expiry_quantity : "—"}
                      </td>
                      <td className="py-2.5 text-right">
                        <StockStatusBadge status={item.stock_status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
