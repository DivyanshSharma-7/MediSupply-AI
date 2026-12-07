const BADGE_STYLES = {
  critical: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  low: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  healthy: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  surplus: "border-cyan-500/40 bg-cyan-500/15 text-cyan-300",
  near_expiry: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  expired: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  active: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  delayed: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  in_transit: "border-cyan-500/40 bg-cyan-500/15 text-cyan-300",
  ordered: "border-slate-600 bg-slate-800 text-slate-300",
  delivered: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  CRITICAL: "border-rose-500/50 bg-rose-500/20 text-rose-200",
  HIGH: "border-orange-500/50 bg-orange-500/20 text-orange-200",
  MEDIUM: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  SAFE: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  EXPIRED: "border-rose-600/60 bg-rose-600/25 text-rose-200",
  LOW: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  quarantined: "border-purple-500/40 bg-purple-500/15 text-purple-200",
  PENDING: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  APPROVED: "border-cyan-500/40 bg-cyan-500/15 text-cyan-200",
  REJECTED: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  COMPLETED: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  URGENT: "border-rose-500/50 bg-rose-500/20 text-rose-200",
};

const LABELS = {
  critical: "Critical",
  low: "Low Stock",
  healthy: "Healthy",
  surplus: "Surplus",
  near_expiry: "Near Expiry",
  expired: "Expired",
  active: "Active",
  delayed: "Delayed",
  in_transit: "In Transit",
  ordered: "Ordered",
  delivered: "Delivered",
  CRITICAL: "CRITICAL",
  HIGH: "HIGH",
  MEDIUM: "MEDIUM",
  SAFE: "SAFE",
  EXPIRED: "EXPIRED",
  LOW: "LOW",
  quarantined: "Quarantined",
  PENDING: "PENDING",
  APPROVED: "APPROVED",
  REJECTED: "REJECTED",
  COMPLETED: "COMPLETED",
  URGENT: "URGENT",
};

export default function StockStatusBadge({ status }) {
  const style = BADGE_STYLES[status] || "border-slate-700 bg-slate-800 text-slate-300";
  const label = LABELS[status] || status;

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${style}`}
    >
      {label}
    </span>
  );
}
