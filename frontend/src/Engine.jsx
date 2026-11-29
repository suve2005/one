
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
  X
} from "lucide-react";

import { api, unwrapList } from "./api";
import "./styles.css";

/* =========================================
   PROVIDER AND MODEL CATALOGUE
========================================= */

const PROVIDERS = {
  OpenAI: {
    models: [
      "GPT-4.1",
      "GPT-4.1 mini",
      "GPT-4.1 nano",
      "GPT-4o",
      "GPT-4o mini",
      "o3",
      "o4-mini"
    ]
  },

  Anthropic: {
    models: [
      "Claude Opus 4",
      "Claude Sonnet 4",
      "Claude Sonnet 3.7",
      "Claude Haiku 3.5"
    ]
  },

  "Google Gemini": {
    models: [
      "Gemini 2.5 Pro",
      "Gemini 2.5 Flash",
      "Gemini 2.5 Flash-Lite",
      "Gemini 2.0 Flash"
    ]
  },

  xAI: {
    models: [
      "Grok 3",
      "Grok 3 Mini",
      "Grok 2"
    ]
  },

  DeepSeek: {
    models: [
      "DeepSeek V3",
      "DeepSeek R1",
      "DeepSeek Chat",
      "DeepSeek Reasoner"
    ]
  },

  Mistral: {
    models: [
      "Mistral Large",
      "Mistral Small",
      "Codestral",
      "Ministral 8B"
    ]
  },

  Groq: {
    models: [
      "Llama 3.3 70B",
      "Llama 3.1 8B",
      "DeepSeek R1 Distill",
      "Qwen 2.5"
    ]
  },

  Ollama: {
    models: [
      "Llama 3.3",
      "Llama 3.2",
      "Mistral",
      "Gemma 3",
      "Qwen 2.5",
      "DeepSeek R1"
    ]
  },

  OpenRouter: {
    models: [
      "OpenAI GPT-4o",
      "Anthropic Claude Sonnet",
      "Google Gemini Flash",
      "DeepSeek R1",
      "Meta Llama 3.3"
    ]
  }
};

const PROVIDER_NAMES = Object.keys(PROVIDERS);

/* =========================================
   AGENT HELPERS
========================================= */

function getAgentId(agent, index) {
  return String(
    agent.id ??
    agent.agent_id ??
    agent.name ??
    agent.agent_name ??
    `agent-${index}`
  );
}

function getAgentName(agent) {
  return (
    agent.name ||
    agent.agent_name ||
    agent.display_name ||
    "Unnamed Agent"
  );
}

function getAgentDescription(agent) {
  return (
    agent.description ||
    agent.details ||
    "Configure the AI engine for this agent."
  );
}

function getModels(provider) {
  return PROVIDERS[provider]?.models || [];
}

function createAssignment(provider = "OpenAI") {
  return {
    provider,
    model: getModels(provider)[0] || "",
    apiKey: "",
    showKey: false
  };
}

function getCredentialStatus(apiKey) {
  return apiKey?.trim()
    ? "Key entered · Not tested"
    : "Not configured";
}

/* =========================================
   MAIN ENGINE COMPONENT
========================================= */

export default function Engine({
  projects = [],
  onNavigate
}) {
  /* SHARED CONFIGURATION */

  const [mode, setMode] = useState("shared");

  const [provider, setProvider] = useState("OpenAI");

  const [model, setModel] = useState(
    getModels("OpenAI")[0]
  );

  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);

  /* INDIVIDUAL AGENT CONFIGURATION */

  const [agents, setAgents] = useState([]);
  const [assignments, setAssignments] = useState({});

  /* LOADING AND ERRORS */

  const [loadingAgents, setLoadingAgents] = useState(true);
  const [agentError, setAgentError] = useState("");

  /* PAGE STATE */

  const [notice, setNotice] = useState("");
  const [selectedProject, setSelectedProject] = useState("");
  const [agentSearch, setAgentSearch] = useState("");

  /* =========================================
     LOAD AGENTS
  ========================================= */

  useEffect(() => {
    let cancelled = false;

    async function loadAgents() {
      setLoadingAgents(true);
      setAgentError("");

      try {
        const result = await api.agents();

        const items = unwrapList(result, [
          "agents",
          "items",
          "data"
        ]);

        if (cancelled) return;

        setAgents(items);

        setAssignments(current => {
          const updated = { ...current };

          items.forEach((agent, index) => {
            const id = getAgentId(agent, index);

            if (!updated[id]) {
              updated[id] = createAssignment();
            }
          });

          return updated;
        });

      } catch (error) {
        if (!cancelled) {
          setAgentError(
            error?.message ||
            "Unable to load the available agents."
          );
        }
      } finally {
        if (!cancelled) {
          setLoadingAgents(false);
        }
      }
    }

    loadAgents();

    return () => {
      cancelled = true;
    };
  }, []);

  /* =========================================
     PROJECT OPTIONS
  ========================================= */

  const projectOptions = useMemo(() => {
    return projects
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

  /* =========================================
     AGENT SEARCH
  ========================================= */

  const filteredAgents = useMemo(() => {
    const search = agentSearch.trim().toLowerCase();

    if (!search) return agents;

    return agents.filter(agent => {
      const name = getAgentName(agent).toLowerCase();

      const description =
        getAgentDescription(agent).toLowerCase();

      return (
        name.includes(search) ||
        description.includes(search)
      );
    });
  }, [agents, agentSearch]);

  /* =========================================
     SHARED PROVIDER SELECTION
  ========================================= */

  const handleProviderChange = value => {
    setProvider(value);

    // Automatically select the first model
    // belonging to the selected provider.
    setModel(getModels(value)[0] || "");
  };

  /* =========================================
     INDIVIDUAL PROVIDER AND MODEL SELECTION
  ========================================= */

  const updateAssignment = (id, field, value) => {
    setAssignments(current => {
      const existing =
        current[id] || createAssignment();

      if (field === "provider") {
        return {
          ...current,

          [id]: {
            ...existing,
            provider: value,
            model: getModels(value)[0] || ""
          }
        };
      }

      return {
        ...current,

        [id]: {
          ...existing,
          [field]: value
        }
      };
    });
  };

  const toggleAgentKey = id => {
    setAssignments(current => {
      const existing =
        current[id] || createAssignment();

      return {
        ...current,

        [id]: {
          ...existing,
          showKey: !existing.showKey
        }
      };
    });
  };

  /* =========================================
     REFRESH AGENTS
  ========================================= */

  const handleRefreshAgents = async () => {
    setLoadingAgents(true);
    setAgentError("");

    try {
      const result = await api.agents();

      const items = unwrapList(result, [
        "agents",
        "items",
        "data"
      ]);

      setAgents(items);

      setAssignments(current => {
        const updated = { ...current };

        items.forEach((agent, index) => {
          const id = getAgentId(agent, index);

          if (!updated[id]) {
            updated[id] = createAssignment();
          }
        });

        return updated;
      });

    } catch (error) {
      setAgentError(
        error?.message ||
        "Unable to refresh agents."
      );
    } finally {
      setLoadingAgents(false);
    }
  };

  /* =========================================
     SAVE CONFIGURATION PREVIEW
  ========================================= */

  const handleSave = () => {
    if (mode === "shared") {
      if (!provider || !model) {
        setNotice(
          "Please select a provider and model."
        );
        return;
      }

      setNotice(
        "Configuration validated in preview mode. Backend saving and secure credential storage are not connected yet. Nothing has been saved."
      );

      return;
    }

    if (agents.length === 0) {
      setNotice(
        "There are no agents available to configure."
      );
      return;
    }

    const invalidAssignment = agents.some(
      (agent, index) => {
        const id = getAgentId(agent, index);
        const assignment = assignments[id];

        return (
          !assignment?.provider ||
          !assignment?.model
        );
      }
    );

    if (invalidAssignment) {
      setNotice(
        "Please select a provider and model for every agent."
      );
      return;
    }

    setNotice(
      "Individual assignments validated in preview mode. Backend saving is not connected yet. Nothing has been saved."
    );
  };

  /* =========================================
     TEST CONNECTION PREVIEW
  ========================================= */

  const handleTest = () => {
    setNotice(
      "Connection testing is not available yet. A backend provider-testing endpoint is required to verify API credentials."
    );
  };

  /* =========================================
     RENDER
  ========================================= */

  return (
    <div className="engine-page">

      {/* PAGE HEADER */}

      <div className="engine-heading">
        <div>
          <div className="engine-eyebrow">
            AI WORKSPACE SETTINGS
          </div>

          <h1>AI Engine Configuration</h1>

          <p>
            Configure the AI providers and models used by your agents.
          </p>
        </div>

        <div className="engine-heading-icon">
          <Cpu size={25} />
        </div>
      </div>

      {/* PREVIEW NOTICE */}

      <div className="engine-notice">
        <Info size={18} />

        <div>
          <strong>Configuration preview</strong>

          <p>
            Select AI providers, models and agent assignments.
            Provider connections, secure credential storage and
            saving require backend integration.
          </p>
        </div>
      </div>

      {/* PROJECT SELECTION */}

      {projectOptions.length > 0 && (
        <section className="engine-card engine-project-card">

          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Layers size={19} />
            </div>

            <div>
              <h2>Project</h2>

              <p>
                Select the project you are preparing configuration for.
              </p>
            </div>
          </div>

          <div className="engine-field">
            <label htmlFor="engine-project">
              PROJECT
            </label>

            <div className="engine-select-wrap">
              <select
                id="engine-project"
                value={selectedProject}
                onChange={event =>
                  setSelectedProject(event.target.value)
                }
              >
                <option value="">
                  Select a project
                </option>

                {projectOptions.map(project => (
                  <option
                    key={project.id}
                    value={project.id}
                  >
                    {project.name}
                  </option>
                ))}
              </select>
            </div>

            <p className="engine-security-hint">
              Project selection is a frontend preview setting.
              It does not yet load project-specific assignments.
            </p>
          </div>
        </section>
      )}

      {/* ASSIGNMENT MODE */}

      <section className="engine-card">

        <div className="engine-section-heading">
          <div className="engine-section-icon">
            <Settings2 size={19} />
          </div>

          <div>
            <h2>Engine assignment mode</h2>

            <p>
              Choose how AI engines are assigned to your agents.
            </p>
          </div>
        </div>

        <div className="engine-mode-grid">

          <button
            type="button"
            className={`engine-mode-option ${
              mode === "shared" ? "selected" : ""
            }`}
            onClick={() => setMode("shared")}
          >
            <span className="engine-radio">
              {mode === "shared" && <span />}
            </span>

            <span className="engine-mode-icon">
              <Layers size={21} />
            </span>

            <strong>Shared Engine</strong>

            <small>
              Use one provider and model for all agents.
            </small>

            {mode === "shared" && (
              <span className="engine-selected-label">
                <Check size={13} />
                Selected
              </span>
            )}
          </button>

          <button
            type="button"
            className={`engine-mode-option ${
              mode === "individual" ? "selected" : ""
            }`}
            onClick={() => setMode("individual")}
          >
            <span className="engine-radio">
              {mode === "individual" && <span />}
            </span>

            <span className="engine-mode-icon">
              <Bot size={21} />
            </span>

            <strong>Individual Assignments</strong>

            <small>
              Configure a separate provider and model for each agent.
            </small>

            {mode === "individual" && (
              <span className="engine-selected-label">
                <Check size={13} />
                Selected
              </span>
            )}
          </button>

        </div>
      </section>

      {/* =====================================
          SHARED ENGINE MODE
      ===================================== */}

      {mode === "shared" ? (

        <>

          {/* PROVIDER BUTTONS */}

          <section className="engine-card">

            <div className="engine-section-heading">
              <div className="engine-section-icon">
                <Cpu size={19} />
              </div>

              <div>
                <h2>Available AI providers</h2>

                <p>
                  Click a provider to select the engine for all agents.
                </p>
              </div>
            </div>

            <div className="engine-provider-grid">

              {PROVIDER_NAMES.map(item => (
                <button
                  type="button"
                  key={item}
                  className={`engine-provider-item ${
                    provider === item ? "selected" : ""
                  }`}
                  onClick={() =>
                    handleProviderChange(item)
                  }
                >

                  <div className="engine-provider-top">

                    <div className="engine-provider-icon">
                      <Cpu size={19} />
                    </div>

                    {provider === item && (
                      <Check size={18} />
                    )}

                  </div>

                  <strong>{item}</strong>

                  <span className="engine-provider-model-count">
                    {getModels(item).length} listed models
                  </span>

                </button>
              ))}

            </div>

            <p className="engine-security-hint">
              These are frontend catalogue entries. They do not
              indicate an active provider connection.
            </p>

          </section>

          {/* MODEL BUTTONS */}

          <section className="engine-card">

            <div className="engine-section-heading">
              <div className="engine-section-icon">
                <Layers size={19} />
              </div>

              <div>
                <h2>Select model</h2>

                <p>
                  Choose a model from {provider}.
                </p>
              </div>
            </div>

            <div className="engine-model-grid">

              {getModels(provider).map(item => (
                <button
                  type="button"
                  key={item}
                  className={`engine-model-button ${
                    model === item ? "selected" : ""
                  }`}
                  onClick={() => setModel(item)}
                >
                  {item}

                  {model === item && (
                    <Check size={15} />
                  )}
                </button>
              ))}

            </div>

            <div className="engine-assignment-summary">

              <div className="engine-summary-icon">
                <Bot size={18} />
              </div>

              <div>
                <strong>Shared engine assignment</strong>

                <p>
                  {loadingAgents
                    ? "Loading agent information..."
                    : `${agents.length} agents will use ${provider} · ${model} when shared assignment is implemented.`}
                </p>
              </div>

            </div>

            <div className="engine-divider" />

            {/* SHARED API KEY */}

            <CredentialField
              value={apiKey}
              onChange={setApiKey}
              show={showKey}
              onToggle={() =>
                setShowKey(value => !value)
              }
              label="SHARED PROVIDER API KEY"
            />

            <div className="engine-security-hint">
              <LockKeyhole size={14} />

              <span>
                {getCredentialStatus(apiKey)}.
                The key is held only in temporary page state.
                It is not transmitted or saved.
              </span>
            </div>

          </section>

        </>

      ) : (

        /* =====================================
           INDIVIDUAL ENGINE MODE
        ===================================== */

        <section className="engine-card">

          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Bot size={19} />
            </div>

            <div>
              <h2>Individual agent assignments</h2>

              <p>
                Select a provider and model separately for each agent.
              </p>
            </div>
          </div>

          {/* AGENT SEARCH */}

          <div className="engine-agent-toolbar">

            <div className="engine-agent-search">
              <Search size={17} />

              <input
                type="text"
                value={agentSearch}
                onChange={event =>
                  setAgentSearch(event.target.value)
                }
                placeholder="Search agents..."
                aria-label="Search agents"
              />

              {agentSearch && (
                <button
                  type="button"
                  onClick={() => setAgentSearch("")}
                  aria-label="Clear search"
                >
                  <X size={15} />
                </button>
              )}
            </div>

            <button
              type="button"
              className="engine-secondary-button"
              onClick={handleRefreshAgents}
              disabled={loadingAgents}
            >
              <RefreshCw
                size={15}
                className={
                  loadingAgents ? "engine-spin" : ""
                }
              />

              Refresh agents
            </button>

          </div>

          {/* LOADING */}

          {loadingAgents ? (

            <div className="engine-loading">
              <RefreshCw
                className="engine-spin"
                size={19}
              />

              Loading agents...
            </div>

          ) : agentError ? (

            /* ERROR */

            <div className="engine-inline-warning">
              <AlertCircle size={17} />
              <span>{agentError}</span>
            </div>

          ) : agents.length === 0 ? (

            /* EMPTY STATE */

            <div className="engine-empty">
              <Bot size={25} />

              <strong>No agents available</strong>

              <p>
                Add agents to your Agent Library before configuring
                individual engine assignments.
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
              <Search size={24} />

              <strong>No matching agents</strong>

              <p>
                Try another search term.
              </p>
            </div>

          ) : (

            /* AGENT CARDS */

            <div className="engine-agent-list">

              {filteredAgents.map(agent => {

                const originalIndex = agents.indexOf(agent);

                const id = getAgentId(
                  agent,
                  originalIndex
                );

                const assignment =
                  assignments[id] || createAssignment();

                return (

                  <article
                    className="engine-agent-item"
                    key={id}
                  >

                    {/* AGENT HEADER */}

                    <div className="engine-agent-top">

                      <div className="engine-agent-avatar">
                        <Bot size={19} />
                      </div>

                      <div className="engine-agent-info">

                        <strong>
                          {getAgentName(agent)}
                        </strong>

                        <span>
                          {getAgentDescription(agent)}
                        </span>

                      </div>

                      <span className="engine-agent-status">
                        Configurable
                      </span>

                    </div>

                    {/* PROVIDER BUTTONS */}

                    <div className="engine-agent-engine-selection">

                      <div className="engine-field">

                        <label>
                          SELECT PROVIDER
                        </label>

                        <div className="engine-provider-button-grid">

                          {PROVIDER_NAMES.map(item => (
                            <button
                              type="button"
                              key={item}
                              className={`engine-choice-button ${
                                assignment.provider === item
                                  ? "selected"
                                  : ""
                              }`}
                              onClick={() =>
                                updateAssignment(
                                  id,
                                  "provider",
                                  item
                                )
                              }
                            >

                              {item}

                              {assignment.provider === item && (
                                <Check size={14} />
                              )}

                            </button>
                          ))}

                        </div>

                      </div>

                      {/* MODEL BUTTONS */}

                      <div className="engine-field">

                        <label>
                          SELECT MODEL
                        </label>

                        <div className="engine-model-grid">

                          {getModels(assignment.provider).map(item => (
                            <button
                              type="button"
                              key={item}
                              className={`engine-model-button ${
                                assignment.model === item
                                  ? "selected"
                                  : ""
                              }`}
                              onClick={() =>
                                updateAssignment(
                                  id,
                                  "model",
                                  item
                                )
                              }
                            >

                              {item}

                              {assignment.model === item && (
                                <Check size={15} />
                              )}

                            </button>
                          ))}

                        </div>

                      </div>

                    </div>

                    {/* INDIVIDUAL API KEY */}

                    <div className="engine-field engine-agent-key">

                      <label htmlFor={`key-${id}`}>
                        API KEY
                      </label>

                      <div className="engine-password-wrap">

                        <KeyRound size={16} />

                        <input
                          id={`key-${id}`}
                          type={
                            assignment.showKey
                              ? "text"
                              : "password"
                          }
                          autoComplete="new-password"
                          value={assignment.apiKey}
                          placeholder="Enter provider API key"
                          onChange={event =>
                            updateAssignment(
                              id,
                              "apiKey",
                              event.target.value
                            )
                          }
                        />

                        <button
                          type="button"
                          onClick={() =>
                            toggleAgentKey(id)
                          }
                          aria-label={
                            assignment.showKey
                              ? "Hide API key"
                              : "Show API key"
                          }
                        >
                          {assignment.showKey
                            ? <EyeOff size={17} />
                            : <Eye size={17} />
                          }
                        </button>

                      </div>

                      <div className="engine-security-hint">
                        <LockKeyhole size={14} />

                        <span>
                          {getCredentialStatus(
                            assignment.apiKey
                          )}
                        </span>
                      </div>

                    </div>

                  </article>

                );
              })}

            </div>

          )}

          <div className="engine-security-hint">
            <LockKeyhole size={14} />

            <span>
              Credentials remain in temporary frontend state.
              They are not transmitted or persisted.
            </span>
          </div>

        </section>

      )}

      {/* =====================================
          SECURITY INFORMATION
      ===================================== */}

      <section className="engine-security-card">

        <div className="engine-security-icon">
          <ShieldCheck size={21} />
        </div>

        <div>
          <h3>Credential security</h3>

          <p>
            Provider API keys are sensitive credentials.
            A production implementation should send them securely
            to the backend, store them using protected secret storage
            and never return readable saved credentials to the browser.
          </p>
        </div>

      </section>

      {/* =====================================
          ACTION BUTTONS
      ===================================== */}

      <div className="engine-actions">

        <button
          type="button"
          className="engine-test-button"
          onClick={handleTest}
        >
          <ShieldCheck size={16} />
          Test connection
        </button>

        <button
          type="button"
          className="engine-save-button"
          onClick={handleSave}
        >
          <Check size={17} />
          Save configuration
        </button>

      </div>

      {/* ACTION NOTICE */}

      {notice && (

        <div
          className="engine-action-notice"
          role="status"
        >

          <Info size={17} />

          <span>{notice}</span>

          <button
            type="button"
            onClick={() => setNotice("")}
            aria-label="Dismiss notice"
          >
            ×
          </button>

        </div>

      )}

    </div>
  );
}

/* =========================================
   SHARED CREDENTIAL INPUT
========================================= */

function CredentialField({
  value,
  onChange,
  show,
  onToggle,
  label
}) {
  return (

    <div className="engine-field">

      <label htmlFor="shared-engine-key">
        {label}
      </label>

      <div className="engine-password-wrap">

        <KeyRound size={17} />

        <input
          id="shared-engine-key"
          type={show ? "text" : "password"}
          autoComplete="new-password"
          value={value}
          onChange={event =>
            onChange(event.target.value)
          }
          placeholder="Enter provider API key"
        />

        <button
          type="button"
          onClick={onToggle}
          aria-label={
            show ? "Hide API key" : "Show API key"
          }
        >
          {show
            ? <EyeOff size={17} />
            : <Eye size={17} />
          }
        </button>

      </div>

    </div>

  );
}
