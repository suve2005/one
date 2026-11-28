
import { useEffect, useState } from "react";
import {
  Settings2, LoaderCircle, RefreshCw,
  Save, AlertCircle, CheckCircle2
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
    if (Array.isArray(data?.[key])) return data[key];
  }

  return [];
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
    if (!projectId && projects.length) {
      setProjectId(String(getProjectId(projects[0])));
    }
  }, [projects, projectId]);

  async function loadConfiguration() {
    if (!projectId) return;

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
        configResult?.configuration ||
        configResult?.data ||
        configResult;

      setConfiguration(config);

      setAgents(getList(agentResult, ["agents", "items", "results"]));
      setSkills(getList(skillResult, ["skills", "items", "results"]));

      setSelectedAgents(
        (config?.agents || []).map(item =>
          item.id ?? item.agent_id
        ).filter(id => id != null)
      );

      setSelectedSkills(
        (config?.skills || []).map(item =>
          item.id ?? item.skill_id
        ).filter(id => id != null)
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (projectId) loadConfiguration();
  }, [projectId]);

  function toggleSelection(current, setCurrent, id) {
    setCurrent(previous =>
      previous.includes(id)
        ? previous.filter(value => value !== id)
        : [...previous, id]
    );
  }

  async function saveConfiguration() {
    if (!projectId) return;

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

      await loadConfiguration();

      setSuccess("Project configuration saved.");
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="phase2-page">
      <div className="phase2-heading">
        <div>
          <h1>Configuration</h1>
          <p>Choose the agents and skills assigned to a cloned project.</p>
        </div>

        <button
          className="secondary-button"
          onClick={loadConfiguration}
          disabled={!projectId || loading}
        >
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      <section className="phase2-section">
        <label className="phase2-label" htmlFor="phase2-project">
          SELECT PROJECT
        </label>

        <select
          id="phase2-project"
          className="phase2-select"
          value={projectId}
          onChange={e => setProjectId(e.target.value)}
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

        {!projects.length && (
          <p className="phase2-muted">
            Clone a repository before configuring a project.
          </p>
        )}
      </section>

      {error && (
        <div className="phase2-error">
          <AlertCircle size={17} /> {error}
        </div>
      )}

      {success && (
        <div className="phase2-success">
          <CheckCircle2 size={17} /> {success}
        </div>
      )}

      {loading ? (
        <div className="phase2-state">
          <LoaderCircle className="spin" />
          Loading project configuration...
        </div>
      ) : configuration ? (
        <>
          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>Available agents</h2>
                <p>Select the agents this project should use.</p>
              </div>
              <span className="phase2-count">
                {selectedAgents.length} selected
              </span>
            </div>

            <div className="phase2-selection-list">
              {agents.map((agent, index) => {
                const id = agent.id ?? agent.agent_id;
                const name =
                  agent.name || agent.agent_name || agent.title || "Agent";

                return (
                  <label className="phase2-selection-row" key={id ?? index}>
                    <input
                      type="checkbox"
                      checked={selectedAgents.includes(id)}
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
                      <small>{agent.description || "No description provided."}</small>
                    </span>
                  </label>
                );
              })}
            </div>
          </section>

          <section className="phase2-section">
            <div className="phase2-section-heading">
              <div>
                <h2>Available skills</h2>
                <p>Select the skills this project should use.</p>
              </div>
              <span className="phase2-count">
                {selectedSkills.length} selected
              </span>
            </div>

            <div className="phase2-selection-list">
              {skills.map((skill, index) => {
                const id = skill.id ?? skill.skill_id;
                const name =
                  skill.name || skill.skill_name || skill.title || "Skill";

                return (
                  <label className="phase2-selection-row" key={id ?? index}>
                    <input
                      type="checkbox"
                      checked={selectedSkills.includes(id)}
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
                      <small>{skill.description || "No description provided."}</small>
                    </span>
                  </label>
                );
              })}
            </div>
          </section>

          <div className="phase2-action-bar">
            <span>
              {selectedAgents.length} agents · {selectedSkills.length} skills
            </span>

            <button
              className="primary-button"
              onClick={saveConfiguration}
              disabled={saving}
            >
              {saving
                ? <LoaderCircle className="spin" size={16} />
                : <Save size={16} />}
              {saving ? "Saving..." : "Save configuration"}
            </button>
          </div>
        </>
      ) : projectId ? (
        <div className="phase2-state">
          <Settings2 size={27} />
          <strong>Configuration not loaded</strong>
          <span>Refresh or check the backend response.</span>
        </div>
      ) : null}
    </div>
  );
}
