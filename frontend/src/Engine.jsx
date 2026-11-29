
import { useEffect, useMemo, useState } from "react";
import {
  Cpu,
  Bot,
  ShieldCheck,
  KeyRound,
  Eye,
  EyeOff,
  Check,
  AlertCircle,
  Info,
  Layers,
  Settings2,
  LockKeyhole,
  RefreshCw,
  Search,
  X,
  Plus,
  Trash2,
  Save,
  ChevronDown,
  Server
} from "lucide-react";

import { api, unwrapList } from "./api";
import "./styles.css";

const EMPTY_PROFILE = {
  name: "",
  scope: "project",
  provider_id: "",
  model_id: "",
  credential_id: "",
  base_url: "",
  temperature: 0.7,
  top_p: 1,
  max_tokens: 4096
};

function agentId(agent, index) {
  return String(
    agent.id ??
    agent.agent_id ??
    agent.name ??
    agent.agent_name ??
    `agent-${index}`
  );
}

function agentName(agent) {
  return (
    agent.name ||
    agent.agent_name ||
    agent.display_name ||
    "Unnamed Agent"
  );
}

function agentDescription(agent) {
  return (
    agent.description ||
    agent.details ||
    "Configure this agent's engine."
  );
}

function Field({ label, hint, children }) {
  return (
    <div className="engine-field">
      <label>{label}</label>
      {children}
      {hint && (
        <p className="engine-security-hint">{hint}</p>
      )}
    </div>
  );
}

function Select({ value, onChange, children, ...props }) {
  return (
    <div className="engine-select-wrap">
      <select
        value={value ?? ""}
        onChange={event => onChange(event.target.value)}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}

function CredentialInput({
  value,
  onChange,
  show,
  onToggle
}) {
  return (
    <div className="engine-password-wrap">
      <KeyRound size={16} />

      <input
        type={show ? "text" : "password"}
        autoComplete="new-password"
        value={value}
        onChange={event => onChange(event.target.value)}
        placeholder="Enter API key"
      />

      <button
        type="button"
        onClick={onToggle}
        aria-label={show ? "Hide API key" : "Show API key"}
      >
        {show ? <EyeOff size={17} /> : <Eye size={17} />}
      </button>
    </div>
  );
}

export default function Engine({
  projects = [],
  onNavigate
}) {
  const [mode, setMode] = useState("shared");

  const [providers, setProviders] = useState([]);
  const [models, setModels] = useState({});

  const [profiles, setProfiles] = useState([]);
  const [credentials, setCredentials] = useState([]);
  const [agents, setAgents] = useState([]);

  const [assignments, setAssignments] = useState({});
  const [sharedProfileId, setSharedProfileId] = useState("");

  const [selectedProject, setSelectedProject] = useState("");

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [providersLoading, setProvidersLoading] = useState(true);
  const [modelsLoading, setModelsLoading] = useState(false);

  const [agentError, setAgentError] = useState("");
  const [error, setError] = useState("");

  const [notice, setNotice] = useState("");
  const [noticeType, setNoticeType] = useState("info");

  const [draft, setDraft] = useState(null);

  const [credentialName, setCredentialName] = useState("");
  const [credentialProvider, setCredentialProvider] = useState("");
  const [credentialValue, setCredentialValue] = useState("");
  const [showCredential, setShowCredential] = useState(false);

  const [credentialSectionOpen, setCredentialSectionOpen] = useState(true);
  const [agentSearch, setAgentSearch] = useState("");

  // ----------------------------------------------------
  // PROJECT OPTIONS
  // ----------------------------------------------------

  const projectOptions = useMemo(() => {
    return (Array.isArray(projects) ? projects : [])
      .map(project => ({
        id: String(
          project.id ??
          project.project_id ??
          ""
        ),
        name:
          project.name ||
          project.project_name ||
          project.repository_name ||
          "Unnamed project"
      }))
      .filter(project => project.id);
  }, [projects]);

  const selectedProjectData = projectOptions.find(
    project => project.id === selectedProject
  );

  const showNotice = (message, type = "info") => {
    setNotice(message);
    setNoticeType(type);
  };

  // ----------------------------------------------------
  // INITIAL DATA
  // ----------------------------------------------------

  useEffect(() => {
    if (!selectedProject && projectOptions.length > 0) {
      setSelectedProject(projectOptions[0].id);
    }
  }, [projectOptions, selectedProject]);

  useEffect(() => {
    let cancelled = false;

    async function loadProviders() {
      setProvidersLoading(true);

      try {
        const result = await api.engineProviders();

        const items = unwrapList(
          result,
          ["providers", "items", "data"]
        );

        if (!cancelled) {
          const normalized = items.map(provider => ({
            ...provider,
            id: String(provider.id ?? provider.provider_id ?? "")
          })).filter(provider => provider.id);

          setProviders(normalized);

          if (normalized.length > 0) {
            setCredentialProvider(current =>
              current || normalized.find(
                provider => provider.requires_api_key
              )?.id || normalized[0].id
            );
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err.message || "Unable to load providers."
          );
        }
      } finally {
        if (!cancelled) {
          setProvidersLoading(false);
        }
      }
    }

    async function loadCredentials() {
      try {
        const result = await api.engineCredentials();

        if (!cancelled) {
          setCredentials(
            unwrapList(result, [
              "credentials",
              "items",
              "data"
            ])
          );
        }
      } catch (err) {
        if (!cancelled) {
          setError(current =>
            current || err.message || "Unable to load credentials."
          );
        }
      }
    }

    async function loadAgents() {
      try {
        const result = await api.agents();

        if (!cancelled) {
          setAgents(
            unwrapList(result, [
              "agents",
              "items",
              "data"
            ])
          );
          setAgentError("");
        }
      } catch (err) {
        if (!cancelled) {
          setAgents([]);
          setAgentError(
            err.message || "Unable to load agents."
          );
        }
      }
    }

    loadProviders();
    loadCredentials();
    loadAgents();

    return () => {
      cancelled = true;
    };
  }, []);

  // ----------------------------------------------------
  // PROJECT CONFIGURATION
  // ----------------------------------------------------

  const loadProjectData = async () => {
    if (!selectedProject) {
      setProfiles([]);
      setAssignments({});
      setSharedProfileId("");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const [
        profileResult,
        configResult
      ] = await Promise.all([
        api.projectEngineProfiles(selectedProject),
        api.projectEngine(selectedProject)
      ]);

      const loadedProfiles = unwrapList(
        profileResult,
        ["profiles", "items", "data"]
      );

      setProfiles(loadedProfiles);

      setMode(configResult.mode || "shared");

      setSharedProfileId(
        configResult.shared_profile_id != null
          ? String(configResult.shared_profile_id)
          : ""
      );

      const nextAssignments = {};

      (configResult.assignments || []).forEach(item => {
        nextAssignments[String(item.agent_id)] = {
          profileId: String(item.engine_profile_id ?? "")
        };
      });

      setAssignments(nextAssignments);

      const uniqueProviderIds = [
        ...new Set(
          loadedProfiles
            .map(profile => String(profile.provider_id ?? ""))
            .filter(Boolean)
        )
      ];

      const modelResults = await Promise.all(
        uniqueProviderIds.map(async providerId => {
          try {
            const result = await api.engineProviderModels(providerId);

            return {
              providerId,
              items: unwrapList(result, [
                "models",
                "items",
                "data"
              ])
            };
          } catch {
            return {
              providerId,
              items: []
            };
          }
        })
      );

      const modelMap = {};

      modelResults.forEach(result => {
        modelMap[result.providerId] = result.items;
      });

      setModels(current => ({
        ...current,
        ...modelMap
      }));

    } catch (err) {
      setError(
        err.message ||
        "Unable to load project engine configuration."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjectData();
  }, [selectedProject]);

  // ----------------------------------------------------
  // PROVIDER MODELS
  // ----------------------------------------------------

  const loadModels = async providerId => {
    if (!providerId) return [];

    const normalizedId = String(providerId);

    setModelsLoading(true);

    try {
      const result = await api.engineProviderModels(
        normalizedId
      );

      const items = unwrapList(
        result,
        ["models", "items", "data"]
      );

      setModels(current => ({
        ...current,
        [normalizedId]: items
      }));

      return items;
    } catch (err) {
      showNotice(
        err.message || "Unable to load provider models.",
        "error"
      );

      return [];
    } finally {
      setModelsLoading(false);
    }
  };

  // ----------------------------------------------------
  // PROFILE MANAGEMENT
  // ----------------------------------------------------

  const startNewProfile = async () => {
    const providerId = providers[0]?.id
      ? String(providers[0].id)
      : "";

    // Open the form immediately.
    // A project is only required when saving.
    setDraft({
      ...EMPTY_PROFILE,
      provider_id: providerId,
      model_id: ""
    });

    setNotice("");
    setError("");

    if (providerId) {
      const items = await loadModels(providerId);

      setDraft(current => {
        if (!current) return current;

        // Do not overwrite a provider the user has already changed.
        if (current.provider_id !== providerId) {
          return current;
        }

        return {
          ...current,
          model_id: String(items[0]?.id ?? "")
        };
      });
    }
  };

  const updateDraft = async (field, value) => {
    if (field === "provider_id") {
      const providerId = String(value);

      setDraft(current => ({
        ...current,
        provider_id: providerId,
        model_id: "",
        credential_id: "",
        base_url: ""
      }));

      const items = await loadModels(providerId);

      setDraft(current => {
        if (!current || current.provider_id !== providerId) {
          return current;
        }

        return {
          ...current,
          model_id: String(items[0]?.id ?? "")
        };
      });

      return;
    }

    setDraft(current => {
      if (!current) return current;

      return {
        ...current,
        [field]: value
      };
    });
  };

  const saveProfile = async () => {
    if (!draft) return;

    if (!selectedProject) {
      showNotice(
        "Select a project before saving the profile.",
        "warning"
      );
      return;
    }

    if (
      !draft.name.trim() ||
      !draft.provider_id ||
      !draft.model_id
    ) {
      showNotice(
        "Complete the profile name, provider and model.",
        "warning"
      );
      return;
    }

    setSaving(true);

    try {
      const payload = {
        ...draft,
        provider_id: String(draft.provider_id),
        model_id: String(draft.model_id),
        credential_id: draft.credential_id
          ? String(draft.credential_id)
          : null,
        base_url: draft.base_url.trim() || null,
        temperature: Number(draft.temperature),
        top_p: Number(draft.top_p),
        max_tokens: Number(draft.max_tokens)
      };

      const created = await api.createProjectEngineProfile(
        selectedProject,
        payload
      );

      setProfiles(current => [
        ...current,
        created
      ]);

      setDraft(null);

      showNotice(
        "Engine profile saved successfully.",
        "success"
      );

    } catch (err) {
      showNotice(
        err.message || "Unable to save profile.",
        "error"
      );
    } finally {
      setSaving(false);
    }
  };

  const removeProfile = async profileId => {
    if (!selectedProject) {
      showNotice("Select a project first.", "warning");
      return;
    }

    if (!window.confirm("Delete this engine profile?")) {
      return;
    }

    try {
      await api.deleteProjectEngineProfile(
        selectedProject,
        profileId
      );

      setProfiles(current =>
        current.filter(item =>
          String(item.id) !== String(profileId)
        )
      );

      if (String(sharedProfileId) === String(profileId)) {
        setSharedProfileId("");
      }

      setAssignments(current => {
        const next = { ...current };

        Object.keys(next).forEach(id => {
          if (
            String(next[id]?.profileId) === String(profileId)
          ) {
            next[id] = { profileId: "" };
          }
        });

        return next;
      });

      showNotice("Profile deleted.", "success");

    } catch (err) {
      showNotice(
        err.message || "Unable to delete profile.",
        "error"
      );
    }
  };

  // ----------------------------------------------------
  // CREDENTIAL MANAGEMENT
  // ----------------------------------------------------

  const addCredential = async () => {
    if (
      !credentialName.trim() ||
      !credentialProvider ||
      !credentialValue.trim()
    ) {
      showNotice(
        "Enter a credential name, provider and API key.",
        "warning"
      );
      return;
    }

    try {
      const created = await api.createEngineCredential({
        label: credentialName.trim(),
        provider_id: credentialProvider,
        api_key: credentialValue
      });

      setCredentials(current => [
        ...current,
        created
      ]);

      setCredentialName("");
      setCredentialValue("");
      setShowCredential(false);

      showNotice(
        "Credential saved through the backend credential store.",
        "success"
      );

    } catch (err) {
      showNotice(
        err.message || "Unable to save credential.",
        "error"
      );
    }
  };

  const removeCredential = async id => {
    if (!window.confirm("Delete this saved credential?")) {
      return;
    }

    try {
      await api.deleteEngineCredential(id);

      setCredentials(current =>
        current.filter(item =>
          String(item.id) !== String(id)
        )
      );

      showNotice("Credential deleted.", "success");

    } catch (err) {
      showNotice(
        err.message || "Unable to delete credential.",
        "error"
      );
    }
  };

  const testCredential = async id => {
    setTesting(true);

    try {
      const result = await api.testEngineCredential(id);

      showNotice(
        result.message ||
        "Credential connection test completed.",
        "success"
      );

    } catch (err) {
      showNotice(
        err.message || "Credential test failed.",
        "error"
      );
    } finally {
      setTesting(false);
    }
  };

  // ----------------------------------------------------
  // SAVE CONFIGURATION
  // ----------------------------------------------------

  const saveConfiguration = async () => {
    if (!selectedProject) {
      showNotice("Select a project first.", "warning");
      return;
    }

    if (!profiles.length) {
      showNotice(
        "Create at least one engine profile first.",
        "warning"
      );
      return;
    }

    const payload = {
      mode
    };

    if (mode === "shared") {
      if (!sharedProfileId) {
        showNotice(
          "Select a shared engine profile.",
          "warning"
        );
        return;
      }

      payload.shared_profile_id = sharedProfileId;

    } else {
      if (agentError) {
        showNotice(
          "Agent data could not be loaded. Fix the agent API before saving individual assignments.",
          "error"
        );
        return;
      }

      const missing = agents.filter((agent, index) => {
        const id = agentId(agent, index);

        return !assignments[id]?.profileId;
      });

      if (missing.length) {
        showNotice(
          `${missing.length} agent(s) still need an engine profile.`,
          "warning"
        );
        return;
      }

      payload.assignments = agents.map((agent, index) => ({
        agent_id: agentId(agent, index),
        engine_profile_id:
          assignments[agentId(agent, index)].profileId
      }));
    }

    setSaving(true);

    try {
      await api.saveProjectEngine(
        selectedProject,
        payload
      );

      showNotice(
        "Engine configuration saved successfully.",
        "success"
      );

      await loadProjectData();

    } catch (err) {
      showNotice(
        err.message || "Unable to save engine configuration.",
        "error"
      );
    } finally {
      setSaving(false);
    }
  };

  // ----------------------------------------------------
  // CONNECTION TEST
  // ----------------------------------------------------

  const testConnection = async () => {
    if (!selectedProject) {
      showNotice("Select a project first.", "warning");
      return;
    }

    if (!profiles.length) {
      showNotice(
        "Create an engine profile first.",
        "warning"
      );
      return;
    }

    if (mode === "shared" && !sharedProfileId) {
      showNotice(
        "Select a shared profile before testing.",
        "warning"
      );
      return;
    }

    setTesting(true);

    try {
      const profileId = mode === "shared"
        ? sharedProfileId
        : agents.length
          ? assignments[
              agentId(agents[0], 0)
            ]?.profileId
          : null;

      if (!profileId) {
        showNotice(
          "Select an engine profile to test.",
          "warning"
        );
        return;
      }

      const result = await api.testProjectEngine(
        selectedProject,
        {
          profile_id: profileId
        }
      );

      showNotice(
        result.message ||
        "Provider connection test completed successfully.",
        "success"
      );

    } catch (err) {
      showNotice(
        err.message || "Connection test failed.",
        "error"
      );
    } finally {
      setTesting(false);
    }
  };

  // ----------------------------------------------------
  // DERIVED DATA
  // ----------------------------------------------------

  const filteredAgents = useMemo(() => {
    const query = agentSearch.trim().toLowerCase();

    if (!query) return agents;

    return agents.filter(agent =>
      agentName(agent).toLowerCase().includes(query) ||
      agentDescription(agent).toLowerCase().includes(query)
    );
  }, [agents, agentSearch]);

  const selectedSharedProfile = profiles.find(
    profile =>
      String(profile.id) === String(sharedProfileId)
  );

  const configuredCount = mode === "shared"
    ? (selectedSharedProfile ? agents.length : 0)
    : agents.filter((agent, index) =>
        Boolean(
          assignments[agentId(agent, index)]?.profileId
        )
      ).length;

  const missingCount = Math.max(
    0,
    agents.length - configuredCount
  );

  const currentProviderModels = draft
    ? models[String(draft.provider_id)] || []
    : [];

  // ----------------------------------------------------
  // UI
  // ----------------------------------------------------

  return (
    <div className="engine-page">

      {/* PAGE HEADING */}

      <div className="engine-heading">
        <div>
          <div className="engine-eyebrow">
            AI WORKSPACE SETTINGS
          </div>

          <h1>AI Engine Configuration</h1>

          <p>
            Manage reusable engine profiles, provider credentials
            and agent assignments.
          </p>
        </div>

        <div className="engine-heading-icon">
          <Cpu size={25} />
        </div>
      </div>

      {error && (
        <div className="engine-inline-warning">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {/* PROJECT */}

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon">
            <Layers size={19} />
          </div>

          <div>
            <h2>Project</h2>
            <p>
              Select the project whose engine configuration
              you are managing.
            </p>
          </div>
        </div>

        <Field label="PROJECT">
          <Select
            value={selectedProject}
            onChange={value => {
              setSelectedProject(value);
              setDraft(null);
            }}
          >
            <option value="">Select a project</option>

            {projectOptions.map(project => (
              <option
                key={project.id}
                value={project.id}
              >
                {project.name}
              </option>
            ))}
          </Select>
        </Field>

        {projectOptions.length === 0 && (
          <p className="engine-security-hint">
            No projects are currently available. You can still
            open and prepare a profile, but you must select a
            project before saving it.
          </p>
        )}

        {selectedProjectData && (
          <p className="engine-security-hint">
            Selected project: {selectedProjectData.name}
          </p>
        )}
      </section>

      {/* ASSIGNMENT MODE */}

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon">
            <Settings2 size={19} />
          </div>

          <div>
            <h2>Assignment mode</h2>
            <p>
              Choose whether all agents share one profile
              or use individual profiles.
            </p>
          </div>
        </div>

        <div
          className="engine-mode-toggle"
          role="tablist"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === "shared"}
            onClick={() => setMode("shared")}
          >
            <Layers size={18} />
            Shared Models

            {mode === "shared" && (
              <Check size={15} />
            )}
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={mode === "individual"}
            onClick={() => setMode("individual")}
          >
            <Bot size={18} />
            Individual Models

            {mode === "individual" && (
              <Check size={15} />
            )}
          </button>
        </div>
      </section>

      {/* ENGINE PROFILES */}

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon">
            <Server size={19} />
          </div>

          <div>
            <h2>Engine profiles</h2>
            <p>
              Manage profiles stored in the backend.
            </p>
          </div>

          <button
            type="button"
            className="engine-secondary-button"
            onClick={startNewProfile}
          >
            <Plus size={15} />
            Add profile
          </button>
        </div>

        {loading && (
          <div className="engine-loading">
            <RefreshCw
              className="engine-spin"
              size={19}
            />
            Loading project configuration...
          </div>
        )}

        {!loading &&
          profiles.length === 0 &&
          !draft && (
            <div className="engine-empty">
              <Cpu size={25} />
              <strong>No saved engine profiles</strong>
              <p>
                Create a profile to begin configuring your project.
              </p>
            </div>
          )}

        {profiles.map(profile => (
          <article
            className="engine-agent-item"
            key={profile.id}
          >
            <div className="engine-agent-top">
              <div className="engine-agent-avatar">
                <Cpu size={19} />
              </div>

              <div className="engine-agent-info">
                <strong>{profile.name}</strong>
                <span>
                  {profile.provider_id} · {profile.model_id}
                </span>
              </div>

              <span className="engine-agent-status">
                Saved profile
              </span>
            </div>

            <div className="engine-agent-engine-selection">
              <Field label="SCOPE">
                <input
                  value={profile.scope || ""}
                  readOnly
                />
              </Field>

              <Field label="PROVIDER">
                <input
                  value={profile.provider_id || ""}
                  readOnly
                />
              </Field>

              <Field label="MODEL">
                <input
                  value={profile.model_id || ""}
                  readOnly
                />
              </Field>

              <Field label="CREDENTIAL">
                <input
                  value={
                    profile.credential_id
                      ? "Credential selected"
                      : "No credential"
                  }
                  readOnly
                />
              </Field>
            </div>

            <div className="engine-actions">
              {mode === "shared" && (
                <button
                  type="button"
                  className="engine-secondary-button"
                  onClick={() =>
                    setSharedProfileId(String(profile.id))
                  }
                >
                  <Layers size={15} />

                  {String(sharedProfileId) === String(profile.id)
                    ? "Selected for shared mode"
                    : "Use as shared engine"}
                </button>
              )}

              <button
                type="button"
                className="engine-secondary-button"
                onClick={() => removeProfile(profile.id)}
              >
                <Trash2 size={15} />
                Remove profile
              </button>
            </div>
          </article>
        ))}

        {/* NEW PROFILE FORM */}

        {draft && (
          <article className="engine-agent-item">
            <div className="engine-agent-top">
              <div className="engine-agent-avatar">
                <Plus size={19} />
              </div>

              <div className="engine-agent-info">
                <strong>New engine profile</strong>
                <span>
                  Configure and save this profile.
                </span>
              </div>
            </div>

            {!selectedProject && (
              <p className="engine-security-hint">
                Select a project above before saving this profile.
              </p>
            )}

            {providersLoading ? (
              <div className="engine-loading">
                <RefreshCw
                  className="engine-spin"
                  size={17}
                />
                Loading available providers...
              </div>
            ) : providers.length === 0 ? (
              <div className="engine-inline-warning">
                <AlertCircle size={17} />
                <span>
                  No providers are available. Check the provider
                  API before creating a profile.
                </span>
              </div>
            ) : (
              <>
                <div className="engine-agent-engine-selection">

                  <Field label="PROFILE NAME">
                    <input
                      value={draft.name}
                      onChange={event =>
                        updateDraft("name", event.target.value)
                      }
                      placeholder="e.g. Main OpenAI Engine"
                    />
                  </Field>

                  <Field label="SCOPE">
                    <Select
                      value={draft.scope}
                      onChange={value =>
                        updateDraft("scope", value)
                      }
                    >
                      <option value="project">
                        Project
                      </option>
                      <option value="user">
                        User reusable
                      </option>
                    </Select>
                  </Field>

                  <Field label="PROVIDER">
                    <Select
                      value={draft.provider_id}
                      onChange={value =>
                        updateDraft("provider_id", value)
                      }
                    >
                      <option value="">
                        Select provider
                      </option>

                      {providers.map(provider => (
                        <option
                          key={provider.id}
                          value={provider.id}
                        >
                          {provider.name}
                        </option>
                      ))}
                    </Select>
                  </Field>

                  <Field label="MODEL">
                    <Select
                      value={draft.model_id}
                      onChange={value =>
                        updateDraft("model_id", value)
                      }
                      disabled={
                        !draft.provider_id ||
                        modelsLoading ||
                        currentProviderModels.length === 0
                      }
                    >
                      <option value="">
                        {modelsLoading
                          ? "Loading models..."
                          : "Select model"}
                      </option>

                      {currentProviderModels.map(model => (
                        <option
                          key={model.id}
                          value={String(model.id)}
                        >
                          {model.name}
                        </option>
                      ))}
                    </Select>

                    {draft.provider_id &&
                      !modelsLoading &&
                      currentProviderModels.length === 0 && (
                        <p className="engine-security-hint">
                          No models returned for this provider.
                        </p>
                      )}
                  </Field>

                  <Field label="CREDENTIAL">
                    <Select
                      value={draft.credential_id}
                      onChange={value =>
                        updateDraft("credential_id", value)
                      }
                    >
                      <option value="">
                        Select credential
                      </option>

                      {credentials
                        .filter(item =>
                          String(item.provider_id) ===
                          String(draft.provider_id)
                        )
                        .map(item => (
                          <option
                            key={item.id}
                            value={String(item.id)}
                          >
                            {item.label}
                          </option>
                        ))}
                    </Select>
                  </Field>

                  <Field label="BASE URL (OPTIONAL)">
                    <input
                      value={draft.base_url}
                      onChange={event =>
                        updateDraft("base_url", event.target.value)
                      }
                      placeholder="http://localhost:11434"
                    />
                  </Field>

                  <Field
                    label={`TEMPERATURE · ${draft.temperature}`}
                  >
                    <input
                      type="range"
                      min="0"
                      max="2"
                      step="0.1"
                      value={draft.temperature}
                      onChange={event =>
                        updateDraft(
                          "temperature",
                          Number(event.target.value)
                        )
                      }
                    />
                  </Field>

                  <Field label={`TOP P · ${draft.top_p}`}>
                    <input
                      type="range"
                      min="0"
                      max="1"
                      step="0.05"
                      value={draft.top_p}
                      onChange={event =>
                        updateDraft(
                          "top_p",
                          Number(event.target.value)
                        )
                      }
                    />
                  </Field>

                  <Field label="MAX OUTPUT TOKENS">
                    <input
                      type="number"
                      min="1"
                      max="200000"
                      value={draft.max_tokens}
                      onChange={event =>
                        updateDraft(
                          "max_tokens",
                          Number(event.target.value)
                        )
                      }
                    />
                  </Field>
                </div>

                <p className="engine-security-hint">
                  API-key providers require a saved credential.
                  Ollama can use a custom local base URL.
                </p>
              </>
            )}

            <div className="engine-actions">
              <button
                type="button"
                className="engine-secondary-button"
                onClick={() => setDraft(null)}
              >
                Cancel
              </button>

              <button
                type="button"
                className="engine-save-button"
                disabled={
                  saving ||
                  providersLoading ||
                  providers.length === 0
                }
                onClick={saveProfile}
              >
                <Save size={16} />
                {saving ? "Saving..." : "Save profile"}
              </button>
            </div>
          </article>
        )}
      </section>

      {/* CREDENTIAL MANAGEMENT */}

      <section className="engine-card">
        <button
          type="button"
          className="engine-section-heading engine-section-toggle"
          onClick={() =>
            setCredentialSectionOpen(value => !value)
          }
        >
          <div className="engine-section-icon">
            <KeyRound size={19} />
          </div>

          <div>
            <h2>Credential management</h2>
            <p>
              Store and manage provider credentials through the backend.
            </p>
          </div>

          <ChevronDown
            size={18}
            style={{
              transform: credentialSectionOpen
                ? "rotate(180deg)"
                : "none"
            }}
          />
        </button>

        {credentialSectionOpen && (
          <>
            <div className="engine-divider" />

            <div className="engine-agent-engine-selection">
              <Field label="CREDENTIAL NAME">
                <input
                  value={credentialName}
                  onChange={event =>
                    setCredentialName(event.target.value)
                  }
                  placeholder="e.g. Personal OpenAI key"
                />
              </Field>

              <Field label="PROVIDER">
                <Select
                  value={credentialProvider}
                  onChange={setCredentialProvider}
                >
                  <option value="">
                    Select provider
                  </option>

                  {providers
                    .filter(provider => provider.requires_api_key)
                    .map(provider => (
                      <option
                        key={provider.id}
                        value={provider.id}
                      >
                        {provider.name}
                      </option>
                    ))}
                </Select>
              </Field>

              <Field label="API KEY">
                <CredentialInput
                  value={credentialValue}
                  onChange={setCredentialValue}
                  show={showCredential}
                  onToggle={() =>
                    setShowCredential(value => !value)
                  }
                />
              </Field>
            </div>

            <div className="engine-actions">
              <button
                type="button"
                className="engine-save-button"
                onClick={addCredential}
              >
                <Plus size={15} />
                Save credential
              </button>
            </div>

            {credentials.length === 0 ? (
              <div className="engine-empty">
                <KeyRound size={23} />
                <strong>No credentials saved</strong>
                <p>
                  Add a provider credential to use it in an engine profile.
                </p>
              </div>
            ) : (
              <div className="engine-agent-list">
                {credentials.map(credential => (
                  <article
                    className="engine-agent-item"
                    key={credential.id}
                  >
                    <div className="engine-agent-top">
                      <div className="engine-agent-avatar">
                        <LockKeyhole size={18} />
                      </div>

                      <div className="engine-agent-info">
                        <strong>{credential.label}</strong>
                        <span>
                          {credential.provider_id} · Ends in{" "}
                          {credential.secret_last_four || "****"}
                        </span>
                      </div>

                      <span className="engine-agent-status">
                        Saved
                      </span>
                    </div>

                    <div className="engine-actions">
                      <button
                        type="button"
                        className="engine-test-button"
                        disabled={testing}
                        onClick={() =>
                          testCredential(credential.id)
                        }
                      >
                        <ShieldCheck size={15} />
                        Test
                      </button>

                      <button
                        type="button"
                        className="engine-secondary-button"
                        onClick={() =>
                          removeCredential(credential.id)
                        }
                      >
                        <Trash2 size={15} />
                        Remove
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}

            <p className="engine-security-hint">
              Secret values are sent to the backend credential
              endpoint and are not retained in browser storage
              by this component.
            </p>
          </>
        )}
      </section>

      {/* SHARED ASSIGNMENT */}

      {mode === "shared" ? (
        <section className="engine-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Layers size={19} />
            </div>

            <div>
              <h2>Shared engine assignment</h2>
              <p>
                Choose one saved profile for all project agents.
              </p>
            </div>
          </div>

          <Field label="SHARED ENGINE PROFILE">
            <Select
              value={sharedProfileId}
              onChange={setSharedProfileId}
            >
              <option value="">
                Select a profile
              </option>

              {profiles.map(profile => (
                <option
                  key={profile.id}
                  value={String(profile.id)}
                >
                  {profile.name} · {profile.provider_id}
                </option>
              ))}
            </Select>
          </Field>

          <div className="engine-assignment-summary">
            <div className="engine-summary-icon">
              <Bot size={18} />
            </div>

            <div>
              <strong>Shared assignment summary</strong>
              <p>
                {agents.length} agents ·{" "}
                {selectedSharedProfile?.name || "No profile selected"}
              </p>
            </div>
          </div>
        </section>
      ) : (
        /* INDIVIDUAL ASSIGNMENTS */

        <section className="engine-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Bot size={19} />
            </div>

            <div>
              <h2>Individual agent assignments</h2>
              <p>
                Assign a saved profile to each available agent.
              </p>
            </div>
          </div>

          <div className="engine-agent-toolbar">
            <div className="engine-agent-search">
              <Search size={17} />

              <input
                value={agentSearch}
                onChange={event =>
                  setAgentSearch(event.target.value)
                }
                placeholder="Search agents..."
              />

              {agentSearch && (
                <button
                  type="button"
                  onClick={() => setAgentSearch("")}
                >
                  <X size={15} />
                </button>
              )}
            </div>

            <button
              type="button"
              className="engine-secondary-button"
              onClick={loadProjectData}
            >
              <RefreshCw size={15} />
              Refresh
            </button>
          </div>

          {agentError ? (
            <div className="engine-inline-warning">
              <AlertCircle size={17} />
              <span>
                Agent API unavailable: {agentError}
              </span>
            </div>
          ) : agents.length === 0 ? (
            <div className="engine-empty">
              <Bot size={25} />
              <strong>No agents available</strong>
              <p>
                Agent data must be available through the backend
                before assignments can be saved.
              </p>

              {onNavigate && (
                <button
                  type="button"
                  className="engine-secondary-button"
                  onClick={() => onNavigate("agents")}
                >
                  Open Agent Library
                </button>
              )}
            </div>
          ) : filteredAgents.length === 0 ? (
            <div className="engine-empty">
              <Search size={23} />
              <strong>No matching agents</strong>
              <p>Try a different search term.</p>
            </div>
          ) : (
            <div className="engine-agent-list">
              {filteredAgents.map(agent => {
                const index = agents.indexOf(agent);
                const id = agentId(agent, index);
                const selected =
                  assignments[id]?.profileId || "";

                return (
                  <article
                    className="engine-agent-item"
                    key={id}
                  >
                    <div className="engine-agent-top">
                      <div className="engine-agent-avatar">
                        <Bot size={19} />
                      </div>

                      <div className="engine-agent-info">
                        <strong>{agentName(agent)}</strong>
                        <span>{agentDescription(agent)}</span>
                      </div>
                    </div>

                    <Field label="ENGINE PROFILE">
                      <Select
                        value={selected}
                        onChange={value =>
                          setAssignments(current => ({
                            ...current,
                            [id]: {
                              profileId: value
                            }
                          }))
                        }
                      >
                        <option value="">
                          Select an engine profile
                        </option>

                        {profiles.map(profile => (
                          <option
                            key={profile.id}
                            value={String(profile.id)}
                          >
                            {profile.name} · {profile.provider_id}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* CONFIGURATION SUMMARY */}

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon">
            <ShieldCheck size={19} />
          </div>

          <div>
            <h2>Configuration summary</h2>
            <p>
              Review the current selections before saving.
            </p>
          </div>
        </div>

        <div className="engine-agent-engine-selection">
          <div className="engine-assignment-summary">
            <div className="engine-summary-icon">
              <Layers size={18} />
            </div>

            <div>
              <strong>Assignment mode</strong>
              <p>{mode}</p>
            </div>
          </div>

          <div className="engine-assignment-summary">
            <div className="engine-summary-icon">
              <Bot size={18} />
            </div>

            <div>
              <strong>Agents configured</strong>
              <p>
                {configuredCount} of {agents.length}
              </p>
            </div>
          </div>

          <div className="engine-assignment-summary">
            <div className="engine-summary-icon">
              <AlertCircle size={18} />
            </div>

            <div>
              <strong>Missing assignments</strong>
              <p>{missingCount}</p>
            </div>
          </div>

          <div className="engine-assignment-summary">
            <div className="engine-summary-icon">
              <Cpu size={18} />
            </div>

            <div>
              <strong>Available profiles</strong>
              <p>{profiles.length}</p>
            </div>
          </div>
        </div>
      </section>

      {/* SECURITY */}

      <section className="engine-security-card">
        <div className="engine-security-icon">
          <ShieldCheck size={21} />
        </div>

        <div>
          <h3>Credential security</h3>
          <p>
            Credentials are managed through the backend
            credential-store integration. Never enter
            production secrets into an untrusted environment.
          </p>
        </div>
      </section>

      {/* FINAL ACTIONS */}

      <div className="engine-actions">
        <button
          type="button"
          className="engine-test-button"
          disabled={testing || saving || loading}
          onClick={testConnection}
        >
          <ShieldCheck size={16} />
          {testing ? "Testing..." : "Test connection"}
        </button>

        <button
          type="button"
          className="engine-save-button"
          disabled={saving || loading}
          onClick={saveConfiguration}
        >
          <Save size={17} />
          {saving ? "Saving..." : "Validate & save"}
        </button>
      </div>

      {/* NOTICE */}

      {notice && (
        <div
          className={`engine-action-notice ${noticeType}`}
          role="status"
        >
          <Info size={17} />
          <span>{notice}</span>

          <button
            type="button"
            onClick={() => setNotice("")}
            aria-label="Dismiss notification"
          >
            ×
          </button>
        </div>
      )}

    </div>
  );
}
