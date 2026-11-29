
import { useMemo, useState, useEffect } from "react";
import {
  GitBranch,
  Github,
  FolderGit2,
  Search,
  ChevronRight,
  UserRound,
  Settings,
  Check,
  X,
  ArrowLeft,
  ArrowRight,
  ShieldCheck,
  LockKeyhole,
  Globe2,
  Star,
  Folder,
  HardDrive,
  LoaderCircle,
  CircleCheck,
  Copy,
  ExternalLink,
  RefreshCw,
  MoreHorizontal,
  Menu,
  Sun,
  Moon,
  SlidersHorizontal,
  ClipboardCheck,
  FileText,
  Bot,
  Wrench,
  Cpu
} from "lucide-react";

import {
  api,
  normalizeRepository,
  unwrapList
} from "./api";

import AgentLibrary from "./AgentLibrary";
import SkillsLibrary from "./SkillsLibrary";
import ProjectConfiguration from "./ProjectConfiguration";
import CompatibilityValidation from "./CompatibilityValidation";
import ConfigurationSummary from "./ConfigurationSummary";
import ProjectOnboarding from "./ProjectOnboarding";
import Engine from "./Engine";

const steps = [
  "Clone job created",
  "Cloning repository",
  "Clone completed"
];

export default function App() {
  const [page, setPage] = useState("repositories");

  const [connected, setConnected] = useState(false);
  const [username, setUsername] = useState("");

  const [repos, setRepos] = useState([]);
  const [projects, setProjects] = useState([]);

  const [loadingRepos, setLoadingRepos] = useState(false);
  const [apiError, setApiError] = useState("");

  const [cloneJobId, setCloneJobId] = useState(null);
  const [cloneJobStatus, setCloneJobStatus] = useState("idle");

  const [projectDetails, setProjectDetails] = useState(null);

  const [selected, setSelected] = useState(null);
  const [filter, setFilter] = useState("All");
  const [query, setQuery] = useState("");

  const [destination, setDestination] = useState(
    "C:\\Users\\Laptop\\Projects"
  );

  const [folderName, setFolderName] = useState(
    "personal-agent-toolkit"
  );

  const [cloneState, setCloneState] = useState("idle");
  const [progress, setProgress] = useState(0);

  const [cloneStatusText, setCloneStatusText] = useState(
    "Preparing clone job…"
  );

  const [errorText, setErrorText] = useState(
    "The destination folder already exists."
  );

  const [mobileNav, setMobileNav] = useState(false);
  const [notice, setNotice] = useState("");

  // VS Code integration state
  const [clonedProjectId, setClonedProjectId] = useState(null);
  const [openingVSCode, setOpeningVSCode] = useState(false);
  const [vscodeError, setVscodeError] = useState("");

  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem("ai-workspace-theme") || "dark";
    } catch {
      return "dark";
    }
  });

  // Theme management
  useEffect(() => {
    document.documentElement.dataset.theme = theme;

    try {
      localStorage.setItem("ai-workspace-theme", theme);
    } catch {
      // Ignore unavailable local storage.
    }
  }, [theme]);

  // Load GitHub account, repositories and cloned projects
  useEffect(() => {
    let cancelled = false;

    async function loadWorkspace() {
      setLoadingRepos(true);
      setApiError("");

      try {
        const me = await api.me();

        if (cancelled) return;

        const account = me?.user || me?.account || me;

        setConnected(
          Boolean(
            account &&
            (account.login || account.username || account.id)
          )
        );

        setUsername(
          account?.login ||
          account?.username ||
          account?.name ||
          ""
        );
      } catch {
        if (!cancelled) {
          setConnected(false);
          setUsername("");
        }
      }

      try {
        const [repoData, projectData] = await Promise.all([
          api.repositories(),
          api.projects()
        ]);

        if (cancelled) return;

        const normalizedRepos = unwrapList(
          repoData,
          ["repositories", "items", "data"]
        ).map(normalizeRepository);

        setRepos(normalizedRepos);

        setSelected(current =>
          current || normalizedRepos[0] || null
        );

        setProjects(
          unwrapList(projectData, ["projects", "items", "data"])
        );
      } catch (error) {
        if (!cancelled) {
          setApiError(
            error?.message || "Unable to load workspace data."
          );
        }
      } finally {
        if (!cancelled) {
          setLoadingRepos(false);
        }
      }
    }

    loadWorkspace();

    return () => {
      cancelled = true;
    };
  }, []);

  // Clone progress polling
  useEffect(() => {
    if (
      cloneState !== "running" ||
      cloneJobId === null ||
      cloneJobId === undefined ||
      cloneJobId === ""
    ) {
      return;
    }

    let cancelled = false;
    let timeoutId;

    const poll = async () => {
      try {
        const result = await api.cloneProgress(cloneJobId);

        if (cancelled) return;

        const job = result?.job || result?.data || result;

        const value = Number(
          job?.progress ??
          job?.percentage ??
          job?.percent_complete ??
          job?.progress_percentage ??
          0
        );

        setProgress(
          Number.isFinite(value)
            ? Math.max(0, Math.min(100, value))
            : 0
        );

        const status = String(
          job?.status || job?.state || "pending"
        ).toLowerCase();

        setCloneJobStatus(status);

        const detail =
          job?.current_step ||
          job?.stage ||
          job?.message;

        setCloneStatusText(
          detail ||
          (status === "pending"
            ? "Waiting to start..."
            : status === "cloning"
              ? "Cloning repository..."
              : `Clone status: ${status}`)
        );

        // Successful clone
        if (
          ["completed", "complete", "success", "succeeded"].includes(status)
        ) {
          setProgress(100);
          setCloneJobStatus("completed");
          setCloneStatusText("Clone completed successfully.");

          try {
            const latestProjects = await api.projects();

            if (!cancelled) {
              const updatedProjects = unwrapList(
                latestProjects,
                ["projects", "items", "data"]
              );

              setProjects(updatedProjects);

              const normalizePath = value =>
                String(value || "")
                  .replaceAll("/", "\\")
                  .replace(/\\+$/, "")
                  .toLowerCase();

              const expectedPath = normalizePath(
                `${destination}\\${folderName}`
              );

              const expectedRepository = String(
                selected?.full_name ||
                `${selected?.owner || ""}/${selected?.name || ""}`
              ).toLowerCase();

              // First try matching the exact cloned folder path.
              const clonedProject = updatedProjects.find(project => {
                const projectPath = normalizePath(
                  project?.local_path ||
                  project?.path ||
                  project?.destination
                );

                return (
                  projectPath &&
                  projectPath === expectedPath
                );
              }) || updatedProjects.find(project => {
                const repositoryName = String(
                  project?.repository_full_name ||
                  project?.full_name ||
                  ""
                ).toLowerCase();

                return (
                  repositoryName &&
                  repositoryName === expectedRepository
                );
              });

              setClonedProjectId(
                clonedProject?.id ??
                clonedProject?.project_id ??
                null
              );
            }
          } catch (refreshError) {
            if (!cancelled) {
              setNotice(
                `Clone completed, but the project list could not refresh: ${refreshError.message}`
              );
            }
          }

          if (!cancelled) {
            setCloneState("success");
            setPage("success");
          }

          return;
        }

        // Failed or cancelled clone
        if (
          ["failed", "error", "cancelled", "canceled"].includes(status)
        ) {
          setCloneJobStatus("failed");

          setErrorText(
            job?.error_message ||
            job?.error ||
            job?.message ||
            "The repository could not be cloned."
          );

          setCloneState("error");
          setPage("error");

          return;
        }
      } catch (error) {
        if (!cancelled) {
          setCloneJobStatus("failed");

          setErrorText(
            error?.message ||
            "Unable to retrieve cloning progress."
          );

          setCloneState("error");
          setPage("error");

          return;
        }
      }

      if (!cancelled) {
        timeoutId = window.setTimeout(poll, 1200);
      }
    };

    poll();

    return () => {
      cancelled = true;
      window.clearTimeout(timeoutId);
    };
  }, [
    cloneState,
    cloneJobId,
    destination,
    folderName,
    selected
  ]);

  // Repository filtering
  const filteredRepos = useMemo(() => {
    return repos.filter(repo => {
      const matchesFilter =
        filter === "All" || repo.visibility === filter;

      const text =
        `${repo.name} ${repo.description} ${repo.language}`.toLowerCase();

      return matchesFilter && text.includes(query.toLowerCase());
    });
  }, [repos, filter, query]);

  // Start repository cloning
  const startClone = async () => {
    if (!selected) {
      setErrorText(
        "Select a GitHub repository before starting a clone."
      );

      setCloneState("error");
      setCloneJobStatus("failed");
      setPage("error");

      return;
    }

    if (!destination.trim() || !folderName.trim()) {
      setErrorText(
        "Choose a destination and folder name before cloning."
      );

      setCloneState("error");
      setCloneJobStatus("failed");
      setPage("error");

      return;
    }

    try {
      setApiError("");
      setErrorText("");
      setProgress(0);

      setClonedProjectId(null);
      setVscodeError("");

      setCloneStatusText("Submitting clone request…");
      setCloneJobId(null);
      setCloneJobStatus("submitting");

      setCloneState("running");
      setPage("progress");

      const result = await api.triggerClone({
        repository_id: selected.id,
        repository_full_name:
          selected.full_name ||
          `${selected.owner}/${selected.name}`,
        destination,
        folder_name: folderName
      });

      const job = result?.job || result?.data || result;

      const jobId = job?.job_id;

      if (
        jobId === undefined ||
        jobId === null ||
        jobId === ""
      ) {
        throw new Error(
          "The clone trigger response did not include job_id."
        );
      }

      setCloneJobId(jobId);

      const initialStatus = String(
        job?.status || "pending"
      ).toLowerCase();

      setCloneJobStatus(initialStatus);

      const initialProgress = Number(
        job?.progress ??
        job?.percentage ??
        job?.progress_percentage ??
        0
      );

      setProgress(
        Number.isFinite(initialProgress)
          ? Math.max(0, Math.min(100, initialProgress))
          : 0
      );

      setCloneStatusText(
        job?.message ||
        (initialStatus === "pending"
          ? "Clone job created. Waiting to start..."
          : "Clone job started. Waiting for progress updates...")
      );
    } catch (error) {
      setErrorText(
        error?.message || "Unable to start the clone job."
      );

      setCloneJobStatus("failed");
      setCloneState("error");
      setPage("error");
    }
  };

  // Open the cloned project in VS Code
  const openInVSCode = async () => {
    if (
      clonedProjectId === null ||
      clonedProjectId === undefined ||
      clonedProjectId === ""
    ) {
      setVscodeError(
        "The cloned project ID is not available. Refresh the project list and try again."
      );
      return;
    }

    try {
      setOpeningVSCode(true);
      setVscodeError("");
      setNotice("");

      const result = await api.openProjectInVSCode(
        clonedProjectId
      );

      setNotice(
        result?.message ||
        "The request to open this project in VS Code was submitted."
      );
    } catch (error) {
      setVscodeError(
        error?.message ||
        "Unable to open the project in VS Code."
      );
    } finally {
      setOpeningVSCode(false);
    }
  };

  const connectGithub = () => {
    api.login();
  };

  const openClone = () => {
    if (!selected) return;

    setFolderName(selected.name);
    setCloneState("idle");
    setCloneJobStatus("idle");
    setPage("clone");
  };

  // Navigation: repository and onboarding
  const phase1Items = [
    {
      id: "repositories",
      label: "Clone Repositories",
      icon: <FolderGit2 size={17} />
    },
    {
      id: "onboarding",
      label: "Project Onboarding",
      icon: <FileText size={17} />
    }
  ];

  // Navigation: agent configuration workspace
  const phase2Items = [
    {
      id: "agents",
      label: "Agent Library",
      icon: <Bot size={17} />
    },
    {
      id: "skills",
      label: "Skills Library",
      icon: <Wrench size={17} />
    },
    {
      id: "engine",
      label: "Engine",
      icon: <Cpu size={17} />
    },
    {
      id: "configuration",
      label: "Configuration",
      icon: <SlidersHorizontal size={17} />
    },
    {
      id: "validation",
      label: "Compatibility & Validation",
      icon: <ClipboardCheck size={17} />
    },
    {
      id: "summary",
      label: "Configuration Summary",
      icon: <FileText size={17} />
    }
  ];

  const renderNavigationItems = items =>
    items.map(item => (
      <button
        key={item.id}
        className={`nav-item ${page === item.id ? "active" : ""}`}
        onClick={() => {
          setPage(item.id);
          setMobileNav(false);
        }}
      >
        {item.icon}
        <span>{item.label}</span>

        {item.id === "repositories" && (
          <span className="nav-count">{repos.length}</span>
        )}
      </button>
    ));

  return (
    <div className="app-shell">

      {/* TOP BAR */}
      <header className="topbar">
        <button
          className="mobile-menu icon-button"
          onClick={() => setMobileNav(!mobileNav)}
          aria-label="Toggle menu"
        >
          <Menu size={19} />
        </button>

        <div className="brand">
          <span className="brand-mark">
            <GitBranch size={17} />
          </span>
          <span>AI Workspace</span>
        </div>

        <div className="topbar-right">
          <span
            className={`connection-pill ${
              connected ? "is-connected" : ""
            }`}
          >
            <span className="status-dot" />
            {connected
              ? `@${username} · Connected`
              : "Not connected"}
          </span>

          <button
            className="theme-toggle"
            onClick={() =>
              setTheme(current =>
                current === "dark" ? "light" : "dark"
              )
            }
            aria-label={`Switch to ${
              theme === "dark" ? "light" : "dark"
            } mode`}
            title={`Switch to ${
              theme === "dark" ? "light" : "dark"
            } mode`}
          >
            {theme === "dark"
              ? <Sun size={17} />
              : <Moon size={17} />}
          </button>

          <button
            className="avatar"
            onClick={() => setPage("account")}
            aria-label="Open account"
          >
            H
          </button>
        </div>
      </header>

      <div className="workspace">

        {/* SIDEBAR */}
        <aside className={`sidebar ${mobileNav ? "show" : ""}`}>
          <br />

          {/* REPOSITORY AND ONBOARDING */}
          <nav>
            {renderNavigationItems(phase1Items)}
          </nav>

          {/* AGENT CONFIGURATION WORKSPACE */}
          <nav>
            <div className="side-label phase2-sidebar-label">
              <br />
              AGENT CONFIGURATION WORKSPACE
            </div>

            {renderNavigationItems(phase2Items)}
          </nav>

          <div className="sidebar-bottom">
            <div className="sidebar-divider" />

            <nav>
              <button
                className={`nav-item ${
                  page === "account" ? "active" : ""
                }`}
                onClick={() => {
                  setPage("account");
                  setMobileNav(false);
                }}
              >
                <UserRound size={17} />
                <span>Account</span>
              </button>

              <button
                className={`nav-item ${
                  page === "settings" ? "active" : ""
                }`}
                onClick={() => {
                  setPage("settings");
                  setMobileNav(false);
                }}
              >
                <Settings size={17} />
                <span>Settings</span>
              </button>
            </nav>

            <div className="sidebar-divider" />

            <div className="sidebar-foot">
              AI Workspace <span>v1.0</span>
            </div>
          </div>
        </aside>

        {/* MAIN CONTENT */}
        <main className="main-area">

          {/* REPOSITORIES */}
          {page === "repositories" && (
            <div className="page-wrap">

              <div className="page-heading">
                <div>
                  <div className="eyebrow">GITHUB WORKSPACE</div>
                  <h1>Clone repositories</h1>
                  <p className="muted">
                    {repos.length} repositories available in your account
                  </p>
                </div>

                <button
                  className="secondary-button"
                  onClick={() => setPage("account")}
                >
                  <Github size={16} />
                  GitHub account
                </button>
              </div>

              {apiError && (
                <div className="notice warning">
                  <ShieldCheck size={18} />
                  {apiError}

                  <button onClick={() => window.location.reload()}>
                    Retry <RefreshCw size={14} />
                  </button>
                </div>
              )}

              {!connected && (
                <div className="notice warning">
                  <ShieldCheck size={18} />
                  Connect your GitHub account to access repositories.

                  <button onClick={connectGithub}>
                    Connect now <ArrowRight size={14} />
                  </button>
                </div>
              )}

              <div className="repo-toolbar">
                <div className="filter-tabs">
                  {["All", "Private", "Public"].map(f => (
                    <button
                      key={f}
                      onClick={() => setFilter(f)}
                      className={filter === f ? "selected" : ""}
                    >
                      {f}

                      <span>
                        {f === "All"
                          ? repos.length
                          : repos.filter(
                              r => r.visibility === f
                            ).length}
                      </span>
                    </button>
                  ))}
                </div>

                <label className="search-box">
                  <Search size={17} />

                  <input
                    value={query}
                    onChange={e => setQuery(e.target.value)}
                    placeholder="Search repositories..."
                  />

                  <kbd>⌘ K</kbd>
                </label>
              </div>

              <div className="repo-layout">
                <section className="repo-list">

                  <div className="section-top">
                    <span>YOUR REPOSITORIES</span>
                    <span>{filteredRepos.length} results</span>
                  </div>

                  {loadingRepos ? (
                    <div className="empty-state">
                      <LoaderCircle className="spin" size={22} />
                      <strong>Loading repositories…</strong>
                    </div>
                  ) : filteredRepos.length ? (
                    filteredRepos.map(repo => (
                      <button
                        key={repo.id}
                        className={`repo-card ${
                          selected?.id === repo.id ? "chosen" : ""
                        }`}
                        onClick={() => setSelected(repo)}
                      >
                        <span className="repo-icon">
                          <FolderGit2 size={18} />
                        </span>

                        <span className="repo-main">
                          <strong>{repo.name}</strong>
                          <small>{repo.description}</small>

                          <span className="repo-meta">
                            <span
                              className={`visibility ${
                                repo.visibility.toLowerCase()
                              }`}
                            >
                              {repo.visibility === "Private"
                                ? <LockKeyhole size={12} />
                                : <Globe2 size={12} />}

                              {repo.visibility}
                            </span>

                            <i />
                            <span>{repo.language}</span>
                            <i />
                            <span>{repo.updated}</span>
                          </span>
                        </span>

                        <ChevronRight
                          className="repo-chevron"
                          size={17}
                        />
                      </button>
                    ))
                  ) : (
                    <div className="empty-state">
                      <Search size={24} />
                      <strong>No repositories found</strong>
                      <span>Try another search or filter.</span>
                    </div>
                  )}
                </section>

                <aside className="details-panel">
                  {selected ? (
                    <>
                      <div className="detail-head">
                        <div className="repo-icon large">
                          <FolderGit2 size={20} />
                        </div>

                        <span className="detail-type">
                          SELECTED REPOSITORY
                        </span>

                        <button
                          className="more-button"
                          aria-label="More repository options"
                        >
                          <MoreHorizontal size={18} />
                        </button>
                      </div>

                      <h2>{selected.name}</h2>

                      <p className="detail-owner">
                        {selected.owner} / {selected.name}
                      </p>

                      <p className="detail-description">
                        {selected.description}
                      </p>

                      <div className="detail-divider" />

                      <div className="detail-row">
                        <span>Visibility</span>
                        <strong
                          className={`visibility ${
                            selected.visibility.toLowerCase()
                          }`}
                        >
                          {selected.visibility}
                        </strong>
                      </div>

                      <div className="detail-row">
                        <span>Default branch</span>
                        <strong>
                          <GitBranch size={14} />
                          {selected.branch}
                        </strong>
                      </div>

                      <div className="detail-row">
                        <span>Language</span>
                        <strong>
                          <span className="language-dot" />
                          {selected.language}
                        </strong>
                      </div>

                      <div className="detail-row">
                        <span>Stars</span>
                        <strong>
                          <Star size={14} />
                          {selected.stars}
                        </strong>
                      </div>

                      <div className="detail-divider" />

                      <div className="detail-footnote">
                        <ShieldCheck size={15} />
                        Repository access authorized
                      </div>

                      <button
                        className="primary-button full"
                        onClick={openClone}
                      >
                        Clone repository <ArrowRight size={16} />
                      </button>
                    </>
                  ) : (
                    <div className="empty-state">
                      Select a repository to view details.
                    </div>
                  )}
                </aside>
              </div>

              <section className="cloned-projects">
                <div className="section-top">
                  <span>CLONED PROJECTS</span>
                  <span>{projects.length} projects</span>
                </div>

                {projects.length ? (
                  <div className="project-list">
                    {projects.map(project => (
                      <button
                        className="project-row"
                        key={project.id || project.project_id}
                        onClick={async () => {
                          try {
                            const detail = await api.project(
                              project.id || project.project_id
                            );

                            setProjectDetails(detail);
                            setPage("project-details");
                          } catch (e) {
                            setNotice(e.message);
                          }
                        }}
                      >
                        <Folder size={15} />

                        <span>
                          <strong>
                            {project.name ||
                              project.project_name ||
                              project.repository_name ||
                              "Cloned project"}
                          </strong>

                          <small>
                            {project.path ||
                              project.local_path ||
                              project.destination ||
                              "Local project"}
                          </small>
                        </span>

                        <ChevronRight size={15} />
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="muted small-muted">
                    No cloned projects yet.
                  </p>
                )}
              </section>
            </div>
          )}

          {/* PROJECT ONBOARDING */}
          {page === "onboarding" && (
            <ProjectOnboarding projects={projects} />
          )}

          {/* AGENT LIBRARY */}
          {page === "agents" && <AgentLibrary />}

          {/* SKILLS LIBRARY */}
          {page === "skills" && <SkillsLibrary />}

          {/* ENGINE CONNECTION */}
          {page === "engine" && (
            <Engine
              projects={projects}
              onNavigate={setPage}
            />
          )}

          {/* CONFIGURATION */}
          {page === "configuration" && (
            <ProjectConfiguration projects={projects} />
          )}

          {/* COMPATIBILITY AND VALIDATION */}
          {page === "validation" && (
            <CompatibilityValidation projects={projects} />
          )}

          {/* CONFIGURATION SUMMARY */}
          {page === "summary" && (
            <ConfigurationSummary projects={projects} />
          )}

          {/* ACCOUNT */}
          {page === "account" && (
            <div className="narrow-page">
              <div className="eyebrow">CONNECTIONS</div>

              <h1>GitHub account</h1>

              <p className="muted">
                Manage the GitHub account connected to your workspace.
              </p>

              <div className="account-card">
                <div className="account-card-top">
                  <div className="github-large">
                    <Github size={25} />
                  </div>

                  <div className="grow">
                    <h2>GitHub Account</h2>
                    <p>@{username}</p>
                  </div>

                  <span
                    className={`state-badge ${
                      connected ? "good" : "bad"
                    }`}
                  >
                    <span className="status-dot" />
                    {connected ? "Connected" : "Disconnected"}
                  </span>
                </div>

                <div className="account-info">
                  <div>
                    <span>Status</span>
                    <strong>
                      {connected
                        ? "GitHub account connected"
                        : "Not connected"}
                    </strong>
                  </div>

                  <div>
                    <span>Repository access</span>
                    <strong className="authorized">
                      {connected ? "Authorized" : "Not authorized"}
                    </strong>
                  </div>

                  <div>
                    <span>Authentication</span>
                    <strong>GitHub OAuth</strong>
                  </div>
                </div>

                <div className="account-actions">
                  {connected ? (
                    <>
                      <button
                        className="primary-button"
                        onClick={() => setPage("repositories")}
                      >
                        View repositories <ArrowRight size={16} />
                      </button>

                      <button
                        className="danger-outline"
                        onClick={async () => {
                          try {
                            await api.disconnect();

                            setConnected(false);
                            setUsername("");
                            setRepos([]);

                            setNotice("GitHub account disconnected.");
                          } catch (e) {
                            setNotice(e.message);
                          }
                        }}
                      >
                        Disconnect account
                      </button>
                    </>
                  ) : (
                    <button
                      className="primary-button"
                      onClick={connectGithub}
                    >
                      <Github size={17} />
                      Connect GitHub
                    </button>
                  )}
                </div>
              </div>

              <div className="security-note">
                <LockKeyhole size={17} />

                <div>
                  <strong>Secure authentication</strong>

                  <p>
                    GitHub authentication is handled by the backend
                    OAuth flow. The browser uses the backend session
                    and does not store GitHub access tokens.
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* CLONE FORM */}
          {page === "clone" && (
            <div className="narrow-page">
              <button
                className="back-link"
                onClick={() => setPage("repositories")}
              >
                <ArrowLeft size={15} />
                Back to repositories
              </button>

              <div className="eyebrow">REPOSITORY SETUP</div>
              <h1>Clone repository</h1>

              <p className="muted">
                Choose where to save your project locally.
              </p>

              <div className="form-card">
                <label className="field-label">REPOSITORY</label>

                <div className="selected-repo">
                  <div className="repo-icon">
                    <FolderGit2 size={18} />
                  </div>

                  <div>
                    <strong>{selected?.name}</strong>
                    <span>
                      {selected?.owner} / {selected?.name}
                    </span>
                  </div>

                  <span
                    className={`visibility ${
                      selected?.visibility?.toLowerCase()
                    }`}
                  >
                    {selected?.visibility}
                  </span>
                </div>

                <div className="field-group">
                  <label
                    className="field-label"
                    htmlFor="destination"
                  >
                    LOCAL DESTINATION
                  </label>

                  <div className="input-with-icon">
                    <Folder size={17} />

                    <input
                      id="destination"
                      value={destination}
                      onChange={e => setDestination(e.target.value)}
                      placeholder="C:\Users\YourName\Projects"
                    />
                  </div>

                  <small>
                    Choose a directory on the machine running the backend.
                  </small>
                </div>

                <div className="field-group">
                  <label
                    className="field-label"
                    htmlFor="folderName"
                  >
                    FOLDER NAME
                  </label>

                  <input
                    className="text-input"
                    id="folderName"
                    value={folderName}
                    onChange={e => setFolderName(e.target.value)}
                    placeholder="my-project"
                  />

                  <small>
                    The repository will be placed inside this folder.
                  </small>
                </div>

                <div className="clone-summary">
                  <HardDrive size={16} />
                  <span>Final path</span>
                  <strong>
                    {destination || "…"}\\{folderName || "…"}
                  </strong>
                </div>

                <button
                  className="primary-button full"
                  onClick={startClone}
                >
                  Clone repository <ArrowRight size={16} />
                </button>

                <p className="form-hint">
                  <ShieldCheck size={14} />
                  Destination is interpreted by the machine running the backend.
                </p>
              </div>
            </div>
          )}

          {/* CLONE PROGRESS */}
          {page === "progress" && (
            <div className="narrow-page status-page">
              <div className="eyebrow">REPOSITORY SETUP</div>
              <h1>Cloning repository</h1>

              <p className="muted">
                Your repository is being prepared.
              </p>

              <div className="progress-card">
                <div className="progress-title">
                  <div className="repo-icon">
                    <FolderGit2 size={18} />
                  </div>

                  <strong>{selected?.name}</strong>

                  <span className="state-badge running">
                    <span className="pulse-dot" />
                    {cloneJobStatus === "pending"
                      ? "Waiting"
                      : cloneJobStatus === "submitting"
                        ? "Submitting"
                        : "In progress"}
                  </span>
                </div>

                <div className="progress-track">
                  <span style={{ width: `${progress}%` }} />
                </div>

                <div className="progress-caption">
                  <span>{cloneStatusText}</span>
                  <strong>{progress}%</strong>
                </div>

                <div className="step-list">
                  {steps.map((step, index) => {
                    const jobCreated = [
                      "pending",
                      "cloning",
                      "completed"
                    ].includes(cloneJobStatus);

                    const cloning =
                      cloneJobStatus === "cloning";

                    const completed =
                      cloneJobStatus === "completed";

                    const done =
                      index === 0
                        ? jobCreated
                        : index === 1 || index === 2
                          ? completed
                          : false;

                    const active =
                      (index === 0 &&
                        cloneJobStatus === "submitting") ||
                      (index === 1 && cloning);

                    return (
                      <div className="step-row" key={step}>
                        <span
                          className={`step-icon ${
                            done
                              ? "done"
                              : active
                                ? "active"
                                : ""
                          }`}
                        >
                          {done ? (
                            <Check size={13} />
                          ) : active ? (
                            <LoaderCircle
                              size={14}
                              className="spin"
                            />
                          ) : null}
                        </span>

                        <span>{step}</span>

                        <small>
                          {done
                            ? "Completed"
                            : active
                              ? "In progress"
                              : "Waiting"}
                        </small>
                      </div>
                    );
                  })}
                </div>

                <div className="destination-display">
                  <Folder size={15} />
                  {destination}\\{folderName}
                </div>

                <button
                  className="secondary-button full"
                  onClick={() => setPage("repositories")}
                >
                  Back to repositories
                </button>

                <p className="form-hint">
                  Cloning continues on the backend while you navigate away.
                </p>
              </div>
            </div>
          )}

          {/* CLONE SUCCESS */}
          {page === "success" && (
            <div className="narrow-page result-page">
              <div className="result-icon success">
                <Check size={31} />
              </div>

              <div className="eyebrow">REPOSITORY SETUP</div>
              <h1>Repository cloned</h1>

              <p className="muted">
                Your project has been cloned successfully and is ready
                for the next stage of configuration.
              </p>

              <div className="result-path">
                <FolderGit2 size={19} />

                <div>
                  <strong>{selected?.name}</strong>
                  <span>{destination}\\{folderName}</span>
                </div>

                <button
                  className="icon-button"
                  onClick={() => {
                    navigator.clipboard?.writeText(
                      `${destination}\\${folderName}`
                    );
                    setNotice("Project path copied.");
                  }}
                  title="Copy project path"
                >
                  <Copy size={16} />
                </button>
              </div>

              <button
                className="primary-button full"
                onClick={openInVSCode}
                disabled={openingVSCode || !clonedProjectId}
              >
                {openingVSCode ? (
                  <>
                    <LoaderCircle size={16} className="spin" />
                    Opening VS Code...
                  </>
                ) : (
                  <>
                    <ExternalLink size={16} />
                    Open in VS Code
                  </>
                )}
              </button>

              {!clonedProjectId && (
                <p className="form-hint">
                  <LoaderCircle size={14} className="spin" />
                  Retrieving the cloned project details...
                </p>
              )}

              {vscodeError && (
                <div className="notice warning">
                  <ShieldCheck size={17} />
                  <span>{vscodeError}</span>
                </div>
              )}

              <button
                className="secondary-button full"
                onClick={() => setPage("onboarding")}
              >
                Continue to Project Onboarding
                <ArrowRight size={16} />
              </button>

              <button
                className="secondary-button full"
                onClick={() => setPage("repositories")}
              >
                Back to clone repositories
              </button>

              <p className="form-hint">
                <CircleCheck size={14} />
                Clone job completed successfully on the backend.
              </p>
            </div>
          )}

          {/* CLONE ERROR */}
          {page === "error" && (
            <div className="narrow-page result-page">
              <div className="result-icon failed">
                <X size={31} />
              </div>

              <div className="eyebrow">REPOSITORY SETUP</div>
              <h1>Cloning failed</h1>

              <p className="muted">{errorText}</p>

              <div className="result-path">
                <Folder size={18} />

                <div>
                  <strong>Destination path</strong>
                  <span>{destination}\\{folderName}</span>
                </div>
              </div>

              <button
                className="primary-button full"
                onClick={() => {
                  setFolderName(`${selected?.name || "project"}-2`);
                  setPage("clone");
                }}
              >
                Choose another folder
              </button>

              <button
                className="secondary-button full"
                onClick={startClone}
              >
                <RefreshCw size={15} />
                Retry cloning
              </button>
            </div>
          )}

          {/* CLONED PROJECT DETAILS */}
          {page === "project-details" && (
            <div className="narrow-page">
              <button
                className="back-link"
                onClick={() => setPage("repositories")}
              >
                <ArrowLeft size={15} />
                Back to clone repositories
              </button>

              <div className="eyebrow">CLONED PROJECT</div>

              <h1>
                {projectDetails?.name ||
                  projectDetails?.project_name ||
                  projectDetails?.repository_name ||
                  "Project details"}
              </h1>

              <p className="muted">
                Details returned by the projects endpoint.
              </p>

              <div className="account-card">
                <div className="account-info">
                  <div>
                    <span>Project ID</span>
                    <strong>
                      {projectDetails?.id ??
                        projectDetails?.project_id ??
                        "—"}
                    </strong>
                  </div>

                  <div>
                    <span>Repository</span>
                    <strong>
                      {projectDetails?.repository_full_name ||
                        projectDetails?.repository_name ||
                        projectDetails?.full_name ||
                        "—"}
                    </strong>
                  </div>

                  <div>
                    <span>Local path</span>
                    <strong>
                      {projectDetails?.path ||
                        projectDetails?.local_path ||
                        projectDetails?.destination ||
                        "—"}
                    </strong>
                  </div>

                  <div>
                    <span>Status</span>
                    <strong>{projectDetails?.status || "—"}</strong>
                  </div>

                  <div>
                    <span>Created</span>
                    <strong>
                      {projectDetails?.created_at
                        ? new Date(
                            projectDetails.created_at
                          ).toLocaleString()
                        : "—"}
                    </strong>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* SETTINGS */}
          {page === "settings" && (
            <div className="narrow-page">
              <div className="eyebrow">PREFERENCES</div>

              <h1>Settings</h1>

              <p className="muted">
                Customize your workspace.
              </p>

              <div className="settings-card">
                <div className="setting-row">
                  <span>
                    <strong>Appearance</strong>
                    <small>
                      Choose your preferred workspace theme.
                    </small>
                  </span>

                  <div className="theme-switch">
                    <button
                      className={theme === "light" ? "active" : ""}
                      onClick={() => setTheme("light")}
                    >
                      <Sun size={14} /> Light
                    </button>

                    <button
                      className={theme === "dark" ? "active" : ""}
                      onClick={() => setTheme("dark")}
                    >
                      <Moon size={14} /> Dark
                    </button>
                  </div>
                </div>

                <div>
                  <strong>Default clone location</strong>
                  <span>{destination}</span>
                </div>

                <div>
                  <strong>Repository access</strong>
                  <span>Managed through GitHub OAuth</span>
                </div>

                <div>
                  <strong>Backend API</strong>
                  <span>
                    {import.meta.env.VITE_API_BASE_URL ||
                      "http://localhost:8000"}
                  </span>
                </div>
              </div>
            </div>
          )}

        </main>
      </div>

      {/* NOTIFICATION */}
      {notice && (
        <div className="toast">
          <span className="toast-dot" />
          {notice}

          <button
            onClick={() => setNotice("")}
            aria-label="Dismiss notification"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* FOOTER */}
      <footer className="bottom-status">
        <span>
          <span className="status-dot" />
          Workspace ready
        </span>

        <span>
          API · {import.meta.env.VITE_API_BASE_URL ||
            "http://localhost:8000"}
        </span>
      </footer>
    </div>
  );
}
