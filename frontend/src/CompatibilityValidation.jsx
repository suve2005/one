
import { useEffect, useState } from "react";
import {
  ShieldCheck, LoaderCircle, AlertCircle,
  CheckCircle2, RefreshCw
} from "lucide-react";

import { api } from "./api";
import "./phase2.css";

export default function CompatibilityValidation({ projects = [] }) {
  const [projectId, setProjectId] = useState("");
  const [configuration, setConfiguration] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [validating, setValidating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!projectId && projects.length) {
      setProjectId(String(projects[0].id ?? projects[0].project_id));
    }
  }, [projects, projectId]);

  async function loadConfiguration() {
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
    if (projectId) {
      setResult(null);
      loadConfiguration();
    }
  }, [projectId]);

  async function validate() {
    setValidating(true);
    setError("");
    setResult(null);

    try {
      const response = await api.validateConfiguration(projectId, {});
      setResult(response?.result || response?.data || response);
    } catch (err) {
      setError(err.message);
    } finally {
      setValidating(false);
    }
  }

  return (
    <div className="phase2-page">
      <div className="phase2-heading">
        <div>
          <h1>Compatibility & Validation</h1>
          <p>Review and validate a project's agent and skill configuration.</p>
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
          Loading configuration...
        </div>
      ) : configuration ? (
        <section className="phase2-section">
          <h2>Current configuration</h2>
          <pre className="phase2-json">
            {JSON.stringify(configuration, null, 2)}
          </pre>

          <button
            className="primary-button"
            onClick={validate}
            disabled={validating}
          >
            {validating
              ? <LoaderCircle className="spin" size={16} />
              : <ShieldCheck size={16} />}
            {validating ? "Validating..." : "Validate configuration"}
          </button>
        </section>
      ) : null}

      {result && (
        <section className="phase2-section">
          <div className="phase2-section-heading">
            <h2>Validation result</h2>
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
