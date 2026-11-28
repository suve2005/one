
import { useEffect, useMemo, useState } from "react";
import {
  Bot, Search, RefreshCw, ChevronRight,
  X, LoaderCircle, AlertCircle
} from "lucide-react";

import { api, unwrapList } from "./api";
import "./phase2.css";

function getId(item) {
  return item.id ?? item.agent_id ?? item.name;
}

function getName(item) {
  return item.name ?? item.agent_name ?? item.title ?? "Unnamed agent";
}

export default function AgentLibrary() {
  const [agents, setAgents] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  async function loadAgents() {
    setLoading(true);
    setError("");

    try {
      const result = await api.agents();

      setAgents(
        unwrapList(result, ["agents", "items", "results"])
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAgents();
  }, []);

  const filteredAgents = useMemo(() => {
    const term = search.toLowerCase();

    return agents.filter(agent => {
      const searchable = [
        getName(agent),
        agent.description,
        agent.type,
        agent.category
      ].filter(Boolean).join(" ").toLowerCase();

      return searchable.includes(term);
    });
  }, [agents, search]);

  async function openDetails(agent) {
    setSelected(agent);

    const id = getId(agent);
    if (id == null) return;

    setDetailLoading(true);

    try {
      const result = await api.agent(id);
      setSelected(result?.agent || result?.data || result);
    } catch (err) {
      setError(err.message);
    } finally {
      setDetailLoading(false);
    }
  }

  return (
    <div className="phase2-page">
      <div className="phase2-heading">
        <div>
          <h1>Agent Library</h1>
          <p>Discover and explore the agents available in your workspace.</p>
        </div>

        <button className="secondary-button" onClick={loadAgents}>
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      <div className="phase2-toolbar">
        <label className="phase2-search">
          <Search size={17} />
          <input
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search agents..."
          />
        </label>

        <span className="phase2-count">
          {filteredAgents.length} agents
        </span>
      </div>

      {error && (
        <div className="phase2-error">
          <AlertCircle size={17} />
          {error}
        </div>
      )}

      {loading ? (
        <div className="phase2-state">
          <LoaderCircle className="spin" />
          Loading agents from backend...
        </div>
      ) : filteredAgents.length === 0 ? (
        <div className="phase2-state">
          <Bot size={28} />
          <strong>No agents found</strong>
          <span>
            The backend returned no matching agents.
          </span>
        </div>
      ) : (
        <div className="phase2-card-grid">
          {filteredAgents.map((agent, index) => (
            <button
              className="phase2-library-card"
              key={getId(agent) ?? index}
              onClick={() => openDetails(agent)}
            >
              <div className="phase2-card-icon">
                <Bot size={20} />
              </div>

              <div className="phase2-card-content">
                <strong>{getName(agent)}</strong>
                <p>
                  {agent.description || "No description provided."}
                </p>

                {agent.type && (
                  <span className="phase2-tag">{agent.type}</span>
                )}
              </div>

              <ChevronRight size={17} />
            </button>
          ))}
        </div>
      )}

      {selected && (
        <div className="phase2-overlay" onClick={() => setSelected(null)}>
          <section
            className="phase2-detail-panel"
            onClick={e => e.stopPropagation()}
          >
            <div className="phase2-detail-header">
              <div>
                <div className="eyebrow">AGENT DETAILS</div>
                <h2>{getName(selected)}</h2>
              </div>

              <button
                className="icon-button"
                onClick={() => setSelected(null)}
              >
                <X size={18} />
              </button>
            </div>

            {detailLoading ? (
              <div className="phase2-state">
                <LoaderCircle className="spin" />
                Loading details...
              </div>
            ) : (
              <div className="phase2-detail-content">
                {Object.entries(selected).map(([key, value]) => (
                  <div className="phase2-detail-row" key={key}>
                    <span>{key.replaceAll("_", " ")}</span>
                    <strong>
                      {typeof value === "object"
                        ? JSON.stringify(value, null, 2)
                        : String(value ?? "—")}
                    </strong>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
