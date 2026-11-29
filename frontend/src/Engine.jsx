
import { useEffect, useMemo, useState } from "react";
import {
  Cpu,
  Bot,
  ShieldCheck,
  KeyRound,
  Eye,
  EyeOff,
  ChevronDown,
  Check,
  AlertCircle,
  Info,
  Layers,
  Settings2,
  LockKeyhole,
  RefreshCw
} from "lucide-react";
import { api, unwrapList } from "./api";
import "./styles.css";

const PROVIDERS = {
  OpenAI: [
    "GPT-4o",
    "GPT-4o mini",
    "GPT-4.1",
    "GPT-4.1 mini"
  ],
  Google: [
    "Gemini 2.5 Pro",
    "Gemini 2.5 Flash",
    "Gemini 2.0 Flash"
  ],
  Anthropic: [
    "Claude Sonnet",
    "Claude Haiku",
    "Claude Opus"
  ]
};

const DEFAULT_AGENTS = [
  { id: "supervisor", name: "Supervisor Agent", description: "Coordinates agent activities and workflows." },
  { id: "monitoring", name: "Monitoring Agent", description: "Monitors project activity and system events." },
  { id: "document", name: "Document Agent", description: "Processes and analyses project documents." },
  { id: "investigation", name: "Investigation Agent", description: "Investigates issues and identifies causes." },
  { id: "risk", name: "Risk Assessment Agent", description: "Evaluates risks and potential impacts." },
  { id: "decision", name: "Decision Agent", description: "Supports decisions using available information." },
  { id: "action", name: "Action Agent", description: "Coordinates configured actions." }
];

function getAgentId(agent, index) {
  return String(
    agent.id ??
    agent.agent_id ??
    agent.name ??
    agent.agent_name ??
    index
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

function getModels(provider) {
  return PROVIDERS[provider] || [];
}

function createAssignment(provider = "OpenAI") {
  return {
    provider,
    model: getModels(provider)[0] || "",
    apiKey: ""
  };
}

export default function Engine({ projects = [], onNavigate }) {
  const [mode, setMode] = useState("shared");
  const [provider, setProvider] = useState("OpenAI");
  const [model, setModel] = useState("GPT-4o");
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);

  const [agents, setAgents] = useState([]);
  const [assignments, setAssignments] = useState({});
  const [loadingAgents, setLoadingAgents] = useState(true);
  const [agentError, setAgentError] = useState("");

  const [notice, setNotice] = useState("");
  const [selectedProject, setSelectedProject] = useState("");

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

        const initial = {};

        items.forEach((agent, index) => {
          initial[getAgentId(agent, index)] = createAssignment();
        });

        setAssignments(initial);
      } catch (error) {
        if (!cancelled) {
          setAgentError(
            error.message ||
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

  const projectOptions = useMemo(
    () => projects.map(project => ({
      id: String(project.id ?? project.project_id ?? ""),
      name:
        project.name ||
        project.project_name ||
        project.repository_name ||
        "Unnamed project"
    })).filter(project => project.id),
    [projects]
  );

  const updateAssignment = (id, field, value) => {
    setAssignments(current => {
      const existing = current[id] || createAssignment();

      if (field === "provider") {
        const models = getModels(value);

        return {
          ...current,
          [id]: {
            ...existing,
            provider: value,
            model: models[0] || ""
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

  const handleProviderChange = value => {
    setProvider(value);
    setModel(getModels(value)[0] || "");
  };

  const handleSave = () => {
    setNotice(
      "Configuration is currently in preview mode. Backend engine configuration and secure credential endpoints are not available yet. Nothing has been saved."
    );
  };

  const handleTest = () => {
    setNotice(
      "Connection testing is not available yet because the backend does not currently provide an AI provider testing endpoint."
    );
  };

  return (
    <div className="engine-page">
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

      <div className="engine-notice">
        <Info size={18} />

        <div>
          <strong>Configuration preview</strong>
          <p>
            You can explore and prepare your engine settings here.
            Saving configurations, securely storing credentials and
            testing provider connections require backend integration.
          </p>
        </div>
      </div>

      {projectOptions.length > 0 && (
        <section className="engine-card engine-project-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Layers size={19} />
            </div>

            <div>
              <h2>Project</h2>
              <p>Select the project whose agents you want to configure.</p>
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
                <option value="">Select a project</option>

                {projectOptions.map(project => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>

              <ChevronDown size={16} />
            </div>
          </div>
        </section>
      )}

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

      {mode === "shared" ? (
        <section className="engine-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Cpu size={19} />
            </div>

            <div>
              <h2>Shared AI engine</h2>
              <p>
                These settings represent the common engine configuration
                for all agents.
              </p>
            </div>
          </div>

          <div className="engine-form-grid">
            <div className="engine-field">
              <label htmlFor="shared-provider">
                AI PROVIDER
              </label>

              <div className="engine-select-wrap">
                <select
                  id="shared-provider"
                  value={provider}
                  onChange={event =>
                    handleProviderChange(event.target.value)
                  }
                >
                  {Object.keys(PROVIDERS).map(item => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>

                <ChevronDown size={16} />
              </div>
            </div>

            <div className="engine-field">
              <label htmlFor="shared-model">
                MODEL
              </label>

              <div className="engine-select-wrap">
                <select
                  id="shared-model"
                  value={model}
                  onChange={event => setModel(event.target.value)}
                >
                  {getModels(provider).map(item => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>

                <ChevronDown size={16} />
              </div>
            </div>
          </div>

          <div className="engine-assignment-summary">
            <div className="engine-summary-icon">
              <Bot size={18} />
            </div>

            <div>
              <strong>Shared across all agents</strong>
              <p>
                Every configured agent will use {provider} · {model}
                when this mode is implemented by the backend.
              </p>
            </div>
          </div>

          <div className="engine-divider" />

          <CredentialField
            value={apiKey}
            onChange={setApiKey}
            show={showKey}
            onToggle={() => setShowKey(value => !value)}
            label="SHARED PROVIDER API KEY"
          />

          <p className="engine-security-hint">
            <LockKeyhole size={14} />
            The key is held only in this page's temporary state.
            It is not transmitted or saved.
          </p>
        </section>
      ) : (
        <section className="engine-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon">
              <Bot size={19} />
            </div>

            <div>
              <h2>Individual agent assignments</h2>
              <p>
                Choose a provider and model separately for each agent.
              </p>
            </div>
          </div>

          {loadingAgents ? (
            <div className="engine-loading">
              <RefreshCw className="engine-spin" size={19} />
              Loading agents...
            </div>
          ) : agentError ? (
            <div className="engine-inline-warning">
              <AlertCircle size={17} />
              <span>{agentError}</span>
            </div>
          ) : agents.length === 0 ? (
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
          ) : (
            <div className="engine-agent-list">
              {agents.map((agent, index) => {
                const id = getAgentId(agent, index);
                const assignment =
                  assignments[id] || createAssignment();

                return (
                  <article className="engine-agent-item" key={id}>
                    <div className="engine-agent-top">
                      <div className="engine-agent-avatar">
                        <Bot size={19} />
                      </div>

                      <div className="engine-agent-info">
                        <strong>{getAgentName(agent)}</strong>
                        <span>
                          {agent.description ||
                            "Configure the AI engine for this agent."}
                        </span>
                      </div>

                      <span className="engine-agent-status">
                        Configurable
                      </span>
                    </div>

                    <div className="engine-form-grid">
                      <div className="engine-field">
                        <label htmlFor={`provider-${id}`}>
                          PROVIDER
                        </label>

                        <div className="engine-select-wrap">
                          <select
                            id={`provider-${id}`}
                            value={assignment.provider}
                            onChange={event =>
                              updateAssignment(
                                id,
                                "provider",
                                event.target.value
                              )
                            }
                          >
                            {Object.keys(PROVIDERS).map(item => (
                              <option key={item} value={item}>
                                {item}
                              </option>
                            ))}
                          </select>

                          <ChevronDown size={16} />
                        </div>
                      </div>

                      <div className="engine-field">
                        <label htmlFor={`model-${id}`}>
                          MODEL
                        </label>

                        <div className="engine-select-wrap">
                          <select
                            id={`model-${id}`}
                            value={assignment.model}
                            onChange={event =>
                              updateAssignment(
                                id,
                                "model",
                                event.target.value
                              )
                            }
                          >
                            {getModels(assignment.provider).map(item => (
                              <option key={item} value={item}>
                                {item}
                              </option>
                            ))}
                          </select>

                          <ChevronDown size={16} />
                        </div>
                      </div>
                    </div>

                    <div className="engine-field engine-agent-key">
                      <label htmlFor={`key-${id}`}>
                        API KEY
                      </label>

                      <input
                        id={`key-${id}`}
                        type="password"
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
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          <p className="engine-security-hint">
            <LockKeyhole size={14} />
            Credentials are temporary page state only. They are not
            sent to the backend or persisted.
          </p>
        </section>
      )}

      <section className="engine-security-card">
        <div className="engine-security-icon">
          <ShieldCheck size={21} />
        </div>

        <div>
          <h3>Credential security</h3>
          <p>
            Production credential management should store provider
            secrets securely on the backend. Saved credentials should
            never be returned to the browser as readable values.
          </p>
        </div>
      </section>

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

      {notice && (
        <div className="engine-action-notice" role="status">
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
          onChange={event => onChange(event.target.value)}
          placeholder="Enter provider API key"
        />

        <button
          type="button"
          onClick={onToggle}
          aria-label={show ? "Hide API key" : "Show API key"}
        >
          {show ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>
      </div>
    </div>
  );
}
