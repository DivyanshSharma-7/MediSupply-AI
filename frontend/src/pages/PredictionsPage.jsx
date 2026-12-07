import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import StockStatusBadge from "../components/StockStatusBadge";
import {
  fetchFacilities,
  fetchMedicines,
  fetchPredictionDetail,
  fetchPredictions,
  fetchPredictionsSummary,
} from "../services/api";

function TrendChip({ trend, pct }) {
  const styles = {
    rising: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    falling: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
    stable: "bg-slate-800 text-slate-300 border-slate-700",
    no_history: "bg-slate-800 text-slate-400 border-slate-700",
  };
  const arrow = trend === "rising" ? "↑" : trend === "falling" ? "↓" : "→";
  const formattedPct = pct > 0 ? `+${pct}%` : `${pct}%`;

  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium ${
        styles[trend] || styles.stable
      }`}
    >
      {arrow} {trend === "no_history" ? "No Data" : formattedPct}
    </span>
  );
}

export default function PredictionsPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [summary, setSummary] = useState(null);
  const [predictions, setPredictions] = useState([]);

  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [searchTerm, setSearchTerm] = useState("");

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([fetchFacilities(), fetchMedicines()])
      .then(([facs, meds]) => {
        setFacilities(facs);
        setMedicines(meds);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    async function loadPredictions() {
      setLoading(true);
      setError("");
      try {
        const [summaryRes, listRes] = await Promise.all([
          fetchPredictionsSummary({
            facility_id: facilityFilter || undefined,
            medicine_id: medicineFilter || undefined,
          }),
          fetchPredictions({
            facility_id: facilityFilter || undefined,
            medicine_id: medicineFilter || undefined,
            risk: riskFilter || undefined,
            search: searchTerm.trim() || undefined,
          }),
        ]);
        if (!active) return;
        setSummary(summaryRes);
        setPredictions(listRes);
        if (listRes.length > 0) {
          setSelectedId((prev) =>
            prev && listRes.some((item) => item.inventory_id === prev)
              ? prev
              : listRes[0].inventory_id
          );
        } else {
          setSelectedId(null);
          setDetail(null);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load predictions");
      } finally {
        if (active) setLoading(false);
      }
    }
    loadPredictions();
    return () => {
      active = false;
    };
  }, [facilityFilter, medicineFilter, riskFilter, searchTerm]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    setDetailLoading(true);
    fetchPredictionDetail(selectedId)
      .then((data) => {
        if (active) setDetail(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load prediction detail");
        }
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const horizonBars = detail
    ? [
        { horizon: "Now", stock: detail.current_stock },
        { horizon: "7 Days", stock: detail.projected_stock_7d },
        { horizon: "15 Days", stock: detail.projected_stock_15d },
        { horizon: "30 Days", stock: detail.projected_stock_30d },
      ]
    : [];

  return (
    <div className="space-y-6">
      {summary && (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Evaluated SKUs
            </p>
            <p className="mt-2 text-2xl font-bold text-white">{summary.total_evaluated}</p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.thresholds.planning_horizon_days}-day horizon
            </p>
          </div>

          <button
            type="button"
            onClick={() => setRiskFilter(riskFilter === "CRITICAL" ? "" : "CRITICAL")}
            className={`rounded-xl border p-4 text-left transition ${
              riskFilter === "CRITICAL"
                ? "border-rose-500 bg-rose-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-rose-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-rose-300">Critical</p>
            <p className="mt-2 text-2xl font-bold text-rose-200">{summary.critical_count}</p>
            <p className="mt-1 text-xs text-slate-400">Immediate action</p>
          </button>

          <button
            type="button"
            onClick={() => setRiskFilter(riskFilter === "HIGH" ? "" : "HIGH")}
            className={`rounded-xl border p-4 text-left transition ${
              riskFilter === "HIGH"
                ? "border-orange-500 bg-orange-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-orange-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-orange-300">High</p>
            <p className="mt-2 text-2xl font-bold text-orange-200">{summary.high_count}</p>
            <p className="mt-1 text-xs text-slate-400">Below min within horizon</p>
          </button>

          <button
            type="button"
            onClick={() => setRiskFilter(riskFilter === "MEDIUM" ? "" : "MEDIUM")}
            className={`rounded-xl border p-4 text-left transition ${
              riskFilter === "MEDIUM"
                ? "border-amber-500 bg-amber-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-amber-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-amber-300">Medium</p>
            <p className="mt-2 text-2xl font-bold text-amber-200">{summary.medium_count}</p>
            <p className="mt-1 text-xs text-slate-400">Approaching min stock</p>
          </button>

          <button
            type="button"
            onClick={() => setRiskFilter(riskFilter === "SAFE" ? "" : "SAFE")}
            className={`rounded-xl border p-4 text-left transition ${
              riskFilter === "SAFE"
                ? "border-emerald-500 bg-emerald-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-emerald-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-emerald-300">Safe</p>
            <p className="mt-2 text-2xl font-bold text-emerald-200">{summary.safe_count}</p>
            <p className="mt-1 text-xs text-slate-400">Sufficient coverage</p>
          </button>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Stockout ≤ 7d / 30d
            </p>
            <p className="mt-2 text-2xl font-bold text-white">
              {summary.stockout_within_7d_count}{" "}
              <span className="text-base font-normal text-slate-400">
                / {summary.stockout_within_30d_count}
              </span>
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.total_excluded_unusable_units > 0
                ? `${summary.total_excluded_unusable_units} expired excluded`
                : "All batches valid"}
            </p>
          </div>
        </section>
      )}

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="grid gap-3 md:grid-cols-4">
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search facility, medicine, SKU..."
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
            value={medicineFilter}
            onChange={(e) => setMedicineFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Medicines</option>
            {medicines.map((med) => (
              <option key={med.id} value={med.id}>
                {med.sku} — {med.name}
              </option>
            ))}
          </select>

          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Risk Categories</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="SAFE">SAFE</option>
          </select>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-12">
        <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 xl:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-white">
                Stockout Risk Forecast ({predictions.length})
              </h2>
              <p className="text-xs text-slate-400">
                Sorted by risk severity and earliest projected depletion date
              </p>
            </div>
            {summary && (
              <span className="font-mono text-xs text-slate-400">
                WMA {summary.thresholds.weight_7d}/{summary.thresholds.weight_30d}/
                {summary.thresholds.weight_90d}
              </span>
            )}
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Running stockout intelligence engine...
            </div>
          ) : predictions.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-400">
              No predictions match the active filters.
            </div>
          ) : (
            <div className="max-h-[680px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2.5 pr-3">Facility / Medicine</th>
                    <th className="py-2.5 pr-3 text-right">Usable</th>
                    <th className="py-2.5 pr-3 text-right">Forecast/Day</th>
                    <th className="py-2.5 pr-3 text-right">Runway</th>
                    <th className="py-2.5 pr-3">Stockout Date</th>
                    <th className="py-2.5 pr-3">Next Shipment</th>
                    <th className="py-2.5 text-right">Risk</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {predictions.map((item) => {
                    const isSelected = selectedId === item.inventory_id;
                    return (
                      <tr
                        key={item.inventory_id}
                        onClick={() => setSelectedId(item.inventory_id)}
                        className={`cursor-pointer transition ${
                          isSelected ? "bg-brand-500/10" : "hover:bg-slate-800/40"
                        }`}
                      >
                        <td className="py-3 pr-3">
                          <div className="flex items-center gap-2">
                            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-brand-100">
                              {item.facility_code}
                            </span>
                            <span className="font-medium text-white">{item.medicine_name}</span>
                          </div>
                          <p className="mt-0.5 text-xs text-slate-400">
                            {item.medicine_sku} · Safety {item.safety_stock} · Min{" "}
                            {item.minimum_stock}
                          </p>
                        </td>
                        <td className="py-3 pr-3 text-right font-semibold text-white">
                          {item.current_stock} {item.medicine_unit}
                        </td>
                        <td className="py-3 pr-3 text-right">
                          <p className="font-medium text-white">{item.forecast_daily_demand}</p>
                          <div className="mt-0.5">
                            <TrendChip trend={item.demand_trend} pct={item.demand_trend_pct} />
                          </div>
                        </td>
                        <td className="py-3 pr-3 text-right font-mono text-xs text-slate-200">
                          {item.days_of_stock_remaining !== null
                            ? `${item.days_of_stock_remaining}d`
                            : "∞"}
                        </td>
                        <td className="py-3 pr-3 font-mono text-xs">
                          {item.projected_stockout_date ? (
                            <span
                              className={
                                item.projected_days_until_stockout <= 15
                                  ? "font-semibold text-rose-300"
                                  : "text-amber-200"
                              }
                            >
                              {item.projected_stockout_date}
                            </span>
                          ) : (
                            <span className="text-slate-500">None</span>
                          )}
                        </td>
                        <td className="py-3 pr-3 text-xs">
                          {item.next_shipment ? (
                            <div>
                              <span className="font-medium text-cyan-300">
                                +{item.next_shipment.quantity}
                              </span>{" "}
                              <span className="text-slate-400">
                                ({item.next_shipment.expected_delivery_date})
                              </span>
                            </div>
                          ) : (
                            <span className="text-slate-500">—</span>
                          )}
                        </td>
                        <td className="py-3 text-right">
                          <StockStatusBadge status={item.risk_category} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="space-y-5 xl:col-span-5">
          {detailLoading && !detail ? (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
              Loading prediction inspector...
            </div>
          ) : detail ? (
            <>
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-mono text-xs text-brand-500">
                      {detail.facility_code} · {detail.medicine_sku}
                    </p>
                    <h3 className="mt-1 text-lg font-semibold text-white">
                      {detail.medicine_name}
                    </h3>
                    <p className="text-xs text-slate-400">{detail.facility_name}</p>
                  </div>
                  <StockStatusBadge status={detail.risk_category} />
                </div>

                <p className="mt-4 rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs leading-relaxed text-slate-200">
                  {detail.explanation}
                </p>

                <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Usable Stock</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {detail.current_stock} {detail.medicine_unit}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">7d / 30d / 90d</p>
                    <p className="mt-0.5 font-semibold text-cyan-200">
                      {detail.avg_7d_consumption} / {detail.avg_30d_consumption} /{" "}
                      {detail.avg_90d_consumption}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Forecast WMA</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {detail.forecast_daily_demand}/day
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Est. Stockout</p>
                    <p className="mt-0.5 font-semibold text-rose-300">
                      {detail.projected_stockout_date || "Beyond 365d"}
                    </p>
                  </div>
                </div>

                {detail.incoming_shipments.length > 0 && (
                  <div className="mt-4 space-y-1.5">
                    <p className="text-xs font-medium text-slate-400">Scheduled Shipments</p>
                    {detail.incoming_shipments.map((s) => (
                      <div
                        key={s.id}
                        className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                      >
                        <div>
                          <span className="font-mono font-semibold text-white">
                            {s.purchase_order_number}
                          </span>{" "}
                          <span className="text-slate-400">
                            · ETA {s.expected_delivery_date} (
                            {s.is_overdue ? "overdue" : `in ${s.days_until_arrival}d`})
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-cyan-300">
                            +{s.quantity} {detail.medicine_unit}
                          </span>
                          <StockStatusBadge status={s.status} />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="mb-3 flex items-center justify-between">
                  <div>
                    <h4 className="text-sm font-semibold text-white">
                      30-Day Inventory Projection
                    </h4>
                    <p className="text-xs text-slate-400">
                      Shipments credited strictly on expected arrival date
                    </p>
                  </div>
                  <div className="flex gap-2 font-mono text-[11px] text-slate-300">
                    <span>7d: {detail.projected_stock_7d}</span>
                    <span>15d: {detail.projected_stock_15d}</span>
                    <span>30d: {detail.projected_stock_30d}</span>
                  </div>
                </div>

                <div className="h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={detail.projection_timeline}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis
                        dataKey="date"
                        stroke="#94a3b8"
                        fontSize={10}
                        tickFormatter={(val) => val.slice(5)}
                        minTickGap={16}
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
                      <ReferenceLine
                        y={detail.minimum_stock}
                        stroke="#f59e0b"
                        strokeDasharray="4 4"
                      />
                      <ReferenceLine
                        y={detail.safety_stock}
                        stroke="#f43f5e"
                        strokeDasharray="4 4"
                      />
                      <Bar
                        dataKey="incoming_shipment_qty"
                        name="Incoming Delivery"
                        fill="#22d3ee"
                        opacity={0.45}
                      />
                      <Line
                        type="monotone"
                        dataKey="projected_stock"
                        name="Projected Stock"
                        stroke="#06b6d4"
                        strokeWidth={2.5}
                        dot={false}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>

                <div className="mt-4 grid grid-cols-4 gap-2">
                  {horizonBars.map((point) => (
                    <div
                      key={point.horizon}
                      className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-center"
                    >
                      <p className="text-[11px] text-slate-400">{point.horizon}</p>
                      <p className="mt-0.5 text-sm font-semibold text-white">{point.stock}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h4 className="text-sm font-semibold text-white">90-Day Consumption History</h4>
                  <span className="text-xs text-slate-400">
                    {detail.history_days_count} active days recorded
                  </span>
                </div>
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={detail.consumption_history_90d}>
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
                        name="Daily Consumed"
                        stroke="#a855f7"
                        strokeWidth={2}
                        fill="#a855f7"
                        fillOpacity={0.2}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
              Select a prediction row to inspect charts and forecast details.
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
