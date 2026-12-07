import { useEffect, useState } from "react";
import StockStatusBadge from "../components/StockStatusBadge";
import {
  approveProcurementSuggestion,
  fetchFacilities,
  fetchMedicines,
  fetchProcurementSuggestion,
  fetchProcurementSuggestions,
  fetchProcurementSummary,
  generateProcurementSuggestions,
  rejectProcurementSuggestion,
} from "../services/api";

function ProcurementDecisionDialog({ dialog, onClose, onConfirm, submitting, dialogError }) {
  const [approvedQtyRaw, setApprovedQtyRaw] = useState(
    String(dialog?.suggestion?.recommended_quantity || 1)
  );
  const [notes, setNotes] = useState("");
  const [validationError, setValidationError] = useState("");

  useEffect(() => {
    if (dialog?.suggestion) {
      setApprovedQtyRaw(
        String(dialog.suggestion.approved_quantity || dialog.suggestion.recommended_quantity)
      );
      setNotes("");
      setValidationError("");
    }
  }, [dialog]);

  if (!dialog) return null;
  const { action, suggestion } = dialog;

  const isApprove = action === "approve";
  const handleSubmit = () => {
    setValidationError("");
    let parsedQty = suggestion.recommended_quantity;
    if (isApprove) {
      const trimmed = approvedQtyRaw.trim();
      if (!/^[1-9]\d*$/.test(trimmed)) {
        setValidationError("Approved quantity must be a positive whole integer (≥ 1).");
        return;
      }
      parsedQty = Number(trimmed);
    }
    onConfirm({
      action,
      suggestionId: suggestion.id,
      approvedQty: parsedQty,
      notes,
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
        <h3 className="text-lg font-semibold text-white">
          {isApprove ? "Approve Procurement Suggestion" : "Reject Procurement Suggestion"}
        </h3>
        <p className="mt-1 text-xs text-slate-400">
          Suggestion #{suggestion.id}: {suggestion.facility_code} · {suggestion.medicine_name}
        </p>

        <p className="mt-4 rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs leading-relaxed text-slate-200">
          {isApprove
            ? "Approving records this replenishment plan using simulated catalog pricing and lead times. No live purchase order or external supplier request is created."
            : "Rejecting marks this procurement suggestion as rejected without changing inventory or creating purchase orders."}
        </p>

        {(validationError || dialogError) && (
          <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/15 p-3 text-xs text-rose-200">
            {validationError || dialogError}
          </div>
        )}

        {isApprove && (
          <div className="mt-4">
            <label className="block text-xs font-medium text-slate-300" htmlFor="proc-approve-qty">
              Approved Order Quantity ({suggestion.medicine_unit}, recommended:{" "}
              {suggestion.recommended_quantity})
            </label>
            <input
              id="proc-approve-qty"
              type="text"
              inputMode="numeric"
              value={approvedQtyRaw}
              onChange={(e) => {
                setApprovedQtyRaw(e.target.value);
                if (validationError) setValidationError("");
              }}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-brand-500 focus:outline-none"
            />
          </div>
        )}

        <div className="mt-4">
          <label className="block text-xs font-medium text-slate-300" htmlFor="proc-notes">
            Review Notes (optional)
          </label>
          <textarea
            id="proc-notes"
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Enter procurement review notes..."
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-brand-500 focus:outline-none"
          />
        </div>

        <div className="mt-6 flex justify-end gap-3">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={handleSubmit}
            className={`rounded-lg px-4 py-2 text-xs font-semibold text-white transition disabled:opacity-50 ${
              isApprove ? "bg-brand-600 hover:bg-brand-500" : "bg-rose-600 hover:bg-rose-500"
            }`}
          >
            {submitting ? "Processing..." : isApprove ? "Confirm APPROVE" : "Confirm REJECT"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function ProcurementPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [summary, setSummary] = useState(null);
  const [suggestions, setSuggestions] = useState([]);

  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [searchTerm, setSearchTerm] = useState("");

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [dialog, setDialog] = useState(null);
  const [dialogError, setDialogError] = useState("");
  const [banner, setBanner] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([fetchFacilities(), fetchMedicines()])
      .then(([facs, meds]) => {
        setFacilities(facs);
        setMedicines(meds);
      })
      .catch(() => {});
  }, []);

  const loadData = async () => {
    setLoading(true);
    setError("");
    try {
      const [summaryRes, listRes] = await Promise.all([
        fetchProcurementSummary({
          facility_id: facilityFilter || undefined,
          medicine_id: medicineFilter || undefined,
        }),
        fetchProcurementSuggestions({
          facility_id: facilityFilter || undefined,
          medicine_id: medicineFilter || undefined,
          priority: priorityFilter || undefined,
          status: statusFilter || undefined,
          search: searchTerm.trim() || undefined,
        }),
      ]);
      setSummary(summaryRes);
      setSuggestions(listRes);
      if (listRes.length > 0) {
        setSelectedId((prev) =>
          prev && listRes.some((item) => item.id === prev) ? prev : listRes[0].id
        );
      } else {
        setSelectedId(null);
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load procurement suggestions");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facilityFilter, medicineFilter, priorityFilter, statusFilter, searchTerm]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    fetchProcurementSuggestion(selectedId)
      .then((data) => {
        if (active) setDetail(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [selectedId]);

  const handleGenerate = async () => {
    setGenerating(true);
    setError("");
    setBanner("");
    try {
      const res = await generateProcurementSuggestions();
      setBanner(
        `Generated ${res.generated_count} procurement suggestion(s) using simulated catalog pricing and ${res.simulated_assumptions.default_lead_time_days}-day lead time. No live POs created.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate suggestions");
    } finally {
      setGenerating(false);
    }
  };

  const handleDecisionConfirm = async ({ action, suggestionId, approvedQty, notes }) => {
    setSubmitting(true);
    setDialogError("");
    setError("");
    setBanner("");
    try {
      let updated;
      if (action === "approve") {
        updated = await approveProcurementSuggestion(suggestionId, {
          approved_quantity: approvedQty,
          decision_notes: notes || undefined,
        });
        setBanner(
          `Suggestion #${suggestionId} APPROVED for ${updated.approved_quantity} ${updated.medicine_unit} (simulated cost $${updated.estimated_total_cost.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}).`
        );
      } else {
        updated = await rejectProcurementSuggestion(suggestionId, {
          decision_notes: notes || undefined,
        });
        setBanner(`Suggestion #${suggestionId} marked REJECTED.`);
      }
      setDialog(null);
      await loadData();
      if (updated) setDetail(updated);
    } catch (err) {
      setDialogError(err instanceof Error ? err.message : "Decision failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-brand-500">
            Simulated Replenishment Planning · No Live External POs
          </p>
          <h2 className="mt-1 text-lg font-semibold text-white">
            Intelligent Procurement Suggestions
          </h2>
          {summary?.simulated_assumptions && (
            <p className="mt-1 text-xs text-slate-400">
              Simulated estimates: {summary.simulated_assumptions.default_lead_time_days}d lead
              time · {summary.simulated_assumptions.target_coverage_days}d coverage target ·
              accounts for incoming shipments &amp; active transfers (catalog pricing is simulated)
            </p>
          )}
        </div>
        <button
          type="button"
          disabled={generating}
          onClick={handleGenerate}
          className="shrink-0 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-500 disabled:opacity-50"
        >
          {generating ? "Generating..." : "Generate Suggestions"}
        </button>
      </section>

      {banner && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-200">
          {banner}
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      {summary && (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-amber-300">
              Pending Review
            </p>
            <p className="mt-2 text-2xl font-bold text-white">{summary.pending_count}</p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.approved_count} approved · {summary.rejected_count} rejected
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-rose-300">
              Urgent / High Priority
            </p>
            <p className="mt-2 text-2xl font-bold text-rose-200">
              {summary.urgent_count}{" "}
              <span className="text-base font-normal text-slate-400">
                / {summary.high_count} high
              </span>
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.medium_count} medium · {summary.low_count} low
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-cyan-300">
              Recommended Units
            </p>
            <p className="mt-2 text-2xl font-bold text-white">
              {summary.total_recommended_units.toLocaleString()}
            </p>
            <p className="mt-1 text-xs text-slate-400">Across active suggestions</p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-emerald-300">
              Simulated Est. Cost
            </p>
            <p className="mt-2 text-2xl font-bold text-emerald-200">
              $
              {summary.total_estimated_cost.toLocaleString(undefined, {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Approved: $
              {summary.approved_estimated_cost.toLocaleString(undefined, {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}{" "}
              (sim.)
            </p>
          </div>
        </section>
      )}

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="grid gap-3 md:grid-cols-5">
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
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Priorities</option>
            <option value="URGENT">URGENT</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Statuses</option>
            <option value="PENDING">PENDING</option>
            <option value="APPROVED">APPROVED</option>
            <option value="REJECTED">REJECTED</option>
          </select>
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-12">
        <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 xl:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-white">
                Procurement Recommendations ({suggestions.length})
              </h3>
              <p className="text-xs text-slate-400">
                Prioritized by stockout urgency, safety gap, and criticality
              </p>
            </div>
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Loading procurement suggestions...
            </div>
          ) : suggestions.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-400">
              No procurement suggestions found. Click &ldquo;Generate Suggestions&rdquo; to
              evaluate facility replenishment needs.
            </div>
          ) : (
            <div className="max-h-[620px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2.5 pr-3">Facility / Medicine</th>
                    <th className="py-2.5 pr-3 text-right">Supply</th>
                    <th className="py-2.5 pr-3 text-right">Order Qty</th>
                    <th className="py-2.5 pr-3 text-right">Sim. Cost</th>
                    <th className="py-2.5 pr-3 text-right">After Order</th>
                    <th className="py-2.5 pr-3 text-center">Priority</th>
                    <th className="py-2.5 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {suggestions.map((item) => {
                    const isSelected = selectedId === item.id;
                    const qty = item.approved_quantity || item.recommended_quantity;
                    return (
                      <tr
                        key={item.id}
                        onClick={() => setSelectedId(item.id)}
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
                            {item.medicine_sku} · Risk: {item.stockout_risk}
                          </p>
                        </td>
                        <td className="py-3 pr-3 text-right text-xs">
                          <p className="font-semibold text-white">
                            {item.expected_stock_before_procurement}
                          </p>
                          <p className="text-[11px] text-slate-400">
                            now {item.current_stock}
                            {item.incoming_shipments_qty > 0
                              ? ` +${item.incoming_shipments_qty}PO`
                              : ""}
                            {item.active_transfers_in_qty > 0
                              ? ` +${item.active_transfers_in_qty}TR`
                              : ""}
                          </p>
                        </td>
                        <td className="py-3 pr-3 text-right font-semibold text-cyan-200">
                          {qty} {item.medicine_unit}
                        </td>
                        <td className="py-3 pr-3 text-right font-mono text-xs text-emerald-300">
                          ${item.estimated_total_cost.toLocaleString(undefined, {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}
                        </td>
                        <td className="py-3 pr-3 text-right font-mono text-xs text-white">
                          {item.expected_stock_after_procurement}
                        </td>
                        <td className="py-3 pr-3 text-center">
                          <StockStatusBadge status={item.priority} />
                        </td>
                        <td className="py-3 text-right">
                          <StockStatusBadge status={item.status} />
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
          {detail ? (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-mono text-xs text-brand-500">
                    Suggestion #{detail.id} · {detail.facility_code} · {detail.medicine_sku}
                  </p>
                  <h3 className="mt-1 text-lg font-semibold text-white">
                    {detail.medicine_name}
                  </h3>
                  <p className="text-xs text-slate-400">{detail.facility_name}</p>
                </div>
                <div className="flex items-center gap-2">
                  <StockStatusBadge status={detail.priority} />
                  <StockStatusBadge status={detail.status} />
                </div>
              </div>

              <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/70 p-3.5 text-xs leading-relaxed text-slate-200">
                <p className="mb-1 font-semibold uppercase tracking-wider text-brand-500">
                  Calculation Explanation
                </p>
                {detail.explanation}
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-3">
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                  <p className="text-slate-400">Usable / Safety / Min</p>
                  <p className="mt-0.5 font-semibold text-white">
                    {detail.current_stock} / {detail.safety_stock} / {detail.minimum_stock}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                  <p className="text-slate-400">Shipments / Transfers In</p>
                  <p className="mt-0.5 font-semibold text-cyan-200">
                    +{detail.incoming_shipments_qty} / +{detail.active_transfers_in_qty}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                  <p className="text-slate-400">Target ({detail.lead_time_days}d + {detail.target_coverage_days}d)</p>
                  <p className="mt-0.5 font-semibold text-white">
                    {detail.target_stock_level} {detail.medicine_unit}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                  <p className="text-slate-400">Recommended / Approved</p>
                  <p className="mt-0.5 font-semibold text-white">
                    {detail.recommended_quantity} / {detail.approved_quantity ?? "—"}{" "}
                    {detail.medicine_unit}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                  <p className="text-slate-400">Simulated Cost</p>
                  <p className="mt-0.5 font-semibold text-emerald-300">
                    $
                    {detail.estimated_total_cost.toLocaleString(undefined, {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2,
                    })}{" "}
                    (${detail.estimated_unit_cost.toFixed(2)}/u)
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                  <p className="text-slate-400">Expected Stock After</p>
                  <p className="mt-0.5 font-semibold text-white">
                    {detail.expected_stock_before_procurement} →{" "}
                    {detail.expected_stock_after_procurement}
                  </p>
                </div>
              </div>

              {detail.decision_notes && (
                <p className="mt-3 text-xs text-slate-400">
                  <span className="font-semibold text-slate-300">Review Notes:</span>{" "}
                  {detail.decision_notes}
                </p>
              )}

              <div className="mt-5 flex flex-wrap gap-2 border-t border-slate-800 pt-4">
                {detail.status === "PENDING" && (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setDialogError("");
                        setDialog({ action: "approve", suggestion: detail });
                      }}
                      className="rounded-lg bg-brand-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-brand-500"
                    >
                      Approve Order Plan
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDialogError("");
                        setDialog({ action: "reject", suggestion: detail });
                      }}
                      className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
                    >
                      Reject
                    </button>
                  </>
                )}
                {detail.status === "APPROVED" && (
                  <>
                    <span className="self-center text-xs font-medium text-cyan-300">
                      Approved (simulated plan — no external PO transmitted).
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setDialogError("");
                        setDialog({ action: "reject", suggestion: detail });
                      }}
                      className="ml-auto rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
                    >
                      Revoke / Reject
                    </button>
                  </>
                )}
                {detail.status === "REJECTED" && (
                  <span className="text-xs font-medium text-rose-300">
                    Suggestion rejected — excluded from active procurement totals.
                  </span>
                )}
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
              Select a procurement suggestion to inspect cost breakdown, expected stock, and review
              actions.
            </div>
          )}
        </section>
      </div>

      <ProcurementDecisionDialog
        dialog={dialog}
        onClose={() => {
          setDialog(null);
          setDialogError("");
        }}
        onConfirm={handleDecisionConfirm}
        submitting={submitting}
        dialogError={dialogError}
      />
    </div>
  );
}
