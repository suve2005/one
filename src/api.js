const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

export const API_ENDPOINTS = {
  githubLogin: "/api/auth/github/login",
  githubCallback: "/api/auth/github/callback",
  githubMe: "/api/github/me",
  githubRepositories: "/api/github/repositories",
  triggerClone: "/api/clone/trigger",
  projects: "/api/projects",
  project: (id) => `/api/projects/${encodeURIComponent(id)}`,
  cloneProgress: (id) => `/api/clone/progress/${encodeURIComponent(id)}`,
  githubConnection: "/api/github/connection"
};

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      credentials: "include",
      ...options,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {})
      }
    });
  } catch {
    throw new Error(`Cannot reach the backend at ${API_BASE_URL}. Check that FastAPI is running and VITE_API_BASE_URL is correct.`);
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = body.detail || body.message || body.error || message;
    } catch {}
    throw new Error(message);
  }

  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) return response.json();
  return null;
}

export const api = {
  // The backend owns the OAuth redirect and callback. The callback should
  // redirect the browser back to the frontend after establishing its session.
  login: () => window.location.assign(`${API_BASE_URL}${API_ENDPOINTS.githubLogin}`),
  me: () => request(API_ENDPOINTS.githubMe),
  repositories: () => request(API_ENDPOINTS.githubRepositories),
  disconnect: () => request(API_ENDPOINTS.githubConnection, { method: "DELETE" }),
  triggerClone: (payload) => request(API_ENDPOINTS.triggerClone, {
    method: "POST",
    body: JSON.stringify(payload)
  }),
  projects: () => request(API_ENDPOINTS.projects),
  project: (id) => request(API_ENDPOINTS.project(id)),
  cloneProgress: (id) => request(API_ENDPOINTS.cloneProgress(id))
};

export function unwrapList(data, keys = []) {
  if (Array.isArray(data)) return data;
  for (const key of keys) if (Array.isArray(data?.[key])) return data[key];
  return [];
}

export function normalizeRepository(repo) {
  const fullName = repo.full_name || repo.fullName || `${repo.owner?.login || repo.owner || ""}/${repo.name || repo.repository_name || ""}`;
  return {
    ...repo,
    id: repo.id ?? repo.node_id ?? fullName,
    name: repo.name || repo.repository_name || fullName.split("/").pop() || "Repository",
    owner: repo.owner?.login || repo.owner || fullName.split("/")[0] || "",
    description: repo.description || "No description provided",
    visibility: (repo.private === true || String(repo.visibility).toLowerCase() === "private") ? "Private" : "Public",
    language: repo.language || "Not specified",
    branch: repo.default_branch || repo.defaultBranch || repo.branch || "main",
    updated: repo.updated_at ? `Updated ${new Date(repo.updated_at).toLocaleDateString()}` : "Recently updated",
    stars: repo.stargazers_count ?? repo.stars ?? 0,
    full_name: fullName
  };
}
