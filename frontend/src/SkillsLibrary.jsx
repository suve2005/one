
import { useEffect, useMemo, useState } from "react";
import {
  Layers,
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
  return item.id ?? item.skill_id ?? item.name;
}

function getName(item) {
  return item.name ?? item.skill_name ?? item.title ?? "Unnamed skill";
}

export default function SkillsLibrary() {
  const [skills, setSkills] = useState([]);
  const [domains, setDomains] = useState([]);
  const [domain, setDomain] = useState("All");
  const [search, setSearch] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selected, setSelected] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  async function loadSkills() {
    setLoading(true);
    setError("");

    try {
      const [skillResult, domainResult] = await Promise.all([
        api.skills(),
        api.skillDomains()
      ]);

      setSkills(
        unwrapList(skillResult, ["skills", "items", "results"])
      );

      setDomains(
        unwrapList(domainResult, ["domains", "items", "results"])
      );
    } catch (err) {
      setError(err.message || "Unable to load skills.");
      setSkills([]);
      setDomains([]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadSkills();
  }, []);

  const domainNames = useMemo(() => {
    return [
      ...new Set(
        domains
          .map(item =>
            typeof item === "string"
              ? item
              : item.name ?? item.domain ?? item.label
          )
          .filter(Boolean)
      )
    ];
  }, [domains]);

  const filteredSkills = useMemo(() => {
    const term = search.toLowerCase().trim();

    return skills.filter(skill => {
      const skillDomain = skill.domain ?? skill.category ?? "";

      const matchesDomain =
        domain === "All" || skillDomain === domain;

      const searchable = [
        getName(skill),
        skill.description,
        skillDomain
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      return matchesDomain && searchable.includes(term);
    });
  }, [skills, domain, search]);

  async function openDetails(skill) {
    setSelected(skill);
    setError("");

    const id = getId(skill);

    if (id == null) return;

    setDetailLoading(true);

    try {
      const result = await api.skill(id);

      setSelected(
        result?.skill ||
        result?.data ||
        result
      );
    } catch (err) {
      setError(err.message || "Unable to load skill details.");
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

      <div className="phase2-heading">
        <div>
          <h1>Skills Library</h1>
          <p>
            Explore available skills and their domains.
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

      <div className="phase2-toolbar">

        <label className="phase2-search">
          <Search size={17} />

          <input
            type="text"
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search skills..."
          />
        </label>

        <span className="phase2-count">
          {filteredSkills.length} skills
        </span>

      </div>

      <div className="phase2-filters">

        <button
          className={domain === "All" ? "active" : ""}
          onClick={() => setDomain("All")}
        >
          All domains
        </button>

        {domainNames.map(name => (
          <button
            key={name}
            className={domain === name ? "active" : ""}
            onClick={() => setDomain(name)}
          >
            {name}
          </button>
        ))}

      </div>

      {error && (
        <div className="phase2-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {loading ? (

        <div className="phase2-state">
          <LoaderCircle className="spin" size={25} />
          <span>Loading skills from backend...</span>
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

        <div className="phase2-card-grid">

          {filteredSkills.map((skill, index) => (
            <button
              className="phase2-library-card"
              key={getId(skill) ?? index}
              onClick={() => openDetails(skill)}
            >
              <div className="phase2-card-icon">
                <Layers size={20} />
              </div>

              <div className="phase2-card-content">

                <strong>{getName(skill)}</strong>

                <p>
                  {skill.description || "No description provided."}
                </p>

                {(skill.domain || skill.category) && (
                  <span className="phase2-tag">
                    {skill.domain || skill.category}
                  </span>
                )}

              </div>

              <ChevronRight size={17} />

            </button>
          ))}

        </div>
      )}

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
            onClick={e => e.stopPropagation()}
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
