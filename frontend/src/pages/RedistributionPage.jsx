import { useEffect, useState } from "react";
import StockStatusBadge from "../components/StockStatusBadge";
import {
  approveRedistributionProposal,
  completeRedistributionProposal,
  fetchFacilities,
  fetchMedicines,
  fetchRedistributionProposal,
  fetchRedistributionProposals,
  fetchRedistributionSummary,
  generateRedistributionProposals,
  rejectRedistributionProposal,
} from "../services/api";

function WorkflowConfirmDialog({ dialog, onClose, onConfirm, submitting, dialogError }) {
  const [approvedQtyRaw, setApprovedQtyRaw] = useState(
    String(dialog?.proposal?.proposed_quantity || 1)
  );
  const [notes, setNotes] = useState("");
  const [validationError, setValidationError] = useState("");

  useEffect(() => {
    if (dialog?.proposal) {
      setApprovedQtyRaw(
        String(dialog.proposal.approved_quantity || dialog.proposal.proposed_quantity)
      );
      setNotes("");
      setValidationError("");
    }
  }, [dialog]);

  if (!dialog) return null;
  const { action, proposal } = dialog;

  const titles = {
    approve: "Approve Transfer Proposal",
    reject: "Reject Transfer Proposal",
    complete: "Complete Medicine Transfer",
  };

  const descriptions = {
    approve:
      "Approving authorizes this transfer for dispatch. Inventory levels will NOT be deducted until the transfer is marked COMPLETED.",
    reject:
      "Rejecting cancels this transfer proposal without modifying donor or receiver inventory.",
    complete:
      "Completing this transfer executes an atomic database transaction: donor batch/inventory stock will be deducted and receiver stock will be incremented.",
  };

  const handleSubmit = () => {
    setValidationError("");
    let parsedQty = proposal.proposed_quantity;
    if (action === "approve") {
      const trimmed = approvedQtyRaw.trim();
      if (!/^[1-9]\d*$/.test(trimmed)) {
        setValidationError("Approved quantity must be a positive whole integer (≥ 1).");
        return;
      }
      parsedQty = Number(trimmed);
    }
    onConfirm({
      action,
      proposalId: proposal.id,
      approvedQty: parsedQty,
      notes,
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
        <h3 className="text-lg font-semibold text-white">{titles[action]}</h3>
        <p className="mt-1 text-xs text-slate-400">
          Proposal #{proposal.id}: {proposal.source_facility_code} →{" "}
          {proposal.target_facility_code} · {proposal.medicine_name}
        </p>

        <p className="mt-4 rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs leading-relaxed text-slate-200">
          {descriptions[action]}
        </p>

        {(validationError || dialogError) && (
          <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/15 p-3 text-xs text-rose-200">
            {validationError || dialogError}
          </div>
        )}

        {action === "approve" && (
          <div className="mt-4">
            <label className="block text-xs font-medium text-slate-300" htmlFor="approve-qty">
              Approved Quantity ({proposal.medicine_unit}, recommended:{" "}
              {proposal.proposed_quantity})
            </label>
            <input
              id="approve-qty"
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
          <label className="block text-xs font-medium text-slate-300" htmlFor="workflow-notes">
            Decision / Audit Notes (optional)
          </label>
          <textarea
            id="workflow-notes"
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Enter dispatch or review notes..."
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
              action === "reject"
                ? "bg-rose-600 hover:bg-rose-500"
                : action === "complete"
                ? "bg-emerald-600 hover:bg-emerald-500"
                : "bg-brand-600 hover:bg-brand-500"
            }`}
          >
            {submitting ? "Processing..." : `Confirm ${action.toUpperCase()}`}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function RedistributionPage() {
  const [facilities, setFacilities] = useState([]);
  const [medicines, setMedicines] = useState([]);
  const [summary, setSummary] = useState(null);
  const [proposals, setProposals] = useState([]);

  const [facilityFilter, setFacilityFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");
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
        fetchRedistributionSummary({
          facility_id: facilityFilter || undefined,
          medicine_id: medicineFilter || undefined,
        }),
        fetchRedistributionProposals({
          facility_id: facilityFilter || undefined,
          medicine_id: medicineFilter || undefined,
          status: statusFilter || undefined,
          search: searchTerm.trim() || undefined,
        }),
      ]);
      setSummary(summaryRes);
      setProposals(listRes);
      if (listRes.length > 0) {
        setSelectedId((prev) =>
          prev && listRes.some((p) => p.id === prev) ? prev : listRes[0].id
        );
      } else {
        setSelectedId(null);
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load redistribution data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facilityFilter, medicineFilter, statusFilter, searchTerm]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    fetchRedistributionProposal(selectedId)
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
      const res = await generateRedistributionProposals();
      setBanner(
        `Generated ${res.generated_count} redistribution recommendation(s). Unmet shortages: ${res.unmet_shortages_count}. No inventory was modified.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate recommendations");
    } finally {
      setGenerating(false);
    }
  };

  const handleWorkflowConfirm = async ({ action, proposalId, approvedQty, notes }) => {
    setSubmitting(true);
    setDialogError("");
    setError("");
    setBanner("");
    try {
      let updated;
      if (action === "approve") {
        updated = await approveRedistributionProposal(proposalId, {
          approved_quantity: approvedQty,
          decision_notes: notes || undefined,
        });
        setBanner(
          `Proposal #${proposalId} APPROVED for ${updated.approved_quantity} ${updated.medicine_unit}. Stock will update only upon completion.`
        );
      } else if (action === "reject") {
        updated = await rejectRedistributionProposal(proposalId, {
          decision_notes: notes || undefined,
        });
        setBanner(`Proposal #${proposalId} marked REJECTED. No inventory modified.`);
      } else if (action === "complete") {
        updated = await completeRedistributionProposal(proposalId, {
          notes: notes || undefined,
        });
        setBanner(
          `Transfer #${proposalId} COMPLETED! ${updated.source_facility_code} (${updated.donor_stock_before} → ${updated.donor_stock_after}) and ${updated.target_facility_code} (${updated.receiver_stock_before} → ${updated.receiver_stock_after}).`
        );
      }
      setDialog(null);
      await loadData();
      if (updated) setDetail(updated);
    } catch (err) {
      setDialogError(err instanceof Error ? err.message : "Workflow action failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-brand-500">
            Simulated Inter-Facility Logistics &amp; Donor Protection
          </p>
          <h2 className="mt-1 text-lg font-semibold text-white">
            Smart Medicine Redistribution Engine
          </h2>
          {summary?.logistics_assumptions && (
            <p className="mt-1 text-xs text-slate-400">
              Simulated estimates: {summary.logistics_assumptions.avg_speed_kmh} km/h avg speed ·{" "}
              {summary.logistics_assumptions.handling_buffer_hours}h handling buffer · ≥
              {summary.logistics_assumptions.min_remaining_shelf_life_days}d min shelf life · max{" "}
              {summary.logistics_assumptions.max_distance_km} km
            </p>
          )}
        </div>
        <button
          type="button"
          disabled={generating}
          onClick={handleGenerate}
          className="shrink-0 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-500 disabled:opacity-50"
        >
          {generating ? "Generating..." : "Generate Recommendations"}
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
              Pending Proposals
            </p>
            <p className="mt-2 text-2xl font-bold text-white">{summary.pending_count}</p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.approved_count} approved · {summary.completed_count} completed
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-rose-300">
              Critical Shortages
            </p>
            <p className="mt-2 text-2xl font-bold text-rose-200">
              {summary.critical_shortages_count}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.high_shortages_count} high risk · {summary.unmet_shortages_count} without
              donor
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-cyan-300">
              Eligible Donor Facilities
            </p>
            <p className="mt-2 text-2xl font-bold text-white">
              {summary.eligible_donor_facilities_count}
            </p>
            <p className="mt-1 text-xs text-slate-400">Safety &amp; minimum stock protected</p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-emerald-300">
              Potential Units Transferable
            </p>
            <p className="mt-2 text-2xl font-bold text-emerald-200">
              {summary.potential_units_transferable.toLocaleString()}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {summary.completed_units_transferred.toLocaleString()} units transferred to date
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
            <option value="">All Facilities (Donor or Receiver)</option>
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
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-brand-500 focus:outline-none"
          >
            <option value="">All Statuses</option>
            <option value="PENDING">PENDING</option>
            <option value="APPROVED">APPROVED</option>
            <option value="COMPLETED">COMPLETED</option>
            <option value="REJECTED">REJECTED</option>
          </select>
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-12">
        <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 xl:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-white">
                Transfer Proposals ({proposals.length})
              </h3>
              <p className="text-xs text-slate-400">
                Ranked by urgency, coverage feasibility, expiry rescue, and simulated transit
              </p>
            </div>
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">
              Loading transfer proposals...
            </div>
          ) : proposals.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-400">
              No transfer proposals match the active filters. Click &ldquo;Generate Recommendations&rdquo;
              to evaluate current shortages.
            </div>
          ) : (
            <div className="max-h-[620px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2.5 pr-3">Route</th>
                    <th className="py-2.5 pr-3">Medicine &amp; Batch</th>
                    <th className="py-2.5 pr-3 text-right">Qty</th>
                    <th className="py-2.5 pr-3">Sim. Transit</th>
                    <th className="py-2.5 pr-3">Receiver Risk</th>
                    <th className="py-2.5 pr-3 text-right">Donor After</th>
                    <th className="py-2.5 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {proposals.map((p) => {
                    const isSelected = selectedId === p.id;
                    const displayQty = p.approved_quantity || p.proposed_quantity;
                    return (
                      <tr
                        key={p.id}
                        onClick={() => setSelectedId(p.id)}
                        className={`cursor-pointer transition ${
                          isSelected ? "bg-brand-500/10" : "hover:bg-slate-800/40"
                        }`}
                      >
                        <td className="py-3 pr-3 font-mono text-xs">
                          <span className="font-semibold text-cyan-200">
                            {p.source_facility_code}
                          </span>
                          <span className="mx-1 text-slate-500">→</span>
                          <span className="font-semibold text-amber-200">
                            {p.target_facility_code}
                          </span>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            Score {p.priority_score}
                          </p>
                        </td>
                        <td className="py-3 pr-3">
                          <p className="font-medium text-white">{p.medicine_name}</p>
                          <p className="font-mono text-xs text-slate-400">
                            {p.batch_number || "Multiple / Historical"}
                            {p.selected_batches.length > 1
                              ? ` (+${p.selected_batches.length - 1} more)`
                              : ""}
                          </p>
                        </td>
                        <td className="py-3 pr-3 text-right font-semibold text-white">
                          {displayQty} {p.medicine_unit}
                        </td>
                        <td className="py-3 pr-3 text-xs text-slate-300">
                          <p>{p.estimated_transport_hours}h</p>
                          <p className="text-[11px] text-slate-500">{p.distance_km} km (sim)</p>
                        </td>
                        <td className="py-3 pr-3 text-xs">
                          <div className="flex items-center gap-1">
                            <StockStatusBadge status={p.receiver_risk_before} />
                            <span className="text-slate-500">→</span>
                            <StockStatusBadge status={p.receiver_risk_after} />
                          </div>
                        </td>
                        <td className="py-3 pr-3 text-right font-mono text-xs text-emerald-300">
                          {p.donor_stock_after}
                        </td>
                        <td className="py-3 text-right">
                          <StockStatusBadge status={p.status} />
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
            <>
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-mono text-xs text-brand-500">
                      Proposal #{detail.id} · {detail.source_facility_code} →{" "}
                      {detail.target_facility_code}
                    </p>
                    <h3 className="mt-1 text-lg font-semibold text-white">
                      {detail.medicine_name}
                    </h3>
                    <p className="text-xs text-slate-400">
                      Donor: {detail.source_facility_name} · Receiver:{" "}
                      {detail.target_facility_name}
                    </p>
                  </div>
                  <StockStatusBadge status={detail.status} />
                </div>

                <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/70 p-3.5 text-xs leading-relaxed text-slate-200">
                  <p className="mb-1 font-semibold uppercase tracking-wider text-brand-500">
                    Recommendation Explanation
                  </p>
                  {detail.explanation}
                </div>

                <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Recommended / Approved</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {detail.proposed_quantity} / {detail.approved_quantity ?? "—"}{" "}
                      {detail.medicine_unit}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Simulated Logistics</p>
                    <p className="mt-0.5 font-semibold text-cyan-200">
                      {detail.distance_km} km · {detail.estimated_transport_hours}h
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Donor Safety / Min</p>
                    <p className="mt-0.5 font-semibold text-emerald-300">
                      {detail.donor_stock_after} after (min {detail.donor_minimum_stock})
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Receiver Stock</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {detail.receiver_stock_before} → {detail.receiver_stock_after}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Risk Before → After</p>
                    <p className="mt-0.5 font-semibold text-white">
                      {detail.receiver_risk_before} → {detail.receiver_risk_after}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
                    <p className="text-slate-400">Priority Score</p>
                    <p className="mt-0.5 font-semibold text-brand-100">{detail.priority_score}</p>
                  </div>
                </div>

                {detail.selected_batches.length > 0 && (
                  <div className="mt-4">
                    <p className="text-xs font-medium text-slate-400">
                      Selected Eligible Donor Batch(es)
                    </p>
                    <div className="mt-2 space-y-1.5">
                      {detail.selected_batches.map((b) => (
                        <div
                          key={b.batch_id}
                          className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                        >
                          <div>
                            <span className="font-mono font-semibold text-white">
                              {b.batch_number}
                            </span>{" "}
                            <span className="text-slate-400">
                              · Exp {b.expiry_date} ({b.days_until_expiry}d left)
                            </span>
                          </div>
                          <span className="font-semibold text-cyan-300">
                            {b.quantity} {detail.medicine_unit}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {detail.decision_notes && (
                  <p className="mt-3 text-xs text-slate-400">
                    <span className="font-semibold text-slate-300">Audit Notes:</span>{" "}
                    {detail.decision_notes}
                  </p>
                )}

                <div className="mt-5 flex flex-wrap gap-2 border-t border-slate-800 pt-4">
                  {detail.status === "PENDING" && (
                    <>
                      <button
                        type="button"
                        onClick={() => setDialog({ action: "approve", proposal: detail })}
                        className="rounded-lg bg-brand-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-brand-500"
                      >
                        Approve Proposal
                      </button>
                      <button
                        type="button"
                        onClick={() => setDialog({ action: "reject", proposal: detail })}
                        className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {detail.status === "APPROVED" && (
                    <>
                      <button
                        type="button"
                        onClick={() => setDialog({ action: "complete", proposal: detail })}
                        className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
                      >
                        Complete Transfer
                      </button>
                      <button
                        type="button"
                        onClick={() => setDialog({ action: "reject", proposal: detail })}
                        className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {detail.status === "COMPLETED" && (
                    <span className="text-xs font-medium text-emerald-300">
                      Transfer completed on{" "}
                      {detail.completed_at ? detail.completed_at.slice(0, 10) : "record"}.
                    </span>
                  )}
                  {detail.status === "REJECTED" && (
                    <span className="text-xs font-medium text-rose-300">
                      Proposal rejected — no inventory modified.
                    </span>
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 text-center text-sm text-slate-400">
              Select a transfer proposal to inspect explanation, batch eligibility, and workflow actions.
            </div>
          )}
        </section>
      </div>

      {summary && (summary.unmet_shortages.length > 0 || summary.recent_history.length > 0) && (
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h3 className="text-base font-semibold text-white">
              Shortages Without Eligible Donor ({summary.unmet_shortages.length})
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Items requiring external procurement where no facility can safely donate
            </p>
            <div className="mt-3 max-h-64 space-y-2 overflow-auto">
              {summary.unmet_shortages.length === 0 ? (
                <p className="text-xs text-slate-400">All critical/high shortages have donor matches.</p>
              ) : (
                summary.unmet_shortages.map((u) => (
                  <div
                    key={`${u.facility_id}-${u.medicine_id}`}
                    className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">
                        {u.facility_code} · {u.medicine_name}
                      </span>
                      <StockStatusBadge status={u.risk_category} />
                    </div>
                    <p className="mt-1 text-slate-400">
                      Stock: {u.current_stock} {u.medicine_unit} · Shortage: {u.projected_shortage}
                    </p>
                    <p className="mt-1 text-amber-200/90">{u.reason}</p>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h3 className="text-base font-semibold text-white">
              Completed Transfer History ({summary.recent_history.length})
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Immutable audit log of executed inventory movements
            </p>
            <div className="mt-3 max-h-64 space-y-2 overflow-auto">
              {summary.recent_history.length === 0 ? (
                <p className="text-xs text-slate-400">No completed transfers logged yet.</p>
              ) : (
                summary.recent_history.map((h) => (
                  <div
                    key={h.id}
                    className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2.5 text-xs"
                  >
                    <div>
                      <p className="font-medium text-white">
                        {h.source_facility_code} → {h.target_facility_code} · {h.medicine_name}
                      </p>
                      <p className="text-slate-400">
                        Donor {h.donor_stock_before}→{h.donor_stock_after} · Receiver{" "}
                        {h.receiver_stock_before}→{h.receiver_stock_after}
                      </p>
                    </div>
                    <span className="font-semibold text-emerald-300">
                      {h.transferred_quantity} units
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>
      )}

      <WorkflowConfirmDialog
        dialog={dialog}
        onClose={() => {
          setDialog(null);
          setDialogError("");
        }}
        onConfirm={handleWorkflowConfirm}
        submitting={submitting}
        dialogError={dialogError}
      />
    </div>
  );
}
