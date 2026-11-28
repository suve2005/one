
import { useEffect, useState } from "react";
import {
  Settings2,
  LoaderCircle,
  RefreshCw,
  Save,
  AlertCircle,
  CheckCircle2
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

function getList(data, keys) {
  if (Array.isArray(data)) return data;

  for (const key of keys) {
    if (Array.isArray(data?.[key])) {
      return data[key];
    }
  }

  return [];
}

function getItemId(item) {
  if (item == null) return null;

  if (typeof item !== "object") {
    return String(item);
  }

  const id = item.id ?? item.agent_id ?? item.skill_id;

  return id == null ? null : String(id);
}

function getSelectedIds(items) {
  if (!Array.isArray(items)) return [];

  return items
    .map(getItemId)
    .filter(id => id != null);
}

export default function ProjectConfiguration({ projects = [] }) {
  const [projectId, setProjectId] = useState("");
  const [configuration, setConfiguration] = useState(null);

  const [agents, setAgents] = useState([]);
  const [skills, setSkills] = useState([]);

  const [selectedAgents, setSelectedAgents] = useState([]);
  const [selectedSkills, setSelectedSkills] = useState([]);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    if (!projectId && projects.length > 0) {
      const firstId = getProjectId(projects[0]);

      if (firstId != null) {
        setProjectId(String(firstId));
      }
    }
  }, [projects, projectId]);

  async function loadConfiguration() {
    if (!projectId) return false;

    setLoading(true);
    setError("");
    setSuccess("");

    try {
      const [configResult, agentResult, skillResult] =
        await Promise.all([
          api.projectConfiguration(projectId),
          api.agents(),
          api.skills()
        ]);

      const config =
        configResult?.configuration ??
        configResult?.data ??
        configResult;

      const availableAgents = getList(
        agentResult,
        ["agents", "items", "results"]
      );

      const availableSkills = getList(
        skillResult,
        ["skills", "items", "results"]
      );

      setConfiguration(config);
      setAgents(availableAgents);
      setSkills(availableSkills);

      setSelectedAgents(
        getSelectedIds(config?.agents ?? config?.agent_ids)
      );

      setSelectedSkills(
        getSelectedIds(config?.skills ?? config?.skill_ids)
      );

      return true;
    } catch (err) {
      setConfiguration(null);
      setAgents([]);
      setSkills([]);
      setSelectedAgents([]);
      setSelectedSkills([]);

      setError(
        err.message || "Unable to load project configuration."
      );

      return false;
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (projectId) {
      setConfiguration(null);
      setResultReset();
      loadConfiguration();
    } else {
      setConfiguration(null);
      setAgents([]);
      setSkills([]);
      setSelectedAgents([]);
      setSelectedSkills([]);
    }
  }, [projectId]);

  function setResultReset() {
    setError("");
    setSuccess("");
    setSelectedAgents([]);
    setSelectedSkills([]);
  }

  function toggleSelection(setCurrent, id) {
    if (id == null) return;

    const normalizedId = String(id);

    setCurrent(previous =>
      previous.includes(normalizedId)
        ? previous.filter(value => value !== normalizedId)
        : [...previous, normalizedId]
    );
  }

  async function saveConfiguration() {
    if (!projectId || saving || loading) return;

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      await api.saveProjectAgents(projectId, {
        agent_ids: selectedAgents
      });

      await api.saveProjectSkills(projectId, {
        skill_ids: selectedSkills
      });

      const reloaded = await loadConfiguration();

      if (!reloaded) {
        setSuccess(
          "Configuration was saved, but the latest configuration could not be reloaded."
        );
      } else {
        setSuccess("Project configuration saved successfully.");
      }
    } catch (err) {
      setError(
        err.message || "Unable to save project configuration."
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="phase2-page">

      <div className="phase2-heading">
        <div>
          <h1>Configuration</h1>
          <p>
            Choose the agents and skills assigned to a cloned project.
          </p>
        </div>

        <button
          className="secondary-button"
          onClick={loadConfiguration}
          disabled={!projectId || loading || saving}
        >
          {loading ? (
            <LoaderCircle className="spin" size={15} />
          ) : (
            <RefreshCw size={15} />
          )}
          Refresh
        </button>
      </div>

      <section className="phase2-section">

        <label
          className="phase2-label"
          htmlFor="phase2-project"
        >
          SELECT PROJECT
        </label>

        <select
          id="phase2-project"
          className="phase2-select"
          value={projectId}
          onChange={e => setProjectId(e.target.value)}
          disabled={saving}
        >
          <option value="">Choose a cloned project</option>

          {projects.map((project, index) => {
            const id = getProjectId(project);

            if (id == null) return null;

            return (
              <option key={id ?? index} value={String(id)}>
                {getProjectName(project)}
              </option>
            );
          })}
        </select>

        {projects.length === 0 && (
          <p className="phase2-muted">
            Clone a repository before configuring a project.
          </p>
        )}

      </section>

      {error && (
        <div className="phase2-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {success && (
        <div className="phase2-success" role="status">
          <CheckCircle2 size={17} />
          <span>{success}</span>
        </div>
      )}

      {loading ? (

        <div className="phase2-state">
          <LoaderCircle className="spin" size={25} />
          <span>Loading project configuration...</span>
        </div>

      ) : configuration ? (

        <>

          <section className="phase2-section">

            <div className="phase2-section-heading">
              <div>
                <h2>Available agents</h2>
                <p>
                  Select the agents this project should use.
                </p>
              </div>

              <span className="phase2-count">
                {selectedAgents.length} selected
              </span>
            </div>

            <div className="phase2-selection-list">

              {agents.length > 0 ? (

                agents.map((agent, index) => {
                  const rawId = agent.id ?? agent.agent_id;
                  const id = rawId == null ? null : String(rawId);

                  const name =
                    agent.name ||
                    agent.agent_name ||
                    agent.title ||
                    "Unnamed agent";

                  return (
                    <label
                      className="phase2-selection-row"
                      key={id ?? index}
                    >
                      <input
                        type="checkbox"
                        checked={
                          id != null && selectedAgents.includes(id)
                        }
                        onChange={() =>
                          toggleSelection(setSelectedAgents, id)
                        }
                        disabled={id == null || saving}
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
                })

              ) : (

                <div className="phase2-state">
                  <Settings2 size={24} />
                  <strong>No agents available</strong>
                  <span>
                    No agents were returned by the backend.
                  </span>
                </div>

              )}

            </div>
          </section>

          <section className="phase2-section">

            <div className="phase2-section-heading">
              <div>
                <h2>Available skills</h2>
                <p>
                  Select the skills this project should use.
                </p>
              </div>

              <span className="phase2-count">
                {selectedSkills.length} selected
              </span>
            </div>

            <div className="phase2-selection-list">

              {skills.length > 0 ? (

                skills.map((skill, index) => {
                  const rawId = skill.id ?? skill.skill_id;
                  const id = rawId == null ? null : String(rawId);

                  const name =
                    skill.name ||
                    skill.skill_name ||
                    skill.title ||
                    "Unnamed skill";

                  return (
                    <label
                      className="phase2-selection-row"
                      key={id ?? index}
                    >
                      <input
                        type="checkbox"
                        checked={
                          id != null && selectedSkills.includes(id)
                        }
                        onChange={() =>
                          toggleSelection(setSelectedSkills, id)
                        }
                        disabled={id == null || saving}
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
                })

              ) : (

                <div className="phase2-state">
                  <Settings2 size={24} />
                  <strong>No skills available</strong>
                  <span>
                    No skills were returned by the backend.
                  </span>
                </div>

              )}

            </div>
          </section>

          <div className="phase2-action-bar">

            <span>
              {selectedAgents.length} agents ·{" "}
              {selectedSkills.length} skills selected
            </span>

            <button
              className="primary-button"
              onClick={saveConfiguration}
              disabled={saving || loading}
            >
              {saving ? (
                <LoaderCircle className="spin" size={16} />
              ) : (
                <Save size={16} />
              )}

              {saving ? "Saving..." : "Save configuration"}
            </button>

          </div>

        </>

      ) : projectId && !error ? (

        <div className="phase2-state">
          <Settings2 size={27} />
          <strong>Configuration not loaded</strong>
          <span>
            Refresh or check the backend response.
          </span>
        </div>

      ) : null}

    </div>
  );
}
