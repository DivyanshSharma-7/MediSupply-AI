const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(
  /\/+$/,
  ""
);

function buildQuery(params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      searchParams.set(key, String(value));
    }
  });
  const qs = searchParams.toString();
  return qs ? `?${qs}` : "";
}

/**
 * Perform a JSON request against the FastAPI backend.
 */
async function request(path, options = {}) {
  const url = `${API_BASE_URL}${path}`;
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
    ...options,
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`API ${response.status}: ${errorText || response.statusText}`);
  }

  return response.json();
}

export function fetchSystemHealth() {
  return request("/api/v1/health");
}

export function fetchFacilities() {
  return request("/api/v1/facilities");
}

export function fetchFacility(facilityId) {
  return request(`/api/v1/facilities/${facilityId}`);
}

export function fetchMedicines(params = {}) {
  return request(`/api/v1/medicines${buildQuery(params)}`);
}

export function fetchMedicineDetail(medicineId) {
  return request(`/api/v1/medicines/${medicineId}`);
}

export function fetchInventory(params = {}) {
  return request(`/api/v1/inventory${buildQuery(params)}`);
}

export function fetchIncomingShipments(params = {}) {
  return request(`/api/v1/inventory/shipments${buildQuery(params)}`);
}

export function fetchBatches(params = {}) {
  return request(`/api/v1/batches${buildQuery(params)}`);
}

export function fetchConsumptionHistory(params = {}) {
  return request(`/api/v1/consumption${buildQuery(params)}`);
}

export function fetchPredictions(params = {}) {
  return request(`/api/v1/predictions${buildQuery(params)}`);
}

export function fetchPredictionsSummary(params = {}) {
  return request(`/api/v1/predictions/summary${buildQuery(params)}`);
}

export function fetchPredictionDetail(inventoryId) {
  return request(`/api/v1/predictions/${inventoryId}`);
}

export function fetchExpiryBatches(params = {}) {
  return request(`/api/v1/expiry${buildQuery(params)}`);
}

export function fetchExpirySummary(params = {}) {
  return request(`/api/v1/expiry/summary${buildQuery(params)}`);
}

export function fetchExpiryBatchDetail(batchId) {
  return request(`/api/v1/expiry/${batchId}`);
}

export function fetchRedistributionProposals(params = {}) {
  return request(`/api/v1/redistribution${buildQuery(params)}`);
}

export function fetchRedistributionSummary(params = {}) {
  return request(`/api/v1/redistribution/summary${buildQuery(params)}`);
}

export function fetchRedistributionProposal(proposalId) {
  return request(`/api/v1/redistribution/${proposalId}`);
}

export function generateRedistributionProposals() {
  return request("/api/v1/redistribution/generate", { method: "POST" });
}

export function approveRedistributionProposal(proposalId, payload = {}) {
  return request(`/api/v1/redistribution/${proposalId}/approve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function rejectRedistributionProposal(proposalId, payload = {}) {
  return request(`/api/v1/redistribution/${proposalId}/reject`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function completeRedistributionProposal(proposalId, payload = {}) {
  return request(`/api/v1/redistribution/${proposalId}/complete`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchProcurementSuggestions(params = {}) {
  return request(`/api/v1/procurement${buildQuery(params)}`);
}

export function fetchProcurementSummary(params = {}) {
  return request(`/api/v1/procurement/summary${buildQuery(params)}`);
}

export function fetchProcurementSuggestion(suggestionId) {
  return request(`/api/v1/procurement/${suggestionId}`);
}

export function generateProcurementSuggestions() {
  return request("/api/v1/procurement/generate", { method: "POST" });
}

export function approveProcurementSuggestion(suggestionId, payload = {}) {
  return request(`/api/v1/procurement/${suggestionId}/approve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function rejectProcurementSuggestion(suggestionId, payload = {}) {
  return request(`/api/v1/procurement/${suggestionId}/reject`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export { API_BASE_URL };
