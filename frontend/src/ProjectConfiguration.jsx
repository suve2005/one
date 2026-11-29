
import { useEffect, useMemo, useState } from "react";
import {
  Settings2,
  LoaderCircle,
  RefreshCw,
  Save,
  AlertCircle,
  CheckCircle2,
  Bot,
  Wrench,
  FileCode2,
  FileText,
  ShieldCheck,
  ChevronRight,
  Circle,
  Check,
  Play,
  FolderOpen,
  Info
} from "lucide-react";

import { api } from "./api";
import "./styles.css";

function getProjectId(project) {
  return project?.id ?? project?.project_id;
}

function getProjectName(project) {
  return (
    project?.name ||
    project?.project_name ||
    project?.repository_name ||
    `Project ${getProjectId(project)}`
  );
}

function getList(data, keys = []) {
  if (Array.isArray(data)) return data;

  for (const key of keys) {
    if (Array.isArray(data?.[key])) return data[key];
  }

  return Array.isArray(data?.data) ? data.data : [];
}

function getItemId(item) {
  return item?.id ?? item?.agent_id ?? item?.skill_id;
}

function getItemName(item) {
  return (
    item?.name ||
    item?.agent_name ||
    item?.skill_name ||
    item?.title ||
    "Untitled"
  );
}

const setupStages = [
  {
    id: "agents",
    title: "Agent configuration",
    description: "Prepare the selected agents for this project.",
    icon: Bot
  },
  {
    id: "skills",
    title: "Skill installation",
    description: "Prepare the selected skills for installation.",
    icon: Wrench
  },
  {
    id: "runtime",
    title: "Runtime configuration",
    description: "Generate runtime-specific configuration files.",
    icon: FileCode2
  },
  {
    id: "documentation",
    title: "Project documentation",
    description: "Prepare setup guides and project templates.",
    icon: FileText
  },
  {
    id: "validation",
    title: "Configuration validation",
    description: "Check the project configuration before completion.",
    icon: ShieldCheck
  }
];

export default function ProjectConfiguration({ projects = [] }) {
  const [projectId, setProjectId] = useState("");

  const [configuration, setConfiguration] = useState(null);
  const [agents, setAgents] = useState([]);
  const [skills, setSkills] = useState([]);

  const [selectedAgents, setSelectedAgents] = useState([]);
  const [selectedSkills, setSelectedSkills] = useState([]);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [settingUp, setSettingUp] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [setupResult, setSetupResult] = useState(null);

  useEffect(() => {
    if (!projects.length) {
      setProjectId("");
      return;
    }

    const exists = projects.some(
      project => String(getProjectId(project)) === String(projectId)
    );

    if (!projectId || !exists) {
      setProjectId(String(getProjectId(projects[0])));
    }
  }, [projects, projectId]);

  const selectedProject = useMemo(
    () =>
      projects.find(
        project =>
          String(getProjectId(project)) === String(projectId)
      ),
    [projects, projectId]
  );

  async function loadConfiguration() {
    if (!projectId) return;

    setLoading(true);
    setError("");
    setSuccess("");
    setSetupResult(null);

    try {
      const [configResult, agentResult, skillResult] =
        await Promise.all([
          api.projectConfiguration(projectId),
          api.agents(),
          api.skills()
        ]);

      const config =
        configResult?.configuration ||
        configResult?.data ||
        configResult;

      const agentList = getList(agentResult, [
        "agents",
        "items",
        "results"
      ]);

      const skillList = getList(skillResult, [
        "skills",
        "items",
        "results"
      ]);

      setConfiguration(config);
      setAgents(agentList);
      setSkills(skillList);

      setSelectedAgents(
        (config?.agents || [])
          .map(item => String(getItemId(item)))
          .filter(id => id !== "undefined" && id !== "null")
      );

      setSelectedSkills(
        (config?.skills || [])
          .map(item => String(getItemId(item)))
          .filter(id => id !== "undefined" && id !== "null")
      );
    } catch (err) {
      setConfiguration(null);
      setError(err.message || "Unable to load project configuration.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (projectId) {
      loadConfiguration();
    } else {
      setConfiguration(null);
      setAgents([]);
      setSkills([]);
      setSelectedAgents([]);
      setSelectedSkills([]);
    }
  }, [projectId]);

  function toggleSelection(current, setCurrent, id) {
    const value = String(id);

    setCurrent(previous =>
      previous.includes(value)
        ? previous.filter(item => item !== value)
        : [...previous, value]
    );

    setSetupResult(null);
    setSuccess("");
  }

  function getSelectedIds(items, selected) {
    return items
      .filter(item => selected.includes(String(getItemId(item))))
      .map(getItemId)
      .filter(id => id !== undefined && id !== null);
  }

  async function saveConfiguration() {
    if (!projectId) return;

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      await api.saveProjectAgents(projectId, {
        agent_ids: getSelectedIds(agents, selectedAgents)
      });

      await api.saveProjectSkills(projectId, {
        skill_ids: getSelectedIds(skills, selectedSkills)
      });

      await loadConfiguration();

      setSuccess("Project configuration saved successfully.");
    } catch (err) {
      setError(err.message || "Unable to save configuration.");
    } finally {
      setSaving(false);
    }
  }

  async function startProjectSetup() {
    if (!projectId) return;

    setSettingUp(true);
    setError("");
    setSuccess("");
    setSetupResult(null);

    try {
      // The automated setup endpoint will be added to api.js.
      if (typeof api.configureProject !== "function") {
        throw new Error(
          "Automated setup API is not connected yet. The frontend API contract will be added next."
        );
      }

      const result = await api.configureProject(projectId, {
        agent_ids: getSelectedIds(agents, selectedAgents),
        skill_ids: getSelectedIds(skills, selectedSkills)
      });

      setSetupResult(result);
      setSuccess("Project setup request submitted successfully.");
    } catch (err) {
      setError(err.message || "Unable to start project setup.");
    } finally {
      setSettingUp(false);
    }
  }

  const totalSelected =
    selectedAgents.length + selectedSkills.length;

  const canConfigure =
    Boolean(projectId) &&
    Boolean(configuration) &&
    !loading &&
    !saving &&
    !settingUp;

  return (
    <div className="phase2-page">

      {/* PAGE HEADER */}
      <div className="phase2-heading">
        <div>
          <h1>Project Configuration</h1>
          <p>
            Configure agents, skills and runtime requirements
            for your cloned project.
          </p>
        </div>

        <button
          className="secondary-button"
          onClick={loadConfiguration}
          disabled={!projectId || loading}
        >
          {loading ? (
            <LoaderCircle className="spin" size={15} />
          ) : (
            <RefreshCw size={15} />
          )}
          Refresh
        </button>
      </div>

      {/* PROJECT SELECTOR */}
      <section className="phase2-section">
        <label className="phase2-label" htmlFor="phase2-project">
          SELECT PROJECT
        </label>

        <select
          id="phase2-project"
          className="phase2-select"
          value={projectId}
          onChange={event => {
            setProjectId(event.target.value);
            setSetupResult(null);
            setError("");
            setSuccess("");
          }}
        >
          <option value="">Choose a cloned project</option>

          {projects.map(project => (
            <option
              key={getProjectId(project)}
              value={String(getProjectId(project))}
            >
              {getProjectName(project)}
            </option>
          ))}
        </select>

        {selectedProject && (
          <div className="phase2-muted">
            <FolderOpen size={14} />
            {selectedProject.path ||
              selectedProject.local_path ||
              selectedProject.destination ||
              "Project location will be provided by the backend."}
          </div>
        )}

        {!projects.length && (
          <p className="phase2-muted">
            Clone a repository before configuring a project.
          </p>
        )}
      </section>

      {/* FEEDBACK */}
      {error && (
        <div className="phase2-error" role="alert">
          <AlertCircle size={17} />
          {error}
        </div>
      )}

      {success && (
        <div className="phase2-success" role="status">
          <CheckCircle2 size={17} />
          {success}
        </div>
      )}

      {/* LOADING */}
      {loading && (
        <div className="phase2-state">
          <LoaderCircle className="spin" size={22} />
          Loading project configuration...
        </div>
      )}

      {/* CONFIGURATION WORKSPACE */}
      {!loading && configuration && (
        <>
          {/* CONFIGURATION OVERVIEW */}
          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>Configuration overview</h2>
                <p>
                  Review the components selected for this project.
                </p>
              </div>
              <span className="phase2-count">
                {totalSelected} selected
              </span>
            </div>

            <div className="phase2-selection-list">
              <div className="phase2-selection-row">
                <Bot size={19} />
                <span>
                  <strong>Agents</strong>
                  <small>
                    {selectedAgents.length} agents selected
                  </small>
                </span>
              </div>

              <div className="phase2-selection-row">
                <Wrench size={19} />
                <span>
                  <strong>Skills</strong>
                  <small>
                    {selectedSkills.length} skills selected
                  </small>
                </span>
              </div>

              <div className="phase2-selection-row">
                <Settings2 size={19} />
                <span>
                  <strong>Engine connection</strong>
                  <small>
                    Existing Engine Connection settings will be
                    associated with this project during integration.
                  </small>
                </span>
              </div>
            </div>
          </section>

          {/* AGENTS */}
          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>
                  <Bot size={18} />
                  Available agents
                </h2>
                <p>
                  Select the agents this project should use.
                </p>
              </div>

              <span className="phase2-count">
                {selectedAgents.length} selected
              </span>
            </div>

            {agents.length ? (
              <div className="phase2-selection-list">
                {agents.map((agent, index) => {
                  const id = getItemId(agent);
                  const name = getItemName(agent);

                  return (
                    <label
                      className="phase2-selection-row"
                      key={id ?? index}
                    >
                      <input
                        type="checkbox"
                        checked={selectedAgents.includes(String(id))}
                        onChange={() =>
                          toggleSelection(
                            selectedAgents,
                            setSelectedAgents,
                            id
                          )
                        }
                        disabled={id == null}
                      />

                      <span>
                        <strong>{name}</strong>
                        <small>
                          {agent.description ||
                            "No description provided."}
                        </small>
                      </span>
                    </label>
                  );
                })}
              </div>
            ) : (
              <div className="phase2-state">
                No agents are currently available.
              </div>
            )}
          </section>

          {/* SKILLS */}
          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>
                  <Wrench size={18} />
                  Available skills
                </h2>
                <p>
                  Select the skills required by this project.
                </p>
              </div>

              <span className="phase2-count">
                {selectedSkills.length} selected
              </span>
            </div>

            {skills.length ? (
              <div className="phase2-selection-list">
                {skills.map((skill, index) => {
                  const id = getItemId(skill);
                  const name = getItemName(skill);

                  return (
                    <label
                      className="phase2-selection-row"
                      key={id ?? index}
                    >
                      <input
                        type="checkbox"
                        checked={selectedSkills.includes(String(id))}
                        onChange={() =>
                          toggleSelection(
                            selectedSkills,
                            setSelectedSkills,
                            id
                          )
                        }
                        disabled={id == null}
                      />

                      <span>
                        <strong>{name}</strong>
                        <small>
                          {skill.description ||
                            "No description provided."}
                        </small>
                      </span>
                    </label>
                  );
                })}
              </div>
            ) : (
              <div className="phase2-state">
                No skills are currently available.
              </div>
            )}
          </section>

          {/* AUTOMATED SETUP WORKFLOW */}
          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>Automated project setup</h2>
                <p>
                  The following tasks will prepare your project
                  for use with its configured AI runtime.
                </p>
              </div>
            </div>

            <div className="phase2-selection-list">
              {setupStages.map((stage, index) => {
                const StageIcon = stage.icon;

                return (
                  <div
                    className="phase2-selection-row"
                    key={stage.id}
                  >
                    <StageIcon size={19} />

                    <span>
                      <strong>{stage.title}</strong>
                      <small>{stage.description}</small>
                    </span>

                    <span className="phase2-muted">
                      <Circle size={13} />
                      Pending
                    </span>
                  </div>
                );
              })}
            </div>

            <div className="phase2-muted">
              <Info size={15} />
              Setup tasks will run through the backend once
              the corresponding APIs are connected.
            </div>
          </section>

          {/* GENERATED FILE PREVIEW */}
          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>Expected project files</h2>
                <p>
                  Files that the automated setup process is
                  expected to generate.
                </p>
              </div>
            </div>

            <div className="phase2-selection-list">
              {[
                {
                  name: "agent_config.yaml",
                  description: "Selected agent definitions"
                },
                {
                  name: "runtime_config.yaml",
                  description: "Runtime and engine configuration"
                },
                {
                  name: "AGENTS.md",
                  description: "Agent instructions and guidelines"
                },
                {
                  name: "SETUP_GUIDE.md",
                  description: "Project setup documentation"
                }
              ].map(file => (
                <div className="phase2-selection-row" key={file.name}>
                  <FileCode2 size={18} />
                  <span>
                    <strong>{file.name}</strong>
                    <small>{file.description}</small>
                  </span>
                  <span className="phase2-muted">Expected</span>
                </div>
              ))}
            </div>
          </section>

          {/* SETUP RESULT */}
          {setupResult && (
            <section className="phase2-section">
              <div className="phase2-section-heading">
                <div>
                  <h2>
                    <CheckCircle2 size={18} />
                    Setup response
                  </h2>
                  <p>
                    Response returned by the project setup API.
                  </p>
                </div>
              </div>

              <pre className="phase2-result">
                {JSON.stringify(setupResult, null, 2)}
              </pre>
            </section>
          )}

          {/* ACTION BAR */}
          <div className="phase2-action-bar">
            <span>
              {selectedAgents.length} agents ·{" "}
              {selectedSkills.length} skills
            </span>

            <div>
              <button
                className="secondary-button"
                onClick={saveConfiguration}
                disabled={!canConfigure}
              >
                {saving ? (
                  <LoaderCircle className="spin" size={16} />
                ) : (
                  <Save size={16} />
                )}
                {saving ? "Saving..." : "Save configuration"}
              </button>

              <button
                className="primary-button"
                onClick={startProjectSetup}
                disabled={!canConfigure}
              >
                {settingUp ? (
                  <LoaderCircle className="spin" size={16} />
                ) : (
                  <Play size={16} />
                )}
                {settingUp ? "Preparing..." : "Prepare project"}
                {!settingUp && <ChevronRight size={16} />}
              </button>
            </div>
          </div>
        </>
      )}

      {!loading && projectId && !configuration && !error && (
        <div className="phase2-state">
          <Settings2 size={27} />
          <strong>Configuration not loaded</strong>
          <span>
            Refresh or check the backend response.
          </span>
        </div>
      )}
    </div>
  );
}
