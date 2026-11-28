
import { useEffect, useState } from "react";
import {
  ShieldCheck,
  LoaderCircle,
  AlertCircle,
  CheckCircle2,
  RefreshCw
} from "lucide-react";

import { api } from "./api";
import "./styles.css";

export default function CompatibilityValidation({ projects = [] }) {
  const [projectId, setProjectId] = useState("");
  const [configuration, setConfiguration] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [validating, setValidating] = useState(false);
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

  async function loadConfiguration() {
    if (!projectId) {
      setConfiguration(null);
      return;
    }

    setLoading(true);
    setError("");
    setResult(null);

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
        err.message || "Unable to load project configuration."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (projectId) {
      loadConfiguration();
    } else {
      setConfiguration(null);
      setResult(null);
    }
  }, [projectId]);

  async function validate() {
    if (!projectId) {
      setError("Please select a project first.");
      return;
    }

    setValidating(true);
    setError("");
    setResult(null);

    try {
      const response = await api.validateConfiguration(
        projectId,
        {}
      );

      setResult(
        response?.result ??
        response?.data ??
        response
      );
    } catch (err) {
      setError(
        err.message || "Configuration validation failed."
      );
    } finally {
      setValidating(false);
    }
  }

  return (
    <div className="phase2-page">

      <div className="phase2-heading">
        <div>
          <h1>Compatibility & Validation</h1>
          <p>
            Review and validate a project's agent and skill configuration.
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

      <section className="phase2-section">
        <label
          className="phase2-label"
          htmlFor="validation-project"
        >
          SELECT PROJECT
        </label>

        <select
          id="validation-project"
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
          <ShieldCheck size={27} />
          <strong>Select a project</strong>
          <span>
            Choose a project to view its configuration and run validation.
          </span>
        </div>
      )}

      {loading ? (
        <div className="phase2-state">
          <LoaderCircle className="spin" size={25} />
          <span>Loading project configuration...</span>
        </div>
      ) : configuration ? (
        <section className="phase2-section">

          <div className="phase2-section-heading">
            <div>
              <h2>Current configuration</h2>
              <p>
                Review the agents and skills configured for this project.
              </p>
            </div>
          </div>

          <pre className="phase2-json">
            {JSON.stringify(configuration, null, 2)}
          </pre>

          <button
            className="primary-button"
            onClick={validate}
            disabled={validating || loading}
          >
            {validating ? (
              <LoaderCircle className="spin" size={16} />
            ) : (
              <ShieldCheck size={16} />
            )}

            {validating
              ? "Validating..."
              : "Validate configuration"}
          </button>

        </section>
      ) : null}

      {result && (
        <section className="phase2-section">

          <div className="phase2-section-heading">
            <div>
              <h2>Validation result</h2>
              <p>
                Review the compatibility checks returned by the backend.
              </p>
            </div>

            <CheckCircle2 size={21} />
          </div>

          <pre className="phase2-json">
            {JSON.stringify(result, null, 2)}
          </pre>

        </section>
      )}

    </div>
  );
}
