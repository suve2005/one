
const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

// ======================================================
// API ENDPOINTS
// ======================================================

export const API_ENDPOINTS = {
  // GitHub authentication
  githubLogin: "/api/auth/github/login",
  githubCallback: "/api/auth/github/callback",
  githubMe: "/api/github/me",
  githubRepositories: "/api/github/repositories",
  githubConnection: "/api/github/connection",

  // Repository cloning
  triggerClone: "/api/clone/trigger",
  cloneProgress: id =>
    `/api/clone/progress/${encodeURIComponent(id)}`,

  // Projects
  projects: "/api/projects",
  project: id =>
    `/api/projects/${encodeURIComponent(id)}`,
  activeProject: "/api/projects/active",
  activateProject: id =>
    `/api/projects/${encodeURIComponent(id)}/activate`,

  // Agents
  agents: "/api/agents",
  agent: id =>
    `/api/agents/${encodeURIComponent(id)}`,

  // Skills
  skills: "/api/skills",
  skill: id =>
    `/api/skills/${encodeURIComponent(id)}`,
  skillDomains: "/api/skills/domains",
    // AI ENGINE
  engineProviders: "/api/engine/providers",

  engineProviderModels: providerId =>
    `/api/engine/providers/${encodeURIComponent(providerId)}/models`,

  engineCredentials: "/api/engine/credentials",

  engineCredential: id =>
    `/api/engine/credentials/${encodeURIComponent(id)}`,

  engineCredentialTest: id =>
    `/api/engine/credentials/${encodeURIComponent(id)}/test`,

  projectEngineProfiles: id =>
    `/api/projects/${encodeURIComponent(id)}/engine/profiles`,

  projectEngineProfile: (projectId, profileId) =>
    `/api/projects/${encodeURIComponent(projectId)}/engine/profiles/${encodeURIComponent(profileId)}`,
  // Project configuration
  projectConfiguration: id =>
    `/api/projects/${encodeURIComponent(id)}/configuration`,

  projectAgents: id =>
    `/api/projects/${encodeURIComponent(id)}/agents`,

  projectSkills: id =>
    `/api/projects/${encodeURIComponent(id)}/skills`,

  validateConfiguration: id =>
    `/api/projects/${encodeURIComponent(id)}/configuration/validate`,

  // Engine connection
  projectEngine: id =>
    `/api/projects/${encodeURIComponent(id)}/engine`,

  testProjectEngine: id =>
    `/api/projects/${encodeURIComponent(id)}/engine/test`,

  // Automated project setup
  configureProject: id =>
    `/api/projects/${encodeURIComponent(id)}/configure`,

  configurationStatus: id =>
    `/api/projects/${encodeURIComponent(id)}/configure/status`,

  // Individual setup operations
  generateRuntimeConfig: id =>
    `/api/projects/${encodeURIComponent(id)}/configure/runtime`,

  generateProjectDocs: id =>
    `/api/projects/${encodeURIComponent(id)}/configure/documentation`,

  installProjectSkills: id =>
    `/api/projects/${encodeURIComponent(id)}/configure/skills/install`,

  // VS Code integration
  openProjectInVSCode: id =>
    `/api/projects/${encodeURIComponent(id)}/open-editor`
};


// ======================================================
// BASE REQUEST HANDLER
// ======================================================

async function request(path, options = {}) {
  let response;

  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      credentials: "include",
      ...options,

      headers: {
        ...(options.body !== undefined
          ? { "Content-Type": "application/json" }
          : {}),

        ...(options.headers || {})
      }
    });

  } catch {
    throw new Error(
      `Cannot reach backend at ${API_BASE_URL}. Check that FastAPI is running.`
    );
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;

    try {
      const body = await response.json();

      message =
        body.detail ||
        body.message ||
        body.error ||
        message;

    } catch {
      // Keep default error message.
    }

    throw new Error(
      typeof message === "string"
        ? message
        : JSON.stringify(message)
    );
  }

  if (response.status === 204) {
    return null;
  }

  const contentType =
    response.headers.get("content-type") || "";

  if (contentType.includes("application/json")) {
    return response.json();
  }

  return null;
}


// ======================================================
// API METHODS
// ======================================================

export const api = {

  // ----------------------------------------------------
  // GITHUB AUTHENTICATION
  // ----------------------------------------------------

  login: () =>
    window.location.assign(
      `${API_BASE_URL}${API_ENDPOINTS.githubLogin}`
    ),

  me: () =>
    request(API_ENDPOINTS.githubMe),

  repositories: () =>
    request(API_ENDPOINTS.githubRepositories),

  disconnect: () =>
    request(API_ENDPOINTS.githubConnection, {
      method: "DELETE"
    }),


  // ----------------------------------------------------
  // REPOSITORY CLONING
  // ----------------------------------------------------

  triggerClone: payload =>
    request(API_ENDPOINTS.triggerClone, {
      method: "POST",
      body: JSON.stringify(payload)
    }),

  cloneProgress: id =>
    request(API_ENDPOINTS.cloneProgress(id)),


  // ----------------------------------------------------
  // PROJECT MANAGEMENT
  // ----------------------------------------------------

  projects: () =>
    request(API_ENDPOINTS.projects),

  project: id =>
    request(API_ENDPOINTS.project(id)),

  activeProject: () =>
    request(API_ENDPOINTS.activeProject),

  activateProject: id =>
    request(API_ENDPOINTS.activateProject(id), {
      method: "POST"
    }),

  deleteProject: id =>
    request(API_ENDPOINTS.project(id), {
      method: "DELETE"
    }),

      // ----------------------------------------------------
  // AI ENGINE CONFIGURATION
  // ----------------------------------------------------

  engineProviders: () =>
    request(API_ENDPOINTS.engineProviders),

  engineProviderModels: providerId =>
    request(API_ENDPOINTS.engineProviderModels(providerId)),

  engineCredentials: () =>
    request(API_ENDPOINTS.engineCredentials),

  createEngineCredential: payload =>
    request(API_ENDPOINTS.engineCredentials, {
      method: "POST",
      body: JSON.stringify(payload)
    }),

  deleteEngineCredential: id =>
    request(API_ENDPOINTS.engineCredential(id), {
      method: "DELETE"
    }),

  testEngineCredential: id =>
    request(API_ENDPOINTS.engineCredentialTest(id), {
      method: "POST"
    }),

  projectEngineProfiles: projectId =>
    request(API_ENDPOINTS.projectEngineProfiles(projectId)),

  createProjectEngineProfile: (projectId, payload) =>
    request(API_ENDPOINTS.projectEngineProfiles(projectId), {
      method: "POST",
      body: JSON.stringify(payload)
    }),

  deleteProjectEngineProfile: (projectId, profileId) =>
    request(API_ENDPOINTS.projectEngineProfile(projectId, profileId), {
      method: "DELETE"
    }),
  // ----------------------------------------------------
  // AGENT LIBRARY
  // ----------------------------------------------------

  agents: () =>
    request(API_ENDPOINTS.agents),

  agent: id =>
    request(API_ENDPOINTS.agent(id)),


  // ----------------------------------------------------
  // SKILLS LIBRARY
  // ----------------------------------------------------

  skills: () =>
    request(API_ENDPOINTS.skills),

  skill: id =>
    request(API_ENDPOINTS.skill(id)),

  skillDomains: () =>
    request(API_ENDPOINTS.skillDomains),


  // ----------------------------------------------------
  // PROJECT CONFIGURATION
  // ----------------------------------------------------

  projectConfiguration: id =>
    request(API_ENDPOINTS.projectConfiguration(id)),

  saveProjectAgents: (id, payload) =>
    request(API_ENDPOINTS.projectAgents(id), {
      method: "PUT",
      body: JSON.stringify(payload)
    }),

  saveProjectSkills: (id, payload) =>
    request(API_ENDPOINTS.projectSkills(id), {
      method: "PUT",
      body: JSON.stringify(payload)
    }),

  validateConfiguration: (id, payload = {}) =>
    request(API_ENDPOINTS.validateConfiguration(id), {
      method: "POST",
      body: JSON.stringify(payload)
    }),


  // ----------------------------------------------------
  // ENGINE CONNECTION
  // ----------------------------------------------------

  projectEngine: id =>
    request(API_ENDPOINTS.projectEngine(id)),

  saveProjectEngine: (id, payload) =>
    request(API_ENDPOINTS.projectEngine(id), {
      method: "PUT",
      body: JSON.stringify(payload)
    }),

  testProjectEngine: (id, payload = {}) =>
    request(API_ENDPOINTS.testProjectEngine(id), {
      method: "POST",
      body: JSON.stringify(payload)
    }),


  // ----------------------------------------------------
  // AUTOMATED PROJECT SETUP
  // ----------------------------------------------------

  configureProject: (id, payload = {}) =>
    request(API_ENDPOINTS.configureProject(id), {
      method: "POST",
      body: JSON.stringify(payload)
    }),

  configurationStatus: id =>
    request(API_ENDPOINTS.configurationStatus(id)),


  // ----------------------------------------------------
  // RUNTIME CONFIGURATION
  // ----------------------------------------------------

  generateRuntimeConfig: (id, payload = {}) =>
    request(API_ENDPOINTS.generateRuntimeConfig(id), {
      method: "POST",
      body: JSON.stringify(payload)
    }),


  // ----------------------------------------------------
  // DOCUMENTATION GENERATION
  // ----------------------------------------------------

  generateProjectDocs: (id, payload = {}) =>
    request(API_ENDPOINTS.generateProjectDocs(id), {
      method: "POST",
      body: JSON.stringify(payload)
    }),


  // ----------------------------------------------------
  // SKILL INSTALLATION
  // ----------------------------------------------------

  installProjectSkills: (id, payload = {}) =>
    request(API_ENDPOINTS.installProjectSkills(id), {
      method: "POST",
      body: JSON.stringify(payload)
    }),


  // ----------------------------------------------------
  // VS CODE INTEGRATION
  // ----------------------------------------------------

  openProjectInVSCode: id =>
    request(API_ENDPOINTS.openProjectInVSCode(id), {
      method: "POST"
    })

};


// ======================================================
// RESPONSE HELPERS
// ======================================================

export function unwrapList(data, keys = []) {
  if (Array.isArray(data)) {
    return data;
  }

  for (const key of keys) {
    if (Array.isArray(data?.[key])) {
      return data[key];
    }
  }

  if (Array.isArray(data?.data)) {
    return data.data;
  }

  return [];
}


// ======================================================
// REPOSITORY NORMALIZATION
// ======================================================

export function normalizeRepository(repo) {
  const fullName =
    repo.full_name ||
    repo.fullName ||
    `${repo.owner?.login || repo.owner || ""}/${repo.name || repo.repository_name || ""}`;

  return {
    ...repo,

    id:
      repo.id ??
      repo.node_id ??
      fullName,

    name:
      repo.name ||
      repo.repository_name ||
      fullName.split("/").pop() ||
      "Repository",

    owner:
      repo.owner?.login ||
      repo.owner ||
      fullName.split("/")[0] ||
      "",

    description:
      repo.description ||
      "No description provided",

    visibility:
      repo.private === true ||
      String(repo.visibility).toLowerCase() === "private"
        ? "Private"
        : "Public",

    language:
      repo.language ||
      "Not specified",

    branch:
      repo.default_branch ||
      repo.defaultBranch ||
      repo.branch ||
      "main",

    updated:
      repo.updated_at
        ? `Updated ${new Date(repo.updated_at).toLocaleDateString()}`
        : "Recently updated",

    stars:
      repo.stargazers_count ??
      repo.stars ??
      0,

    full_name: fullName
  };
}
