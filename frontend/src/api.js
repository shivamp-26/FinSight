import { readJson, responseShapes } from "./responses.js";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const TOKEN_KEY = `finsight.workspace:${API_BASE}`;
let workspaceRequest;

async function createWorkspace() {
  const existing = localStorage.getItem(TOKEN_KEY);
  if (existing) return existing;
  const { token } = await readJson(await fetch(`${API_BASE}/api/workspace`, { method: "POST" }), responseShapes.workspace);
  const active = localStorage.getItem(TOKEN_KEY) || token;
  localStorage.setItem(TOKEN_KEY, active);
  return active;
}

async function authorizedFetch(path, options = {}) {
  if (!workspaceRequest) {
    const operation = navigator.locks?.request(TOKEN_KEY, createWorkspace) ?? createWorkspace();
    workspaceRequest = operation.finally(() => { workspaceRequest = undefined; });
  }
  const token = await workspaceRequest;
  const headers = new Headers(options.headers);
  headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (response.status === 401 && localStorage.getItem(TOKEN_KEY) === token) {
    localStorage.removeItem(TOKEN_KEY);
    throw Object.assign(new Error("This browser workspace credential is no longer valid. Retry to open a new workspace."), { status: 401 });
  }
  return response;
}

export async function analyzeCsv(file, settings = {}) {
  const formData = new FormData();
  formData.append("file", file);
  Object.entries(settings).forEach(([key, value]) => formData.append(key, value));

  const res = await authorizedFetch("/api/analyze", {
    method: "POST",
    body: formData,
  });

  return readJson(res, responseShapes.audit);
}

export async function getAnalytics(reportId, query, signal) {
  const res = await authorizedFetch(`/api/report/${encodeURIComponent(reportId)}/analytics?${query}`, { signal });
  return readJson(res, responseShapes.analytics);
}

export async function downloadReport(reportId) {
  return downloadPdf(`/api/report/${encodeURIComponent(reportId)}/pdf`, `audit_report_${reportId.slice(0, 8)}.pdf`);
}

export async function downloadAssistantReport(reportId, version) {
  return downloadPdf(`/api/report/${encodeURIComponent(reportId)}/assistant/pdf`, `assistant_audit_v${version}.pdf`);
}

async function downloadPdf(path, filename) {
  const response = await authorizedFetch(path);
  if (!response.ok) await readJson(response);
  if (!response.headers.get("Content-Type")?.startsWith("application/pdf")) throw new Error("The audit service did not return a PDF.");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function getAssistantProgress(reportId, signal) {
  return readJson(await authorizedFetch(`/api/report/${encodeURIComponent(reportId)}/assistant/progress`, { signal }));
}

export async function requestAssistant(reportId, path = "", data) {
  const options = data === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
  return readJson(await authorizedFetch("/api/report/" + encodeURIComponent(reportId) + "/assistant" + path, options), responseShapes.assistant);
}

export async function getHistory(offset = 0, limit = 50) {
  return readJson(await authorizedFetch(`/api/audits?offset=${offset}&limit=${limit}`), responseShapes.history);
}

export async function getAudit(id) {
  return readJson(await authorizedFetch(`/api/audits/${encodeURIComponent(id)}`), responseShapes.audit);
}

export async function deleteAudit(id) {
  const response = await authorizedFetch(`/api/audits/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!response.ok) await readJson(response);
}

export async function saveReview(id, review) {
  return readJson(await authorizedFetch(`/api/audits/${encodeURIComponent(id)}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(review),
  }), responseShapes.review);
}

export async function getFindings(id, query, signal) {
  return readJson(await authorizedFetch("/api/audits/" + encodeURIComponent(id) + "/findings?" + query, { signal }), responseShapes.findings);
}

export async function reviewFinding(id, row, status) {
  return readJson(await authorizedFetch("/api/audits/" + encodeURIComponent(id) + "/findings/" + row + "/review", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }),
  }), responseShapes.review);
}
