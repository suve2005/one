
import { useEffect, useMemo, useState } from "react";
import {
  Layers,
  Search,
  RefreshCw,
  ChevronRight,
  X,
  LoaderCircle,
  AlertCircle,
  FileText,
  FolderOpen
} from "lucide-react";

import { api, unwrapList } from "./api";
import "./styles.css";

function getId(item) {
  return item?.id;
}

function getName(item) {
  return item?.name || "Unnamed skill";
}

function getDomainName(skill) {
  return skill?.domain_name || "Uncategorized";
}

function formatMetadata(value) {
  if (value == null) return "—";

  if (typeof value === "object") {
    return JSON.stringify(value, null, 2);
  }

  return String(value);
}

export default function SkillsLibrary() {
  const [skills, setSkills] = useState([]);
  const [domains, setDomains] = useState([]);

  const [totalSkills, setTotalSkills] = useState(0);
  const [domain, setDomain] = useState("All");
  const [search, setSearch] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [domainError, setDomainError] = useState("");

  const [selected, setSelected] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");

  async function loadSkills() {
    setLoading(true);
    setError("");
    setDomainError("");

    const skillsPromise = api.skills();
    const domainsPromise = api.skillDomains();

    let skillsLoaded = false;

    try {
      const result = await skillsPromise;
      const items = unwrapList(result, ["items"]);

      setSkills(items);
      setTotalSkills(result?.total ?? items.length);

      skillsLoaded = true;
    } catch (err) {
      setSkills([]);
      setTotalSkills(0);
      setError(err.message || "Unable to load skills.");
    } finally {
      setLoading(false);
    }

    try {
      const result = await domainsPromise;
      setDomains(unwrapList(result, ["domains"]));
    } catch (err) {
      setDomains([]);
      setDomainError(
        err.message || "Unable to load skill domains."
      );
    }

    return skillsLoaded;
  }

  useEffect(() => {
    loadSkills();
  }, []);

  const filteredSkills = useMemo(() => {
    const term = search.trim().toLowerCase();

    return skills.filter(skill => {
      const matchesDomain =
        domain === "All" || skill.domain_id === domain;

      const searchable = [
        getName(skill),
        skill.description,
        skill.domain_name,
        skill.source_path
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      return matchesDomain && searchable.includes(term);
    });
  }, [skills, domain, search]);

  async function openDetails(skill) {
    setSelected(skill);
    setDetailError("");

    const id = getId(skill);

    if (!id) {
      setDetailError(
        "This skill does not have a valid identifier."
      );
      return;
    }

    setDetailLoading(true);

    try {
      const result = await api.skill(id);

      const detail =
        result?.skill ||
        result?.data ||
        result;

      setSelected(detail);
    } catch (err) {
      setDetailError(
        err.message || "Unable to load skill details."
      );
    } finally {
      setDetailLoading(false);
    }
  }

  function closeDetails() {
    setSelected(null);
    setDetailLoading(false);
    setDetailError("");
  }

  return (
    <div className="phase2-page">

      {/* Page heading */}

      <div className="phase2-heading">
        <div>
          <h1>Skills Library</h1>
          <p>
            Explore and discover available engineering skills.
          </p>
        </div>

        <button
          className="secondary-button"
          onClick={loadSkills}
          disabled={loading}
        >
          {loading ? (
            <LoaderCircle className="spin" size={15} />
          ) : (
            <RefreshCw size={15} />
          )}
          Refresh
        </button>
      </div>

      {/* Search and skill count */}

      <div className="phase2-toolbar">

        <label className="phase2-search">
          <Search size={17} />

          <input
            type="text"
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder="Search all skills..."
          />
        </label>

        <span className="phase2-count">
          {filteredSkills.length} of {totalSkills} skills
        </span>

      </div>

      {/* Domain filters */}

      <div className="phase2-filters">

        <button
          className={domain === "All" ? "active" : ""}
          onClick={() => setDomain("All")}
        >
          All skills
          <span style={{ marginLeft: 6, opacity: 0.65 }}>
            {totalSkills}
          </span>
        </button>

        {domains.map(item => (
          <button
            key={item.id}
            className={domain === item.id ? "active" : ""}
            onClick={() => setDomain(item.id)}
          >
            {item.name}

            <span style={{ marginLeft: 6, opacity: 0.65 }}>
              {item.skill_count}
            </span>
          </button>
        ))}

      </div>

      {/* Error messages */}

      {error && (
        <div className="phase2-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {domainError && !error && (
        <div className="phase2-error" role="status">
          <AlertCircle size={17} />
          <span>
            Skills loaded, but domain filters are unavailable.
          </span>
        </div>
      )}

      {/* Individual skill cards */}

      {loading ? (

        <div className="phase2-state">
          <LoaderCircle className="spin" size={25} />
          <span>Loading skills from backend...</span>
        </div>

      ) : error ? (

        <div className="phase2-state">
          <AlertCircle size={28} />
          <strong>Unable to load skills</strong>
          <span>
            Check your backend connection and authentication.
          </span>

          <button
            className="secondary-button"
            onClick={loadSkills}
          >
            <RefreshCw size={15} />
            Try again
          </button>
        </div>

      ) : filteredSkills.length === 0 ? (

        <div className="phase2-state">
          <Layers size={28} />
          <strong>No skills found</strong>
          <span>
            {search || domain !== "All"
              ? "Try changing your search or domain filter."
              : "The backend returned no available skills."}
          </span>
        </div>

      ) : (

        <div className="phase2-skill-grid">

          {filteredSkills.map((skill, index) => (
            <button
              className="phase2-skill-card"
              key={getId(skill) || index}
              onClick={() => openDetails(skill)}
            >
              <div className="phase2-skill-icon">
                <FileText size={17} />
              </div>

              <div className="phase2-skill-info">

                <strong>{getName(skill)}</strong>

                <p>
                  {skill.description || "No description provided."}
                </p>

                <span className="phase2-tag">
                  {getDomainName(skill)}
                </span>

              </div>

              <ChevronRight
                size={15}
                className="phase2-skill-arrow"
              />
            </button>
          ))}

        </div>
      )}

      {/* Skill details */}

      {selected && (
        <div
          className="phase2-overlay"
          onClick={closeDetails}
        >
          <section
            className="phase2-detail-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="skill-detail-title"
            onClick={event => event.stopPropagation()}
          >

            <div className="phase2-detail-header">

              <div>
                <div className="eyebrow">
                  SKILL DETAILS
                </div>

                <h2 id="skill-detail-title">
                  {getName(selected)}
                </h2>
              </div>

              <button
                className="secondary-button"
                onClick={closeDetails}
                aria-label="Close skill details"
              >
                <X size={18} />
              </button>

            </div>

            {detailLoading ? (

              <div className="phase2-state">
                <LoaderCircle className="spin" size={25} />
                <span>Loading skill details...</span>
              </div>

            ) : detailError ? (

              <div className="phase2-error" role="alert">
                <AlertCircle size={17} />
                <span>{detailError}</span>
              </div>

            ) : (

              <div className="phase2-detail-content">

                <div className="phase2-detail-row">
                  <span>Domain</span>
                  <strong>{getDomainName(selected)}</strong>
                </div>

                <div className="phase2-detail-row">
                  <span>Description</span>
                  <strong>
                    {selected.description || "No description provided."}
                  </strong>
                </div>

                <div className="phase2-detail-row">
                  <span>Source path</span>
                  <strong>{selected.source_path || "—"}</strong>
                </div>

                <div className="phase2-detail-row">
                  <span>Skill ID</span>
                  <strong>{selected.id || "—"}</strong>
                </div>

                {selected.content && (
                  <div style={{ marginTop: 24 }}>
                    <h3>
                      <FileText
                        size={17}
                        style={{
                          display: "inline",
                          verticalAlign: "middle",
                          marginRight: 8
                        }}
                      />
                      Full skill instructions
                    </h3>

                    <pre
                      style={{
                        whiteSpace: "pre-wrap",
                        overflowWrap: "anywhere",
                        fontFamily: "inherit",
                        lineHeight: 1.7,
                        marginTop: 12
                      }}
                    >
                      {selected.content}
                    </pre>
                  </div>
                )}

                {selected.frontmatter &&
                  Object.keys(selected.frontmatter).length > 0 && (
                    <div style={{ marginTop: 24 }}>
                      <h3>
                        <FolderOpen
                          size={17}
                          style={{
                            display: "inline",
                            verticalAlign: "middle",
                            marginRight: 8
                          }}
                        />
                        Skill metadata
                      </h3>

                      <pre
                        style={{
                          whiteSpace: "pre-wrap",
                          overflowWrap: "anywhere",
                          fontFamily: "inherit",
                          lineHeight: 1.6,
                          marginTop: 12
                        }}
                      >
                        {formatMetadata(selected.frontmatter)}
                      </pre>
                    </div>
                  )}

              </div>

            )}

          </section>
        </div>
      )}

    </div>
  );
}
