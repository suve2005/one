
import { useEffect, useState } from "react";
import {
  ClipboardList,
  LoaderCircle,
  RefreshCw,
  AlertCircle
} from "lucide-react";

import { api } from "./api";
import "./styles.css";

export default function ConfigurationSummary({ projects = [] }) {
  const [projectId, setProjectId] = useState("");
  const [configuration, setConfiguration] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!projectId && projects.length > 0) {
      const firstProjectId =
        projects[0].id ?? projects[0].project_id;

      if (firstProjectId != null) {
        setProjectId(String(firstProjectId));
      }
    }
  }, [projects, projectId]);

  async function loadSummary() {
    if (!projectId) {
      setConfiguration(null);
      return;
    }

    setLoading(true);
    setError("");

    try {
      const response = await api.projectConfiguration(projectId);

      setConfiguration(
        response?.configuration ??
        response?.data ??
        response
      );
    } catch (err) {
      setConfiguration(null);
      setError(
        err.message || "Unable to load the saved configuration."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (projectId) {
      loadSummary();
    } else {
      setConfiguration(null);
    }
  }, [projectId]);

  return (
    <div className="phase2-page">

      <div className="phase2-heading">
        <div>
          <h1>Configuration Summary</h1>
          <p>
            Review the saved configuration for your selected project.
          </p>
        </div>

        <button
          className="secondary-button"
          onClick={loadSummary}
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

      <section className="phase2-section">

        <label
          className="phase2-label"
          htmlFor="summary-project"
        >
          SELECT PROJECT
        </label>

        <select
          id="summary-project"
          className="phase2-select"
          value={projectId}
          onChange={e => setProjectId(e.target.value)}
        >
          <option value="">Choose a project</option>

          {projects.map((project, index) => {
            const id = project.id ?? project.project_id;

            if (id == null) return null;

            return (
              <option key={id ?? index} value={String(id)}>
                {project.name ||
                  project.project_name ||
                  project.repository_name ||
                  `Project ${id}`}
              </option>
            );
          })}
        </select>

        {projects.length === 0 && (
          <p className="phase2-muted">
            No projects are available. Connect or clone a project first.
          </p>
        )}

      </section>

      {error && (
        <div className="phase2-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {!projectId && projects.length > 0 && (
        <div className="phase2-state">
          <ClipboardList size={27} />
          <strong>Select a project</strong>
          <span>
            Choose a project to view its saved configuration.
          </span>
        </div>
      )}

      {loading ? (
        <div className="phase2-state">
          <LoaderCircle className="spin" size={25} />
          <span>Loading saved configuration...</span>
        </div>
      ) : configuration ? (

        <section className="phase2-section">

          <div className="phase2-section-heading">
            <div>
              <h2>Saved project configuration</h2>
              <p>
                Current configuration details returned by the backend.
              </p>
            </div>

            <ClipboardList size={20} />
          </div>

          <pre className="phase2-json">
            {JSON.stringify(configuration, null, 2)}
          </pre>

        </section>

      ) : projectId && !error ? (

        <div className="phase2-state">
          <ClipboardList size={27} />
          <strong>No configuration found</strong>
          <span>
            No saved configuration was returned for this project.
          </span>
        </div>

      ) : null}

    </div>
  );
}
