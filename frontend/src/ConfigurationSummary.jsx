
import { useEffect, useState } from "react";
import {
  ClipboardList, LoaderCircle, RefreshCw, AlertCircle
} from "lucide-react";

import { api } from "./api";
import "./styles.css";

export default function ConfigurationSummary({ projects = [] }) {
  const [projectId, setProjectId] = useState("");
  const [configuration, setConfiguration] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!projectId && projects.length) {
      setProjectId(String(projects[0].id ?? projects[0].project_id));
    }
  }, [projects, projectId]);

  async function loadSummary() {
    if (!projectId) return;

    setLoading(true);
    setError("");

    try {
      const response = await api.projectConfiguration(projectId);

      setConfiguration(
        response?.configuration || response?.data || response
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (projectId) loadSummary();
  }, [projectId]);

  return (
    <div className="phase2-page">
      <div className="phase2-heading">
        <div>
          <h1>Configuration Summary</h1>
          <p>Review the saved configuration for your selected project.</p>
        </div>

        <button
          className="secondary-button"
          onClick={loadSummary}
          disabled={!projectId || loading}
        >
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      <section className="phase2-section">
        <label className="phase2-label">SELECT PROJECT</label>

        <select
          className="phase2-select"
          value={projectId}
          onChange={e => setProjectId(e.target.value)}
        >
          <option value="">Choose a project</option>

          {projects.map(project => {
            const id = project.id ?? project.project_id;

            return (
              <option key={id} value={String(id)}>
                {project.name || project.project_name || project.repository_name || `Project ${id}`}
              </option>
            );
          })}
        </select>
      </section>

      {error && (
        <div className="phase2-error">
          <AlertCircle size={17} /> {error}
        </div>
      )}

      {loading ? (
        <div className="phase2-state">
          <LoaderCircle className="spin" />
          Loading saved configuration...
        </div>
      ) : configuration ? (
        <section className="phase2-section">
          <div className="phase2-section-heading">
            <h2>Saved project configuration</h2>
            <ClipboardList size={20} />
          </div>

          <pre className="phase2-json">
            {JSON.stringify(configuration, null, 2)}
          </pre>
        </section>
      ) : null}
    </div>
  );
}
