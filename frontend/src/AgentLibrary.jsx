
import { useEffect, useMemo, useState } from "react";
import {
  Bot,
  Search,
  RefreshCw,
  ChevronRight,
  X,
  LoaderCircle,
  AlertCircle
} from "lucide-react";

import { api, unwrapList } from "./api";
import "./styles.css";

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
      setError(err.message || "Unable to load agents.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAgents();
  }, []);

  const filteredAgents = useMemo(() => {
    const term = search.toLowerCase().trim();

    return agents.filter(agent => {
      const searchable = [
        getName(agent),
        agent.description,
        agent.type,
        agent.category
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      return searchable.includes(term);
    });
  }, [agents, search]);

  async function openDetails(agent) {
    setSelected(agent);
    setError("");

    const id = getId(agent);

    if (id == null) return;

    setDetailLoading(true);

    try {
      const result = await api.agent(id);

      setSelected(
        result?.agent ||
        result?.data ||
        result
      );
    } catch (err) {
      setError(err.message || "Unable to load agent details.");
    } finally {
      setDetailLoading(false);
    }
  }

  function closeDetails() {
    setSelected(null);
    setDetailLoading(false);
  }

  return (
    <div className="phase2-page">

      {/* PAGE HEADER */}

      <div className="phase2-heading">
        <div>
          <h1>Agent Library</h1>
          <p>
            Discover and explore the agents available in your workspace.
          </p>
        </div>

        <button
          className="secondary-button"
          onClick={loadAgents}
          disabled={loading}
        >
          <RefreshCw size={15} />
          Refresh
        </button>
      </div>

      {/* SEARCH */}

      <div className="phase2-toolbar">
        <label className="phase2-search">
          <Search size={17} />

          <input
            type="text"
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search agents..."
          />
        </label>

        <span className="phase2-count">
          {filteredAgents.length} agents
        </span>
      </div>

      {/* ERROR MESSAGE */}

      {error && (
        <div className="phase2-error">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {/* LOADING STATE */}

      {loading ? (
        <div className="phase2-state">
          <LoaderCircle className="spin" size={25} />
          <span>Loading agents from backend...</span>
        </div>

      ) : filteredAgents.length === 0 ? (

        /* EMPTY STATE */

        <div className="phase2-state">
          <Bot size={28} />

          <strong>No agents found</strong>

          <span>
            {search
              ? "Try changing your search."
              : "The backend returned no available agents."}
          </span>
        </div>

      ) : (

        /* AGENT CARDS */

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
                  <span className="phase2-tag">
                    {agent.type}
                  </span>
                )}
              </div>

              <ChevronRight size={17} />
            </button>
          ))}
        </div>
      )}

      {/* AGENT DETAILS PANEL */}

      {selected && (
        <div
          className="phase2-overlay"
          onClick={closeDetails}
        >
          <section
            className="phase2-detail-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="agent-detail-title"
            onClick={e => e.stopPropagation()}
          >
            <div className="phase2-detail-header">
              <div>
                <div className="eyebrow">
                  AGENT DETAILS
                </div>

                <h2 id="agent-detail-title">
                  {getName(selected)}
                </h2>
              </div>

              <button
                className="secondary-button"
                onClick={closeDetails}
                aria-label="Close agent details"
              >
                <X size={18} />
              </button>
            </div>

            {detailLoading ? (
              <div className="phase2-state">
                <LoaderCircle className="spin" size={25} />
                <span>Loading details...</span>
              </div>
            ) : (
              <div className="phase2-detail-content">
                {Object.entries(selected).map(([key, value]) => (
                  <div
                    className="phase2-detail-row"
                    key={key}
                  >
                    <span>
                      {key.replaceAll("_", " ")}
                    </span>

                    <strong>
                      {typeof value === "object" && value !== null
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
