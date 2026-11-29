import { useEffect, useMemo, useState } from "react";
import {
  Cpu, Bot, ShieldCheck, KeyRound, Eye, EyeOff, Check, AlertCircle,
  Info, Layers, Settings2, LockKeyhole, RefreshCw, Search, X, Plus,
  Trash2, Copy, SlidersHorizontal, Save, ChevronDown, Server,
} from "lucide-react";
import { api, unwrapList } from "./api";
import "./styles.css";

const PROVIDERS = {
  OpenAI: ["GPT-4.1", "GPT-4.1 mini", "GPT-4.1 nano", "GPT-4o", "GPT-4o mini", "o3", "o4-mini"],
  Anthropic: ["Claude Opus 4", "Claude Sonnet 4", "Claude Sonnet 3.7", "Claude Haiku 3.5"],
  "Google Gemini": ["Gemini 2.5 Pro", "Gemini 2.5 Flash", "Gemini 2.5 Flash-Lite", "Gemini 2.0 Flash"],
  xAI: ["Grok 3", "Grok 3 Mini", "Grok 2"],
  DeepSeek: ["DeepSeek V3", "DeepSeek R1", "DeepSeek Chat", "DeepSeek Reasoner"],
  Mistral: ["Mistral Large", "Mistral Small", "Codestral", "Ministral 8B"],
  Groq: ["Llama 3.3 70B", "Llama 3.1 8B", "DeepSeek R1 Distill", "Qwen 2.5"],
  Ollama: ["Llama 3.3", "Llama 3.2", "Mistral", "Gemma 3", "Qwen 2.5", "DeepSeek R1"],
  OpenRouter: ["OpenAI GPT-4o", "Anthropic Claude Sonnet", "Google Gemini Flash", "DeepSeek R1", "Meta Llama 3.3"],
};
const PROVIDER_NAMES = Object.keys(PROVIDERS);
const modelsFor = provider => PROVIDERS[provider] || [];

function agentId(agent, index) {
  return String(agent.id ?? agent.agent_id ?? agent.name ?? agent.agent_name ?? `agent-${index}`);
}
function agentName(agent) {
  return agent.name || agent.agent_name || agent.display_name || "Unnamed Agent";
}
function agentDescription(agent) {
  return agent.description || agent.details || "Configure the AI engine for this agent.";
}
function newProfile(provider = "OpenAI", name = "") {
  return {
    id: `profile-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name: name || `${provider} profile`,
    provider,
    model: modelsFor(provider)[0] || "",
    credentialId: "",
    temperature: 0.7,
    maxTokens: 4096,
    topP: 1,
  };
}
function Field({ label, hint, children }) {
  return (
    <div className="engine-field">
      <label>{label}</label>
      {children}
      {hint && <p className="engine-security-hint">{hint}</p>}
    </div>
  );
}
function Select({ value, onChange, children, ...props }) {
  return (
    <div className="engine-select-wrap">
      <select value={value} onChange={e => onChange(e.target.value)} {...props}>{children}</select>
    </div>
  );
}
function CredentialInput({ value, onChange, show, onToggle, placeholder = "Enter API key" }) {
  return (
    <div className="engine-password-wrap">
      <KeyRound size={16} />
      <input
        type={show ? "text" : "password"}
        autoComplete="new-password"
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
      />
      <button type="button" onClick={onToggle} aria-label={show ? "Hide API key" : "Show API key"}>
        {show ? <EyeOff size={17} /> : <Eye size={17} />}
      </button>
    </div>
  );
}

export default function Engine({ projects = [], onNavigate }) {
  const [mode, setMode] = useState("shared");
  const [agents, setAgents] = useState([]);
  const [loadingAgents, setLoadingAgents] = useState(true);
  const [agentError, setAgentError] = useState("");
  const [selectedProject, setSelectedProject] = useState("");
  const [agentSearch, setAgentSearch] = useState("");
  const [notice, setNotice] = useState("");
  const [noticeType, setNoticeType] = useState("info");

  // UI-only preview state. These values are not sent to a backend or persisted.
  const [profiles, setProfiles] = useState([newProfile("OpenAI", "Default OpenAI")]);
  const [credentials, setCredentials] = useState([]);
  const [credentialName, setCredentialName] = useState("");
  const [credentialProvider, setCredentialProvider] = useState("OpenAI");
  const [credentialValue, setCredentialValue] = useState("");
  const [showCredential, setShowCredential] = useState(false);
  const [showCredentialIds, setShowCredentialIds] = useState({});
  const [sharedProfileId, setSharedProfileId] = useState("");
  const [assignments, setAssignments] = useState({});
  const [profileDraft, setProfileDraft] = useState(null);
  const [credentialSectionOpen, setCredentialSectionOpen] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function loadAgents() {
      setLoadingAgents(true);
      setAgentError("");
      try {
        const result = await api.agents();
        const items = unwrapList(result, ["agents", "items", "data"]);
        if (cancelled) return;
        setAgents(items);
        setAssignments(current => {
          const next = { ...current };
          items.forEach((agent, index) => {
            const id = agentId(agent, index);
            if (!next[id]) next[id] = { profileId: "" };
          });
          return next;
        });
      } catch (error) {
        if (!cancelled) setAgentError(error?.message || "Unable to load the available agents.");
      } finally {
        if (!cancelled) setLoadingAgents(false);
      }
    }
    loadAgents();
    return () => { cancelled = true; };
  }, []);

  const projectOptions = useMemo(() => projects.map(project => ({
    id: String(project.id ?? project.project_id ?? ""),
    name: project.name || project.project_name || project.repository_name || "Unnamed project",
  })).filter(project => project.id), [projects]);

  const filteredAgents = useMemo(() => {
    const q = agentSearch.trim().toLowerCase();
    if (!q) return agents;
    return agents.filter(agent =>
      agentName(agent).toLowerCase().includes(q) ||
      agentDescription(agent).toLowerCase().includes(q)
    );
  }, [agents, agentSearch]);

  const selectedSharedProfile = profiles.find(profile => profile.id === sharedProfileId) || profiles[0];
  const configuredCount = mode === "shared"
    ? (agents.length && selectedSharedProfile ? agents.length : 0)
    : agents.filter((agent, index) => {
        const assignment = assignments[agentId(agent, index)];
        return profiles.some(profile => profile.id === assignment?.profileId);
      }).length;
  const missingCount = Math.max(0, agents.length - configuredCount);

  const showNotice = (message, type = "info") => {
    setNotice(message);
    setNoticeType(type);
  };

  const refreshAgents = async () => {
    setLoadingAgents(true);
    setAgentError("");
    try {
      const result = await api.agents();
      const items = unwrapList(result, ["agents", "items", "data"]);
      setAgents(items);
      setAssignments(current => {
        const next = { ...current };
        items.forEach((agent, index) => {
          const id = agentId(agent, index);
          if (!next[id]) next[id] = { profileId: "" };
        });
        return next;
      });
    } catch (error) {
      setAgentError(error?.message || "Unable to refresh agents.");
    } finally {
      setLoadingAgents(false);
    }
  };

  const updateProfile = (id, field, value) => {
    setProfiles(current => current.map(profile => {
      if (profile.id !== id) return profile;
      if (field === "provider") {
        return { ...profile, provider: value, model: modelsFor(value)[0] || "", credentialId: "" };
      }
      return { ...profile, [field]: value };
    }));
  };

  const addProfile = () => {
    const profile = newProfile();
    setProfiles(current => [...current, profile]);
    setProfileDraft(profile.id);
    showNotice("New engine profile added to this preview. Save is not connected yet.");
  };

  const removeProfile = id => {
    if (profiles.length === 1) {
      showNotice("Keep at least one engine profile.", "warning");
      return;
    }
    setProfiles(current => current.filter(profile => profile.id !== id));
    setSharedProfileId(current => current === id ? "" : current);
    setAssignments(current => {
      const next = { ...current };
      Object.keys(next).forEach(key => {
        if (next[key]?.profileId === id) next[key] = { ...next[key], profileId: "" };
      });
      return next;
    });
    showNotice("Profile removed from the current preview.");
  };

  const addCredential = () => {
    if (!credentialName.trim() || !credentialValue.trim()) {
      showNotice("Enter a credential name and API key before adding it.", "warning");
      return;
    }
    const credential = {
      id: `credential-${Date.now()}`,
      name: credentialName.trim(),
      provider: credentialProvider,
      // Secret is held in component memory only for this frontend preview.
      secret: credentialValue,
    };
    setCredentials(current => [...current, credential]);
    setCredentialName("");
    setCredentialValue("");
    setShowCredential(false);
    showNotice("Credential added to temporary page state only. It has not been securely stored.", "warning");
  };

  const removeCredential = id => {
    setCredentials(current => current.filter(item => item.id !== id));
    setProfiles(current => current.map(profile =>
      profile.credentialId === id ? { ...profile, credentialId: "" } : profile
    ));
    showNotice("Credential removed from this temporary preview.");
  };

  const validateConfiguration = () => {
    if (projectOptions.length && !selectedProject) {
      showNotice("Select a project first.", "warning");
      return false;
    }
    if (!agents.length) {
      showNotice("No agents are available to configure.", "warning");
      return false;
    }
    if (mode === "shared") {
      if (!selectedSharedProfile) {
        showNotice("Create an engine profile first.", "warning");
        return false;
      }
    } else {
      const missing = agents.filter((agent, index) => {
        const profileId = assignments[agentId(agent, index)]?.profileId;
        return !profiles.some(profile => profile.id === profileId);
      });
      if (missing.length) {
        showNotice(`${missing.length} agent(s) still need an engine profile assignment.`, "warning");
        return false;
      }
    }
    showNotice("Configuration checks passed in preview mode. Nothing has been saved to the backend.", "success");
    return true;
  };

  const testConnection = () => {
    showNotice("Connection testing is not available yet. A backend provider-testing endpoint is required. No API key has been transmitted.", "warning");
  };

  const saveConfiguration = () => {
    if (validateConfiguration()) {
      showNotice("Preview validation complete. Backend saving and secure credential storage are not connected, so nothing has been saved.", "warning");
    }
  };

  return (
    <div className="engine-page">
      <div className="engine-heading">
        <div>
          <div className="engine-eyebrow">AI WORKSPACE SETTINGS</div>
          <h1>AI Engine Configuration</h1>
          <p>Manage reusable engine profiles, provider credentials and agent assignments.</p>
        </div>
        <div className="engine-heading-icon"><Cpu size={25} /></div>
      </div>

      {projectOptions.length > 0 && (
        <section className="engine-card engine-project-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon"><Layers size={19} /></div>
            <div><h2>Project</h2><p>Choose the project whose AI configuration you are preparing.</p></div>
          </div>
          <Field label="PROJECT" hint="Changing the project updates this preview selection only. Project-specific configurations are not loaded yet.">
            <Select value={selectedProject} onChange={setSelectedProject}>
              <option value="">Select a project</option>
              {projectOptions.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
            </Select>
          </Field>
        </section>
      )}

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon"><Settings2 size={19} /></div>
          <div><h2>Assignment mode</h2><p>Choose whether all agents share one profile or use individual profiles.</p></div>
        </div>
        <div
          role="tablist"
          aria-label="AI engine assignment mode"
          style={{
            display: "flex",
            gap: 6,
            padding: 5,
            borderRadius: 12,
            background: "var(--surface-secondary, #f3f1f6)",
            border: "1px solid var(--border, #e7e2ec)",
            marginTop: 18,
          }}
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === "shared"}
            onClick={() => setMode("shared")}
            style={{
              flex: 1,
              minHeight: 46,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 9,
              border: mode === "shared" ? "1px solid var(--accent, #aa3bff)" : "1px solid transparent",
              borderRadius: 9,
              background: mode === "shared" ? "var(--card, #fff)" : "transparent",
              color: "var(--text, inherit)",
              fontWeight: mode === "shared" ? 650 : 500,
              cursor: "pointer",
              boxShadow: mode === "shared" ? "0 1px 4px rgba(20, 10, 35, 0.08)" : "none",
            }}
          >
            <Layers size={18} />
            Shared Models
            {mode === "shared" && <Check size={15} />}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "individual"}
            onClick={() => setMode("individual")}
            style={{
              flex: 1,
              minHeight: 46,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 9,
              border: mode === "individual" ? "1px solid var(--accent, #aa3bff)" : "1px solid transparent",
              borderRadius: 9,
              background: mode === "individual" ? "var(--card, #fff)" : "transparent",
              color: "var(--text, inherit)",
              fontWeight: mode === "individual" ? 650 : 500,
              cursor: "pointer",
              boxShadow: mode === "individual" ? "0 1px 4px rgba(20, 10, 35, 0.08)" : "none",
            }}
          >
            <Bot size={18} />
            Individual Models
            {mode === "individual" && <Check size={15} />}
          </button>
        </div>
        <p className="engine-security-hint">Switching tabs preserves the selections made in the other mode during this page session.</p>
      </section>

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon"><Server size={19} /></div>
          <div><h2>Engine profiles</h2><p>Create reusable provider and model configurations that can be assigned to one or more agents.</p></div>
          <button type="button" className="engine-secondary-button" onClick={addProfile}><Plus size={15} />Add profile</button>
        </div>

        <div className="engine-agent-list">
          {profiles.map((profile, index) => (
            <article className="engine-agent-item" key={profile.id}>
              <div className="engine-agent-top">
                <div className="engine-agent-avatar"><Cpu size={19} /></div>
                <div className="engine-agent-info">
                  <strong>{profile.name || `Engine profile ${index + 1}`}</strong>
                  <span>{profile.provider} · {profile.model}</span>
                </div>
                <span className="engine-agent-status">Preview profile</span>
              </div>

              <div className="engine-agent-engine-selection">
                <Field label="PROFILE NAME">
                  <input value={profile.name} onChange={e => updateProfile(profile.id, "name", e.target.value)} placeholder="e.g. Coding Engine" />
                </Field>
                <Field label="PROVIDER">
                  <Select value={profile.provider} onChange={value => updateProfile(profile.id, "provider", value)}>
                    {PROVIDER_NAMES.map(provider => <option key={provider} value={provider}>{provider}</option>)}
                  </Select>
                </Field>
                <Field label="MODEL">
                  <Select value={profile.model} onChange={value => updateProfile(profile.id, "model", value)}>
                    {modelsFor(profile.provider).map(model => <option key={model} value={model}>{model}</option>)}
                  </Select>
                </Field>
                <Field label="CREDENTIAL">
                  <Select value={profile.credentialId} onChange={value => updateProfile(profile.id, "credentialId", value)}>
                    <option value="">No credential selected</option>
                    {credentials.filter(item => item.provider === profile.provider).map(item => (
                      <option key={item.id} value={item.id}>{item.name}</option>
                    ))}
                  </Select>
                </Field>
              </div>

              <div className="engine-divider" />
              <div className="engine-section-heading"><div className="engine-section-icon"><SlidersHorizontal size={17} /></div><div><h2>Advanced model settings</h2><p>Optional settings for this profile. Provider/model support may vary.</p></div></div>
              <div className="engine-agent-engine-selection">
                <Field label={`TEMPERATURE · ${profile.temperature}`}>
                  <input type="range" min="0" max="2" step="0.1" value={profile.temperature} onChange={e => updateProfile(profile.id, "temperature", Number(e.target.value))} />
                </Field>
                <Field label="MAX OUTPUT TOKENS">
                  <input type="number" min="1" max="200000" value={profile.maxTokens} onChange={e => updateProfile(profile.id, "maxTokens", Number(e.target.value))} />
                </Field>
                <Field label={`TOP P · ${profile.topP}`}>
                  <input type="range" min="0" max="1" step="0.05" value={profile.topP} onChange={e => updateProfile(profile.id, "topP", Number(e.target.value))} />
                </Field>
              </div>
              <div className="engine-actions">
                {mode === "shared" && (
                  <button type="button" className="engine-secondary-button" onClick={() => setSharedProfileId(profile.id)}>
                    {selectedSharedProfile?.id === profile.id ? <Check size={15} /> : <Layers size={15} />}
                    {selectedSharedProfile?.id === profile.id ? "Selected for shared mode" : "Use as shared engine"}
                  </button>
                )}
                <button type="button" className="engine-secondary-button" onClick={() => removeProfile(profile.id)}><Trash2 size={15} />Remove profile</button>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="engine-card">
        <button type="button" className="engine-section-heading" style={{ width: "100%", textAlign: "left", background: "transparent", border: 0, padding: 0, cursor: "pointer" }} onClick={() => setCredentialSectionOpen(value => !value)}>
          <div className="engine-section-icon"><KeyRound size={19} /></div>
          <div style={{ flex: 1 }}><h2>Credential management</h2><p>Add and manage provider credentials for use by engine profiles.</p></div>
          <ChevronDown size={18} style={{ transform: credentialSectionOpen ? "rotate(180deg)" : "none" }} />
        </button>
        {credentialSectionOpen && (
          <>
            <div className="engine-divider" />
            <div className="engine-agent-engine-selection">
              <Field label="CREDENTIAL NAME"><input value={credentialName} onChange={e => setCredentialName(e.target.value)} placeholder="e.g. Personal OpenAI key" /></Field>
              <Field label="PROVIDER">
                <Select value={credentialProvider} onChange={setCredentialProvider}>
                  {PROVIDER_NAMES.map(provider => <option key={provider} value={provider}>{provider}</option>)}
                </Select>
              </Field>
              <Field label="API KEY">
                <CredentialInput value={credentialValue} onChange={setCredentialValue} show={showCredential} onToggle={() => setShowCredential(value => !value)} />
              </Field>
            </div>
            <div className="engine-actions">
              <button type="button" className="engine-secondary-button" onClick={addCredential}><Plus size={15} />Add credential</button>
            </div>
            {credentials.length === 0 ? (
              <div className="engine-empty"><KeyRound size={23} /><strong>No credentials added</strong><p>Add a credential to make it selectable in an engine profile. This preview does not securely store keys.</p></div>
            ) : (
              <div className="engine-agent-list">
                {credentials.map(credential => (
                  <article className="engine-agent-item" key={credential.id}>
                    <div className="engine-agent-top">
                      <div className="engine-agent-avatar"><LockKeyhole size={18} /></div>
                      <div className="engine-agent-info"><strong>{credential.name}</strong><span>{credential.provider} · API key entered</span></div>
                      <span className="engine-agent-status">Temporary only</span>
                    </div>
                    <div className="engine-actions">
                      <button type="button" className="engine-secondary-button" onClick={() => removeCredential(credential.id)}><Trash2 size={15} />Remove</button>
                    </div>
                  </article>
                ))}
              </div>
            )}
            <p className="engine-security-hint"><LockKeyhole size={14} /> Keys exist only in React memory for this page session. They are not sent to the server, written to local storage or securely persisted. Do not use production secrets in this preview.</p>
          </>
        )}
      </section>

      {mode === "shared" ? (
        <section className="engine-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon"><Layers size={19} /></div>
            <div><h2>Shared engine assignment</h2><p>Choose the profile that should be used by all project agents.</p></div>
          </div>
          <Field label="SHARED ENGINE PROFILE">
            <Select value={selectedSharedProfile?.id || ""} onChange={setSharedProfileId}>
              <option value="">Select an engine profile</option>
              {profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name} · {profile.provider}</option>)}
            </Select>
          </Field>
          <div className="engine-assignment-summary">
            <div className="engine-summary-icon"><Bot size={18} /></div>
            <div><strong>Shared assignment summary</strong><p>{agents.length} agents · {selectedSharedProfile ? `${selectedSharedProfile.provider} / ${selectedSharedProfile.model}` : "No profile selected"}</p></div>
          </div>
        </section>
      ) : (
        <section className="engine-card">
          <div className="engine-section-heading">
            <div className="engine-section-icon"><Bot size={19} /></div>
            <div><h2>Individual agent assignments</h2><p>Assign an existing engine profile to each available agent.</p></div>
          </div>
          <div className="engine-agent-toolbar">
            <div className="engine-agent-search"><Search size={17} /><input value={agentSearch} onChange={e => setAgentSearch(e.target.value)} placeholder="Search agents..." aria-label="Search agents" />{agentSearch && <button type="button" onClick={() => setAgentSearch("")} aria-label="Clear search"><X size={15} /></button>}</div>
            <button type="button" className="engine-secondary-button" onClick={refreshAgents} disabled={loadingAgents}><RefreshCw size={15} className={loadingAgents ? "engine-spin" : ""} />Refresh agents</button>
          </div>
          {loadingAgents ? <div className="engine-loading"><RefreshCw className="engine-spin" size={19} />Loading agents...</div>
            : agentError ? <div className="engine-inline-warning"><AlertCircle size={17} /><span>{agentError}</span></div>
            : agents.length === 0 ? <div className="engine-empty"><Bot size={25} /><strong>No agents available</strong><p>Add agents to your Agent Library before configuring assignments.</p>{onNavigate && <button type="button" className="engine-secondary-button" onClick={() => onNavigate("agents")}>Open Agent Library</button>}</div>
            : filteredAgents.length === 0 ? <div className="engine-empty"><Search size={24} /><strong>No matching agents</strong><p>Try another search term.</p></div>
            : <div className="engine-agent-list">
              {filteredAgents.map(agent => {
                const index = agents.indexOf(agent);
                const id = agentId(agent, index);
                const selected = assignments[id]?.profileId || "";
                return <article className="engine-agent-item" key={id}>
                  <div className="engine-agent-top">
                    <div className="engine-agent-avatar"><Bot size={19} /></div>
                    <div className="engine-agent-info"><strong>{agentName(agent)}</strong><span>{agentDescription(agent)}</span></div>
                    <span className="engine-agent-status">{profiles.some(profile => profile.id === selected) ? "Assigned" : "Needs assignment"}</span>
                  </div>
                  <Field label="ENGINE PROFILE">
                    <Select value={selected} onChange={value => setAssignments(current => ({ ...current, [id]: { profileId: value } }))}>
                      <option value="">Select an engine profile</option>
                      {profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name} · {profile.provider} / {profile.model}</option>)}
                    </Select>
                  </Field>
                </article>;
              })}
            </div>}
        </section>
      )}

      <section className="engine-card">
        <div className="engine-section-heading">
          <div className="engine-section-icon"><ShieldCheck size={19} /></div>
          <div><h2>Configuration summary</h2><p>Review the current selections before saving.</p></div>
        </div>
        <div className="engine-agent-engine-selection">
          <div className="engine-assignment-summary"><div className="engine-summary-icon"><Layers size={18} /></div><div><strong>Assignment mode</strong><p>{mode === "shared" ? "Shared Engine" : "Individual Assignments"}</p></div></div>
          <div className="engine-assignment-summary"><div className="engine-summary-icon"><Bot size={18} /></div><div><strong>Agents configured</strong><p>{configuredCount} of {agents.length}</p></div></div>
          <div className="engine-assignment-summary"><div className="engine-summary-icon"><AlertCircle size={18} /></div><div><strong>Missing assignments</strong><p>{missingCount}</p></div></div>
          <div className="engine-assignment-summary"><div className="engine-summary-icon"><Cpu size={18} /></div><div><strong>Available profiles</strong><p>{profiles.length}</p></div></div>
        </div>
        {mode === "individual" && agents.length > 0 && (
          <div className="engine-agent-list">
            {agents.map((agent, index) => {
              const profile = profiles.find(item => item.id === assignments[agentId(agent, index)]?.profileId);
              return <div className="engine-assignment-summary" key={agentId(agent, index)}><div className="engine-summary-icon"><Bot size={17} /></div><div><strong>{agentName(agent)}</strong><p>{profile ? `${profile.name} · ${profile.provider} / ${profile.model}` : "No engine profile assigned"}</p></div></div>;
            })}
          </div>
        )}
      </section>

      <section className="engine-security-card">
        <div className="engine-security-icon"><ShieldCheck size={21} /></div>
        <div><h3>Credential security</h3><p>Production credentials must be stored through a secure backend/OS credential-store integration. This page is a frontend preview: keys are not transmitted or persisted, and connection tests are not performed.</p></div>
      </section>

      <div className="engine-actions">
        <button type="button" className="engine-test-button" onClick={testConnection}><ShieldCheck size={16} />Test connection</button>
        <button type="button" className="engine-save-button" onClick={saveConfiguration}><Save size={17} />Validate & save</button>
      </div>

      {notice && <div className="engine-action-notice" role="status"><Info size={17} /><span>{notice}</span><button type="button" onClick={() => setNotice("")} aria-label="Dismiss notice">×</button></div>}
    </div>
  );
}
