import { useEffect, useState } from "react";
import StockStatusBadge from "./components/StockStatusBadge";
import ExpiryPage from "./pages/ExpiryPage";
import FacilitiesPage from "./pages/FacilitiesPage";
import InventoryPage from "./pages/InventoryPage";
import PredictionsPage from "./pages/PredictionsPage";
import ProcurementPage from "./pages/ProcurementPage";
import RedistributionPage from "./pages/RedistributionPage";
import {
  API_BASE_URL,
  fetchBatches,
  fetchFacilities,
  fetchInventory,
  fetchMedicines,
  fetchSystemHealth,
} from "./services/api";

function StatusBadge({ status }) {
  const styles = {
    ok: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    loading: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    error: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  };

  const labels = {
    ok: "Backend Connected",
    loading: "Checking API...",
    error: "Backend Unreachable",
  };

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
        styles[status] || styles.loading
      }`}
    >
      <span className="h-2 w-2 rounded-full bg-current" />
      {labels[status] || labels.loading}
    </span>
  );
}

const NAV_TABS = [
  { id: "overview", label: "Overview" },
  { id: "predictions", label: "Stockout Predictions" },
  { id: "expiry", label: "Expiry Intelligence" },
  { id: "redistribution", label: "Smart Redistribution" },
  { id: "procurement", label: "Procurement" },
  { id: "facilities", label: "Facilities" },
  { id: "inventory", label: "Inventory" },
];

export default function App() {
  const appName = import.meta.env.VITE_APP_NAME || "MediSupply AI";
  const [activeTab, setActiveTab] = useState("overview");
  const [health, setHealth] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [overview, setOverview] = useState({
    facilitiesCount: 0,
    medicinesCount: 0,
    criticalItems: [],
    nearExpiryBatches: [],
  });

  const loadDashboard = async () => {
    setStatus("loading");
    setError("");
    try {
      const [healthRes, facilitiesRes, medicinesRes, criticalRes, nearExpiryRes] =
        await Promise.all([
          fetchSystemHealth(),
          fetchFacilities(),
          fetchMedicines(),
          fetchInventory({ stock_status: "critical" }),
          fetchBatches({ expiring_within_days: 30 }),
        ]);

      setHealth(healthRes);
      setStatus(healthRes?.status === "ok" ? "ok" : "error");
      setOverview({
        facilitiesCount: facilitiesRes.length,
        medicinesCount: medicinesRes.length,
        criticalItems: criticalRes,
        nearExpiryBatches: nearExpiryRes,
      });
    } catch (err) {
      setHealth(null);
      setStatus("error");
      setError(err instanceof Error ? err.message : "Failed to reach API");
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-brand-500">
              Healthcare Inventory Intelligence
            </p>
            <h1 className="text-xl font-bold tracking-tight text-white">{appName}</h1>
          </div>

          <nav className="flex items-center gap-2">
            {NAV_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
                  activeTab === tab.id
                    ? "bg-brand-600 text-white"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-3">
            <StatusBadge status={status} />
            <button
              type="button"
              onClick={loadDashboard}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-brand-500 hover:text-white"
            >
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-6 py-8">
        {error && (
          <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
            <span className="font-semibold">Connection notice:</span> {error}. Start the FastAPI
            backend on <code className="font-mono text-rose-100">{API_BASE_URL}</code> and click{" "}
            <span className="font-medium">Refresh</span>.
          </div>
        )}

        {activeTab === "overview" && (
          <>
            <section className="grid gap-4 md:grid-cols-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  Healthcare Facilities
                </p>
                <p className="mt-2 text-2xl font-bold text-white">{overview.facilitiesCount}</p>
                <p className="mt-1 text-xs text-slate-400">Seeded network nodes</p>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  Tracked Medicines
                </p>
                <p className="mt-2 text-2xl font-bold text-white">{overview.medicinesCount}</p>
                <p className="mt-1 text-xs text-slate-400">Catalog SKUs across facilities</p>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  Critical Stock Items
                </p>
                <p className="mt-2 text-2xl font-bold text-rose-300">
                  {overview.criticalItems.length}
                </p>
                <p className="mt-1 text-xs text-slate-400">At or below safety stock</p>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  SQLite &amp; Runtime
                </p>
                <p className="mt-2 text-lg font-semibold text-white">
                  {health?.database?.connected ? "Connected (WAL)" : "Offline"}
                </p>
                <p className="mt-1 text-xs text-slate-400">
                  {health?.analytics_runtime
                    ? `Pandas ${health.analytics_runtime.pandas} · NumPy ${health.analytics_runtime.numpy}`
                    : API_BASE_URL}
                </p>
              </div>
            </section>

            <section className="grid gap-6 lg:grid-cols-2">
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
                <div className="mb-4 flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-semibold text-white">
                      Critical Stock Watchlist
                    </h2>
                    <p className="text-xs text-slate-400">
                      Live inventory records at or below safety stock threshold
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveTab("inventory")}
                    className="text-xs font-medium text-brand-500 hover:underline"
                  >
                    Open Inventory →
                  </button>
                </div>

                <div className="space-y-2.5">
                  {overview.criticalItems.length === 0 ? (
                    <p className="text-sm text-slate-400">No critical stock items found.</p>
                  ) : (
                    overview.criticalItems.map((item) => (
                      <div
                        key={item.id}
                        className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-3 text-sm"
                      >
                        <div>
                          <p className="font-medium text-white">{item.medicine_name}</p>
                          <p className="text-xs text-slate-400">
                            {item.facility_name} · Safety {item.safety_stock} · Min{" "}
                            {item.minimum_stock}
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="font-semibold text-rose-300">
                            {item.quantity_on_hand} {item.medicine_unit}
                          </p>
                          <div className="mt-1">
                            <StockStatusBadge status={item.stock_status} />
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
                <div className="mb-4 flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-semibold text-white">
                      Batches Approaching Expiry (≤ 30 Days)
                    </h2>
                    <p className="text-xs text-slate-400">
                      Live lot records queried from SQLite
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveTab("facilities")}
                    className="text-xs font-medium text-brand-500 hover:underline"
                  >
                    Inspect Facilities →
                  </button>
                </div>

                <div className="space-y-2.5">
                  {overview.nearExpiryBatches.length === 0 ? (
                    <p className="text-sm text-slate-400">No near-expiry batches found.</p>
                  ) : (
                    overview.nearExpiryBatches.map((batch) => (
                      <div
                        key={batch.id}
                        className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-3 text-sm"
                      >
                        <div>
                          <p className="font-medium text-white">{batch.medicine_name}</p>
                          <p className="text-xs text-slate-400">
                            {batch.facility_code} · Batch {batch.batch_number} · Exp{" "}
                            {batch.expiry_date} ({batch.days_until_expiry}d)
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="font-semibold text-amber-300">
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
            </section>
          </>
        )}

        {activeTab === "predictions" && <PredictionsPage />}
        {activeTab === "expiry" && <ExpiryPage />}
        {activeTab === "redistribution" && <RedistributionPage />}
        {activeTab === "procurement" && <ProcurementPage />}
        {activeTab === "facilities" && <FacilitiesPage />}
        {activeTab === "inventory" && <InventoryPage />}
      </main>
    </div>
  );
}
