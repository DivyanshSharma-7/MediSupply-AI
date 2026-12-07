import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import StockStatusBadge from "../components/StockStatusBadge";
import {
  fetchExpiryBatchDetail,
  fetchExpiryBatches,
  fetchExpirySummary,
  fetchFacilities,
  fetchMedicines,
} from "../services/api";

const ACTION_LABELS = {
  authorized_disposal: "Authorized Disposal",
  quarantine_review: "QA Quarantine Review",
  propose_redistribution: "Propose Redistribution + FEFO",
  prioritize_fefo_dispensing: "Prioritize FEFO Dispensing",
  monitor_fefo: "Standard FEFO Rotation",
};

export default function ExpiryPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [summary, setSummary] = useState(null);
  const [batches, setBatches] = useState([]);

  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
  const [windowFilter, setWindowFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [searchTerm, setSearchTerm] = useState("");

  const [selectedBatchId, setSelectedBatchId] = useState(null);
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
    async function loadExpiryData() {
      setLoading(true);
      setError("");
      try {
        const [summaryRes, listRes] = await Promise.all([
          fetchExpirySummary({
            facility_id: facilityFilter || undefined,
            medicine_id: medicineFilter || undefined,
          }),
          fetchExpiryBatches({
            facility_id: facilityFilter || undefined,
            medicine_id: medicineFilter || undefined,
            expiry_window: windowFilter || undefined,
            risk: riskFilter || undefined,
            search: searchTerm.trim() || undefined,
          }),
        ]);
        if (!active) return;
        setSummary(summaryRes);
        setBatches(listRes);
        if (listRes.length > 0) {
          setSelectedBatchId((prev) =>
            prev && listRes.some((item) => item.batch_id === prev)
              ? prev
              : listRes[0].batch_id
          );
        } else {
          setSelectedBatchId(null);
          setDetail(null);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load expiry data");
      } finally {
        if (active) setLoading(false);
      }
    }
    loadExpiryData();
    return () => {
      active = false;
    };
  }, [facilityFilter, medicineFilter, windowFilter, riskFilter, searchTerm]);

  useEffect(() => {
    if (!selectedBatchId) return;
    let active = true;
    setDetailLoading(true);
    fetchExpiryBatchDetail(selectedBatchId)
      .then((data) => {
        if (active) setDetail(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load batch detail");
        }
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedBatchId]);

  const wastageChartData =
    summary?.top_wastage_batches.map((b) => ({
      name: `${b.facility_code} ${b.batch_number.split("-").slice(-1)[0]}`,
      consumed: b.estimated_consumed_before_expiry,
      wastage: b.potential_wastage,
    })) || [];

  return (
    <div className="space-y-6">
      {summary && (summary.expired_batches_count > 0 || summary.quarantined_batches_count > 0) && (
        <div className="flex flex-col justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 sm:flex-row sm:items-center">
          <div>
            <p className="text-sm font-semibold text-rose-200">
              Non-Usable Stock Alert: {summary.expired_batches_count} Expired &amp;{" "}
              {summary.quarantined_batches_count} Quarantined Batch(es)
            </p>
            <p className="text-xs text-rose-200/80">
              {summary.total_excluded_units.toLocaleString()} units have been automatically excluded
              from usable inventory and FEFO dispensing queues.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setWindowFilter(windowFilter === "expired" ? "" : "expired")}
            className="shrink-0 rounded-lg border border-rose-400/40 bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-100 transition hover:bg-rose-500/30"
          >
            {windowFilter === "expired" ? "Show All Batches" : "Filter Expired Batches"}
          </button>
        </div>
      )}

      {summary && (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Expired / QA Hold
            </p>
            <p className="mt-2 text-2xl font-bold text-rose-300">
              {summary.expired_batches_count}{" "}
              <span className="text-sm font-normal text-slate-400">
                / {summary.quarantined_batches_count} QA
              </span>
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.total_excluded_units} units excluded
            </p>
          </div>

          <button
            type="button"
            onClick={() => setWindowFilter(windowFilter === "7" ? "" : "7")}
            className={`rounded-xl border p-4 text-left transition ${
              windowFilter === "7"
                ? "border-rose-500 bg-rose-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-rose-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-rose-300">
              Expiring ≤ 7d
            </p>
            <p className="mt-2 text-2xl font-bold text-rose-200">{summary.within_7d_count}</p>
            <p className="mt-1 text-xs text-slate-400">Immediate FEFO / transfer</p>
          </button>

          <button
            type="button"
            onClick={() => setWindowFilter(windowFilter === "15" ? "" : "15")}
            className={`rounded-xl border p-4 text-left transition ${
              windowFilter === "15"
                ? "border-orange-500 bg-orange-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-orange-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-orange-300">
              Expiring ≤ 15d
            </p>
            <p className="mt-2 text-2xl font-bold text-orange-200">{summary.within_15d_count}</p>
            <p className="mt-1 text-xs text-slate-400">Critical shelf-life window</p>
          </button>

          <button
            type="button"
            onClick={() => setWindowFilter(windowFilter === "30" ? "" : "30")}
            className={`rounded-xl border p-4 text-left transition ${
              windowFilter === "30"
                ? "border-amber-500 bg-amber-500/10"
                : "border-slate-800 bg-slate-900/70 hover:border-amber-500/40"
            }`}
          >
            <p className="text-xs font-medium uppercase tracking-wider text-amber-300">
              Expiring ≤ 30d
            </p>
            <p className="mt-2 text-2xl font-bold text-amber-200">{summary.within_30d_count}</p>
            <p className="mt-1 text-xs text-slate-400">
              ≤ 60d total: {summary.within_60d_count}
            </p>
          </button>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Est. Wastage Units
            </p>
            <p className="mt-2 text-2xl font-bold text-amber-300">
              {summary.total_estimated_wastage_units.toLocaleString()}
            </p>
            <p className="mt-1 text-xs text-slate-400">Under FEFO dispensing</p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
              At-Risk Value
            </p>
            <p className="mt-2 text-2xl font-bold text-white">
              ${summary.total_estimated_wastage_value.toLocaleString(undefined, {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.total_usable_units.toLocaleString()} usable units
            </p>
          </div>
        </section>
      )}

      {summary && (
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Expiry Timeline Distribution
                </h3>
                <p className="text-xs text-slate-400">
                  Usable units vs estimated wastage across shelf-life windows
                </p>
              </div>
              <span className="text-xs text-slate-400">{summary.total_batches} batches</span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={summary.window_breakdown}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      borderRadius: "0.5rem",
                      color: "#f8fafc",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Bar
                    dataKey="usable_units"
                    name="Usable Units"
                    fill="#06b6d4"
                    radius={[4, 4, 0, 0]}
                  />
                  <Bar
                    dataKey="potential_wastage_units"
                    name="Est. Wastage"
                    fill="#f43f5e"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Top At-Risk Batches: FEFO Utilization vs Wastage
                </h3>
                <p className="text-xs text-slate-400">
                  Projected units consumed before expiry vs unconsumed remainder
                </p>
              </div>
            </div>
            <div className="h-56 w-full">
              {wastageChartData.length === 0 ? (
                <div className="flex h-full items-center justify-center text-sm text-slate-400">
                  No wastage predicted across filtered batches.
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={wastageChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="name" stroke="#94a3b8" fontSize={10} />
                    <YAxis stroke="#94a3b8" fontSize={11} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        borderColor: "#334155",
                        borderRadius: "0.5rem",
                        color: "#f8fafc",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Bar
                      dataKey="consumed"
                      name="Est. Consumed"
                      stackId="a"
                      fill="#10b981"
                    />
                    <Bar
                      dataKey="wastage"
                      name="Potential Wastage"
                      stackId="a"
                      fill="#f59e0b"
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        </section>
      )}

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="grid gap-3 md:grid-cols-5">
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search batch #, medicine, SKU..."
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
            value={windowFilter}
            onChange={(e) => setWindowFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Expiry Windows</option>
            <option value="expired">Expired</option>
            <option value="7">Within 7 Days</option>
            <option value="15">Within 15 Days</option>
            <option value="30">Within 30 Days</option>
            <option value="60">Within 60 Days</option>
            <option value="beyond_60d">Beyond 60 Days</option>
          </select>

          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Risk Levels</option>
            <option value="EXPIRED">EXPIRED</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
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
                Batch Expiry &amp; FEFO Monitor ({batches.length})
              </h2>
              <p className="text-xs text-slate-400">
                Select a batch to inspect FEFO queue order, wastage, and action proposals
              </p>
            </div>
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Analyzing batch shelf life and FEFO queues...
            </div>
          ) : batches.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-400">
              No batches match the active filters.
            </div>
          ) : (
            <div className="max-h-[640px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2.5 pr-3">Batch / Medicine</th>
                    <th className="py-2.5 pr-3">Expiry</th>
                    <th className="py-2.5 pr-3 text-center">FEFO</th>
                    <th className="py-2.5 pr-3 text-right">Usable</th>
                    <th className="py-2.5 pr-3 text-right">Est. Wastage</th>
                    <th className="py-2.5 text-right">Risk</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {batches.map((b) => {
                    const isSelected = selectedBatchId === b.batch_id;
                    return (
                      <tr
                        key={b.batch_id}
                        onClick={() => setSelectedBatchId(b.batch_id)}
                        className={`cursor-pointer transition ${
                          isSelected ? "bg-brand-500/10" : "hover:bg-slate-800/40"
                        }`}
                      >
                        <td className="py-2.5 pr-3">
                          <div className="flex items-center gap-2">
                            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-brand-100">
                              {b.facility_code}
                            </span>
                            <span className="font-medium text-white">{b.medicine_name}</span>
                          </div>
                          <p className="mt-0.5 font-mono text-xs text-slate-400">
                            {b.batch_number} · {b.medicine_sku}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-xs">
                          <p className="text-slate-200">{b.expiry_date}</p>
                          <p
                            className={
                              b.days_until_expiry <= 0
                                ? "text-rose-400"
                                : b.days_until_expiry <= 15
                                ? "text-amber-300"
                                : "text-slate-400"
                            }
                          >
                            {b.days_until_expiry <= 0
                              ? `${Math.abs(b.days_until_expiry)}d ago`
                              : `${b.days_until_expiry}d left`}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3 text-center font-mono text-xs">
                          {b.fefo_priority ? (
                            <span className="rounded bg-cyan-500/15 px-2 py-0.5 font-semibold text-cyan-200">
                              #{b.fefo_priority}
                            </span>
                          ) : (
                            <span className="text-slate-500">Excluded</span>
                          )}
                        </td>
                        <td className="py-2.5 pr-3 text-right text-xs">
                          {b.is_usable ? (
                            <span className="font-semibold text-white">
                              {b.usable_quantity} {b.medicine_unit}
                            </span>
                          ) : (
                            <span className="font-medium text-rose-300">
                              0 ({b.excluded_quantity} excl.)
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-semibold text-xs">
                          {b.potential_wastage > 0 ? (
                            <span className="text-amber-300">
                              {b.potential_wastage} (${b.potential_wastage_value.toFixed(0)})
                            </span>
                          ) : (
                            <span className="text-slate-500">0</span>
                          )}
                        </td>
                        <td className="py-2.5 text-right">
                          <StockStatusBadge status={b.risk_category} />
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
              Loading batch inspector...
            </div>
          ) : detail ? (
            <>
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-mono text-xs text-brand-500">
                      {detail.facility_code} · {detail.batch_number}
                    </p>
                    <h3 className="mt-1 text-lg font-semibold text-white">
                      {detail.medicine_name}
                    </h3>
                    <p className="text-xs text-slate-400">
                      {detail.facility_name} · Action:{" "}
                      <span className="font-medium text-slate-200">
                        {ACTION_LABELS[detail.recommended_action] || detail.recommended_action}
                      </span>
                    </p>
                  </div>
                  <StockStatusBadge status={detail.risk_category} />
                </div>

                <p className="mt-4 rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs leading-relaxed text-slate-200">
                  {detail.explanation}
                </p>

                <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Shelf Life</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {detail.days_until_expiry <= 0
                        ? "Expired"
                        : `${detail.days_until_expiry} days`}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Forecast/Day</p>
                    <p className="mt-0.5 font-semibold text-cyan-200">
                      {detail.forecast_daily_demand} {detail.medicine_unit}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Est. Consumed</p>
                    <p className="mt-0.5 font-semibold text-emerald-300">
                      {detail.estimated_consumed_before_expiry}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Est. Wastage</p>
                    <p className="mt-0.5 font-semibold text-amber-300">
                      {detail.potential_wastage} (${detail.potential_wastage_value.toFixed(2)})
                    </p>
                  </div>
                </div>

                <div className="mt-4">
                  <p className="text-xs font-medium text-slate-400">FEFO &amp; Action Proposals</p>
                  <ul className="mt-2 space-y-1.5">
                    {detail.recommendations.map((rec, idx) => (
                      <li
                        key={idx}
                        className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs text-slate-200"
                      >
                        {rec}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="mb-3 flex items-center justify-between">
                  <div>
                    <h4 className="text-sm font-semibold text-white">
                      Facility FEFO Queue ({detail.facility_code})
                    </h4>
                    <p className="text-xs text-slate-400">
                      All batches of {detail.medicine_sku} prioritized by earliest expiry
                    </p>
                  </div>
                  <span className="text-xs text-slate-400">
                    Usable total: {detail.facility_usable_total} {detail.medicine_unit}
                  </span>
                </div>

                <div className="space-y-2">
                  {detail.fefo_queue.map((sib) => (
                    <div
                      key={sib.batch_id}
                      onClick={() => setSelectedBatchId(sib.batch_id)}
                      className={`flex cursor-pointer items-center justify-between rounded-lg border px-3 py-2 text-xs transition ${
                        sib.batch_id === detail.batch_id
                          ? "border-brand-500 bg-brand-500/10"
                          : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                      }`}
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-cyan-300">
                            {sib.fefo_priority ? `FEFO #${sib.fefo_priority}` : "EXCLUDED"}
                          </span>
                          <span className="font-mono text-white">{sib.batch_number}</span>
                        </div>
                        <p className="mt-0.5 text-slate-400">
                          Exp {sib.expiry_date} ({sib.days_until_expiry}d) · Est. consumed{" "}
                          {sib.estimated_consumed_before_expiry}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="font-semibold text-white">
                          {sib.is_usable ? sib.usable_quantity : sib.batch_quantity}{" "}
                          {detail.medicine_unit}
                        </p>
                        <div className="mt-1 flex items-center justify-end gap-2">
                          {sib.potential_wastage > 0 && (
                            <span className="text-amber-300">
                              waste {sib.potential_wastage}
                            </span>
                          )}
                          <StockStatusBadge status={sib.risk_category} />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
              Select a batch to view FEFO order, wastage forecast, and recommendations.
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
