import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bot,
  Check,
  CheckCircle2,
  FileCheck,
  FileText,
  LoaderCircle,
  MessageSquare,
  Send,
  AlertCircle,
  Download,
  RefreshCw,
  Save,
  Sparkles
} from "lucide-react";

const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

const STEPS = [
  "Project Onboarding",
  "Orchestrator Conversation",
  "Requirement Clarification",
  "Project Understanding",
  "Project Brief Generation",
  "Project Brief Review",
  "Project Brief Approval"
];

const initialRequirements = {
  purpose: "",
  objectives: [],
  functional_requirements: [],
  technical_constraints: "",
  assumptions: [],
  unknowns: [],
  clarification_questions: []
};

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {})
    },
    ...options
  });

  const text = await response.text();
  let data = {};

  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }

  if (!response.ok) {
    const error = new Error(
      data.detail ||
      data.message ||
      `Request failed (${response.status})`
    );

    error.status = response.status;
    throw error;
  }

  return data;
}

function getErrorMessage(error) {
  return error?.message || "Something went wrong. Please try again.";
}

function normalizeArray(value) {
  return Array.isArray(value) ? value : [];
}

function normalizeMessages(data) {
  return normalizeArray(
    data?.messages || data?.conversation || data?.items
  );
}

function normalizeRequirements(data) {
  return {
    purpose: data?.purpose || "",
    objectives: normalizeArray(data?.objectives),
    functional_requirements: normalizeArray(
      data?.functional_requirements
    ),
    technical_constraints: data?.technical_constraints || "",
    assumptions: normalizeArray(data?.assumptions),
    unknowns: normalizeArray(data?.unknowns),
    clarification_questions: normalizeArray(
      data?.clarification_questions
    )
  };
}

export default function ProjectOnboarding({
  projects = [],
  onContinue
}) {
  const [screen, setScreen] = useState(0);

  const [projectId, setProjectId] = useState("");
  const [projectName, setProjectName] = useState("");
  const [description, setDescription] = useState("");

  const [messages, setMessages] = useState([]);
  const [messageInput, setMessageInput] = useState("");

  const [requirements, setRequirements] = useState(
    initialRequirements
  );

  const [brief, setBrief] = useState("");
  const [briefStatus, setBriefStatus] = useState("not_generated");

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [clarificationIndex, setClarificationIndex] = useState(0);

  const [objectiveInput, setObjectiveInput] = useState("");
  const [functionalInput, setFunctionalInput] = useState("");
  const [assumptionInput, setAssumptionInput] = useState("");
  const [unknownInput, setUnknownInput] = useState("");

  const selectedProject = useMemo(
    () =>
      projects.find(
        project =>
          String(project.id ?? project.project_id) ===
          String(projectId)
      ),
    [projects, projectId]
  );

  const questions = requirements.clarification_questions || [];
  const currentQuestion = questions[clarificationIndex];

  useEffect(() => {
    if (!selectedProject) return;

    setProjectName(
      selectedProject.name ||
      selectedProject.project_name ||
      selectedProject.full_name ||
      ""
    );
  }, [selectedProject]);

  useEffect(() => {
    if (projectId) {
      loadOnboarding();
    }
  }, [projectId]);

  function clearMessages() {
    setError("");
    setNotice("");
  }

  function showError(err) {
    setError(getErrorMessage(err));
    setNotice("");
  }

  function updateRequirement(field, value) {
    setRequirements(current => ({
      ...current,
      [field]: value
    }));
  }

  async function loadOnboarding() {
    try {
      setLoading(true);
      clearMessages();

      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/onboarding`
      );

      if (data.project_name) {
        setProjectName(data.project_name);
      }

      if (data.description) {
        setDescription(data.description);
      }

      if (data.status === "approved") {
        setBriefStatus("approved");
      }
    } catch (err) {
      // A 404 means onboarding has not been created yet.
      if (err.status !== 404) {
        showError(err);
      }
    } finally {
      setLoading(false);
    }
  }

  async function startOnboarding() {
    if (!projectId) {
      setError("Please select a cloned project.");
      return;
    }

    if (!projectName.trim() || !description.trim()) {
      setError("Enter a project name and description.");
      return;
    }

    try {
      setLoading(true);
      clearMessages();

      await request("/api/projects/onboarding", {
        method: "POST",
        body: JSON.stringify({
          // Keep the project ID as a string.
          // Backend project IDs are UUIDs.
          project_id: projectId,
          project_name: projectName.trim(),
          description: description.trim()
        })
      });

      setScreen(1);
      await loadConversation();
    } catch (err) {
      showError(err);
    } finally {
      setLoading(false);
    }
  }

  async function loadConversation() {
    if (!projectId) return;

    try {
      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/orchestrator/messages`
      );

      setMessages(normalizeMessages(data));
    } catch (err) {
      showError(err);
    }
  }

  async function sendMessage() {
    if (!messageInput.trim() || !projectId) return;

    const content = messageInput.trim();

    try {
      setSaving(true);
      clearMessages();

      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/orchestrator/messages`,
        {
          method: "POST",
          body: JSON.stringify({
            message: content
          })
        }
      );

      setMessageInput("");

      if (Array.isArray(data.messages)) {
        setMessages(data.messages);
      } else {
        await loadConversation();
      }

      if (data.requirements) {
        setRequirements(
          normalizeRequirements(data.requirements)
        );
      }
    } catch (err) {
      showError(err);
    } finally {
      setSaving(false);
    }
  }

  async function loadRequirements() {
    if (!projectId) return false;

    try {
      setLoading(true);
      clearMessages();

      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/requirements`
      );

      setRequirements(
        normalizeRequirements(data.requirements || data)
      );

      return true;
    } catch (err) {
      showError(err);
      return false;
    } finally {
      setLoading(false);
    }
  }

  async function generateBrief() {
    try {
      setLoading(true);
      clearMessages();
      setScreen(4);
      setBriefStatus("generating");

      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/brief/generate`,
        {
          method: "POST",
          body: JSON.stringify({})
        }
      );

      const generatedBrief =
        data.content ||
        data.markdown ||
        data.brief ||
        "";

      if (generatedBrief) {
        setBrief(generatedBrief);
        setBriefStatus("generated");
        setScreen(5);
        setNotice("Project brief generated successfully.");
      } else {
        setBriefStatus("generating");
        setNotice(
          "Brief generation was submitted. Check its status shortly."
        );
      }
    } catch (err) {
      setBriefStatus("error");
      showError(err);
    } finally {
      setLoading(false);
    }
  }

  async function saveRequirements({
    generateAfterSave = false
  } = {}) {
    if (!projectId) {
      setError("Please select a project first.");
      return;
    }

    try {
      setSaving(true);
      clearMessages();

      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/requirements`,
        {
          method: "PUT",
          body: JSON.stringify(requirements)
        }
      );

      setRequirements(
        normalizeRequirements(data.requirements || data)
      );

      if (generateAfterSave) {
        await generateBrief();
      } else {
        setNotice("Requirements saved successfully.");
        setScreen(3);
      }
    } catch (err) {
      showError(err);
    } finally {
      setSaving(false);
    }
  }

  async function loadBrief() {
    try {
      setLoading(true);
      clearMessages();

      const data = await request(
        `/api/projects/${encodeURIComponent(projectId)}/brief`
      );

      setBrief(
        data.content ||
        data.markdown ||
        data.brief ||
        ""
      );

      setBriefStatus(data.status || "generated");

      return true;
    } catch (err) {
      showError(err);
      return false;
    } finally {
      setLoading(false);
    }
  }

  async function saveBrief() {
    if (!brief.trim()) return;

    try {
      setSaving(true);
      clearMessages();

      await request(
        `/api/projects/${encodeURIComponent(projectId)}/brief`,
        {
          method: "PUT",
          body: JSON.stringify({
            content: brief,
            markdown: brief
          })
        }
      );

      setNotice("Project brief saved successfully.");
    } catch (err) {
      showError(err);
    } finally {
      setSaving(false);
    }
  }

  async function approveBrief() {
    try {
      setSaving(true);
      clearMessages();

      await request(
        `/api/projects/${encodeURIComponent(projectId)}/brief/approve`,
        {
          method: "POST",
          body: JSON.stringify({})
        }
      );

      setBriefStatus("approved");
      setNotice("Project brief approved.");
      setScreen(6);
    } catch (err) {
      showError(err);
    } finally {
      setSaving(false);
    }
  }

  async function openClarification() {
    const loaded = await loadRequirements();

    if (loaded) {
      setClarificationIndex(0);
      setScreen(2);
    }
  }

  async function openUnderstanding() {
    const loaded = await loadRequirements();

    if (loaded) {
      setScreen(3);
    }
  }

  async function openReview() {
    const loaded = await loadBrief();

    if (loaded) {
      setScreen(5);
    }
  }

  function downloadBrief() {
    if (!brief) return;

    const file = new Blob([brief], {
      type: "text/markdown;charset=utf-8"
    });

    const url = URL.createObjectURL(file);
    const link = document.createElement("a");

    link.href = url;
    link.download = "project_brief.md";
    document.body.appendChild(link);
    link.click();
    link.remove();

    URL.revokeObjectURL(url);
  }

  function goToScreen(index) {
    if (index < screen) {
      clearMessages();
      setScreen(index);
    }
  }

  function addListItem(field, value) {
    if (!value.trim()) return;

    updateRequirement(field, [
      ...normalizeArray(requirements[field]),
      value.trim()
    ]);
  }

  function removeListItem(field, index) {
    updateRequirement(
      field,
      requirements[field].filter((_, i) => i !== index)
    );
  }

  function updateClarificationAnswer(value) {
    const updated = [...questions];

    const question = currentQuestion;

    updated[clarificationIndex] = {
      ...(typeof question === "object"
        ? question
        : { question }),
      answer: value
    };

    updateRequirement("clarification_questions", updated);
  }

  return (
    <div className="page-wrap phase3-workspace">
      <style>{`
        .phase3-workspace {
          max-width: 1180px;
          margin: 0 auto;
          padding-bottom: 48px;
        }

        .phase3-progress-scroll {
          width: 100%;
          overflow-x: auto;
          margin: 26px 0 30px;
          padding: 5px 0 10px;
        }

        .phase3-progress {
          position: relative;
          display: grid;
          grid-template-columns: repeat(7, minmax(0, 1fr));
          min-width: 760px;
          width: 100%;
          isolation: isolate;
        }

        .phase3-progress::before {
          content: "";
          position: absolute;
          z-index: -1;
          height: 3px;
          top: 14px;
          left: calc(100% / 14);
          right: calc(100% / 14);
          background: var(--border, #39343f);
          border-radius: 10px;
        }

        .phase3-progress-fill {
          position: absolute;
          z-index: -1;
          height: 3px;
          top: 14px;
          left: calc(100% / 14);
          width: calc((100% - 100% / 7) * var(--progress));
          background: var(--accent, #aa3bff);
          border-radius: 10px;
          transition: width .3s ease;
        }

        .phase3-step {
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 10px;
          min-width: 0;
          padding: 0 5px;
          border: 0;
          background: transparent;
          color: var(--text-muted, #888);
          text-align: center;
          cursor: pointer;
        }

        .phase3-step:disabled {
          cursor: default;
        }

        .phase3-step-marker {
          width: 30px;
          height: 30px;
          flex: 0 0 30px;
          display: grid;
          place-items: center;
          box-sizing: border-box;
          border-radius: 50%;
          border: 2px solid var(--border, #555);
          background: var(--card-bg, var(--surface, #17151d));
          color: var(--text-muted, #888);
          font-size: 11px;
          font-weight: 700;
        }

        .phase3-step span {
          display: block;
          max-width: 130px;
          font-size: 11px;
          line-height: 1.4;
          overflow-wrap: anywhere;
        }

        .phase3-step.active,
        .phase3-step.complete {
          color: var(--text, #fff);
          font-weight: 700;
        }

        .phase3-step.active .phase3-step-marker,
        .phase3-step.complete .phase3-step-marker {
          border-color: var(--accent, #aa3bff);
          background: var(--accent, #aa3bff);
          color: white;
        }

        .phase3-card {
          background: var(--card-bg, var(--surface, #17151d));
          border: 1px solid var(--border, #34303b);
          border-radius: 14px;
          padding: 24px;
          margin-bottom: 18px;
        }

        .phase3-card h2 {
          margin: 0 0 8px;
          font-size: 19px;
        }

        .phase3-muted {
          color: var(--text-muted, #92909a);
          font-size: 13px;
          line-height: 1.6;
        }

        .phase3-field {
          display: flex;
          flex-direction: column;
          gap: 8px;
          margin-top: 20px;
        }

        .phase3-field label {
          font-size: 12px;
          font-weight: 700;
          letter-spacing: .04em;
        }

        .phase3-field input,
        .phase3-field textarea,
        .phase3-field select,
        .phase3-chat-input textarea,
        .phase3-editor {
          width: 100%;
          color: var(--text, #f5f3f8);
          background: var(--input-bg, var(--surface, #111));
          border: 1px solid var(--border, #39343f);
          border-radius: 9px;
          padding: 12px 13px;
          font: inherit;
          font-size: 14px;
          outline: none;
          box-sizing: border-box;
        }

        .phase3-field input:focus,
        .phase3-field textarea:focus,
        .phase3-field select:focus,
        .phase3-chat-input textarea:focus,
        .phase3-editor:focus {
          border-color: var(--accent, #aa3bff);
        }

        .phase3-field textarea {
          min-height: 115px;
          resize: vertical;
        }

        .phase3-actions {
          display: flex;
          justify-content: space-between;
          gap: 12px;
          margin-top: 24px;
          flex-wrap: wrap;
        }

        .phase3-primary,
        .phase3-secondary {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 9px;
          min-height: 42px;
          border-radius: 8px;
          padding: 10px 16px;
          font-weight: 600;
          font-size: 13px;
          cursor: pointer;
        }

        .phase3-primary {
          color: white;
          background: var(--accent, #aa3bff);
          border: 1px solid var(--accent, #aa3bff);
        }

        .phase3-secondary {
          color: var(--text, inherit);
          background: transparent;
          border: 1px solid var(--border, #444);
        }

        .phase3-primary:disabled,
        .phase3-secondary:disabled {
          opacity: .5;
          cursor: not-allowed;
        }

        .phase3-repo {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          border: 1px solid var(--border, #39343f);
          background: var(--surface, transparent);
          border-radius: 10px;
          padding: 15px;
          margin-top: 16px;
        }

        .phase3-message-list {
          display: flex;
          flex-direction: column;
          gap: 14px;
          max-height: 440px;
          overflow-y: auto;
          padding: 16px 0;
        }

        .phase3-message {
          max-width: 82%;
          padding: 13px 15px;
          border-radius: 12px;
          font-size: 14px;
          line-height: 1.6;
          white-space: pre-wrap;
        }

        .phase3-message.assistant {
          align-self: flex-start;
          background: var(--surface, #24212b);
          border: 1px solid var(--border, #39343f);
        }

        .phase3-message.user {
          align-self: flex-end;
          background: var(--accent, #aa3bff);
          color: white;
        }

        .phase3-message small {
          display: block;
          font-size: 10px;
          font-weight: 700;
          margin-bottom: 5px;
          opacity: .7;
        }

        .phase3-chat-input {
          display: flex;
          gap: 10px;
          align-items: flex-end;
        }

        .phase3-chat-input textarea {
          min-height: 48px;
          max-height: 130px;
          resize: vertical;
        }

        .phase3-question {
          padding: 18px;
          border: 1px solid var(--border, #39343f);
          border-radius: 10px;
          margin: 15px 0;
        }

        .phase3-question h3 {
          font-size: 14px;
          margin: 0 0 12px;
        }

        .phase3-list-item {
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 12px;
          border-bottom: 1px solid var(--border, #39343f);
          padding: 11px 0;
          font-size: 13px;
        }

        .phase3-list-item button {
          background: transparent;
          border: 0;
          color: var(--text-muted, #999);
          cursor: pointer;
        }

        .phase3-summary-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 14px;
          margin-top: 20px;
        }

        .phase3-summary-item {
          border: 1px solid var(--border, #39343f);
          border-radius: 10px;
          padding: 16px;
          min-width: 0;
        }

        .phase3-summary-item h3 {
          font-size: 13px;
          margin: 0 0 9px;
        }

        .phase3-summary-item textarea {
          width: 100%;
          min-height: 100px;
          color: var(--text, #f5f3f8);
          background: var(--input-bg, var(--surface, #111));
          border: 1px solid var(--border, #39343f);
          border-radius: 9px;
          padding: 12px;
          box-sizing: border-box;
          font: inherit;
        }

        .phase3-summary-item p,
        .phase3-summary-item li {
          font-size: 13px;
          line-height: 1.6;
          color: var(--text-muted, #aaa);
        }

        .phase3-editor {
          min-height: 460px;
          resize: vertical;
          font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
          line-height: 1.65;
        }

        .phase3-alert {
          display: flex;
          align-items: flex-start;
          gap: 10px;
          padding: 13px 15px;
          border-radius: 9px;
          border: 1px solid var(--border, #444);
          margin: 15px 0;
          font-size: 13px;
        }

        .phase3-alert.error {
          border-color: #b94b4b;
          color: #e99b9b;
        }

        .phase3-alert.success {
          border-color: #378d63;
          color: #7bc99c;
        }

        .phase3-generation {
          text-align: center;
          padding: 55px 20px;
        }

        .phase3-approved {
          text-align: center;
          padding: 35px 20px;
        }

        .phase3-approved-icon {
          width: 68px;
          height: 68px;
          border-radius: 50%;
          background: rgba(53, 160, 103, .13);
          color: #43b978;
          display: grid;
          place-items: center;
          margin: 0 auto 20px;
        }

        .phase3-spinner {
          animation: phase3spin 1s linear infinite;
        }

        @keyframes phase3spin {
          to { transform: rotate(360deg); }
        }

        @media (max-width: 760px) {
          .phase3-progress {
            min-width: 760px;
          }

          .phase3-summary-grid {
            grid-template-columns: 1fr;
          }

          .phase3-card {
            padding: 17px;
          }

          .phase3-message {
            max-width: 95%;
          }

          .phase3-chat-input {
            flex-direction: column;
            align-items: stretch;
          }
        }
      `}</style>

      <div className="page-heading">
        <div>
          <div className="eyebrow">PROJECT ONBOARDING</div>
          <h1>Understand your project</h1>
          <p className="muted">
            Work with the Orchestrator to define and approve your project brief.
          </p>
        </div>
      </div>

      <div className="phase3-progress-scroll">
        <div
          className="phase3-progress"
          style={{
            "--progress": screen / (STEPS.length - 1)
          }}
        >
          <div className="phase3-progress-fill" />

          {STEPS.map((label, index) => (
            <button
              key={label}
              className={`phase3-step ${
                screen === index ? "active" : ""
              } ${screen > index ? "complete" : ""}`}
              onClick={() => goToScreen(index)}
              disabled={index > screen}
            >
              <div className="phase3-step-marker">
                {screen > index ? (
                  <Check size={15} />
                ) : (
                  index + 1
                )}
              </div>
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="phase3-alert error">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="phase3-alert success">
          <CheckCircle2 size={17} />
          <span>{notice}</span>
        </div>
      )}

      {/* SCREEN 1: PROJECT ONBOARDING */}
      {screen === 0 && (
        <section className="phase3-card">
          <h2>Let's understand your project</h2>
          <p className="phase3-muted">
            Select a cloned repository and describe the project so the
            Orchestrator can begin understanding its purpose and requirements.
          </p>

          <div className="phase3-field">
            <label>SELECTED REPOSITORY</label>
            <select
              value={projectId}
              onChange={e => setProjectId(e.target.value)}
            >
              <option value="">Choose a cloned project</option>

              {projects.map(project => {
                const id = project.id ?? project.project_id;

                return (
                  <option key={id} value={id}>
                    {project.full_name ||
                      project.name ||
                      project.project_name ||
                      id}
                  </option>
                );
              })}
            </select>
          </div>

          {selectedProject && (
            <div className="phase3-repo">
              <div>
                <strong>
                  {selectedProject.name ||
                    selectedProject.project_name ||
                    selectedProject.full_name}
                </strong>
                <div className="phase3-muted">
                  {selectedProject.full_name ||
                    selectedProject.local_path ||
                    "Selected project"}
                </div>
              </div>
              <CheckCircle2 size={20} color="#43b978" />
            </div>
          )}

          <div className="phase3-field">
            <label>PROJECT NAME</label>
            <input
              value={projectName}
              onChange={e => setProjectName(e.target.value)}
              placeholder="Enter your project name"
            />
          </div>

          <div className="phase3-field">
            <label>PROJECT DESCRIPTION</label>
            <textarea
              value={description}
              onChange={e => setDescription(e.target.value)}
              placeholder="Describe what you want to build, its purpose and the problems it should solve..."
            />
          </div>

          <div className="phase3-actions">
            <span className="phase3-muted">
              Your project information will be saved by the backend.
            </span>

            <button
              className="phase3-primary"
              onClick={startOnboarding}
              disabled={loading || !projectId}
            >
              {loading ? "Starting..." : "Continue"}
              <ArrowRight size={16} />
            </button>
          </div>
        </section>
      )}

      {/* SCREEN 2: ORCHESTRATOR CONVERSATION */}
      {screen === 1 && (
        <section className="phase3-card">
          <div className="row-between">
            <div>
              <h2>Project Orchestrator</h2>
              <p className="phase3-muted">
                Discuss your project and answer the Orchestrator's questions.
              </p>
            </div>
            <span className="state-badge good">Active</span>
          </div>

          <div className="phase3-repo">
            <Bot size={22} />
            <div>
              <strong>Orchestrator</strong>
              <div className="phase3-muted">
                Project understanding assistant
              </div>
            </div>
          </div>

          <div className="phase3-message-list">
            {messages.length === 0 && (
              <div className="phase3-message assistant">
                <small>ORCHESTRATOR</small>
                Your project description has been submitted. Send a message
                to begin the conversation. The Orchestrator will use the
                backend's response to clarify your project requirements.
              </div>
            )}

            {messages.map((message, index) => {
              const role = String(
                message.role || message.sender || "assistant"
              ).toLowerCase();

              const isUser = role === "user";

              return (
                <div
                  key={message.id || index}
                  className={`phase3-message ${
                    isUser ? "user" : "assistant"
                  }`}
                >
                  <small>{isUser ? "YOU" : "ORCHESTRATOR"}</small>
                  {message.content ||
                    message.message ||
                    message.text ||
                    ""}
                </div>
              );
            })}
          </div>

          <div className="phase3-chat-input">
            <textarea
              value={messageInput}
              onChange={e => setMessageInput(e.target.value)}
              placeholder="Type your response..."
              onKeyDown={e => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
            />

            <button
              className="phase3-primary"
              onClick={sendMessage}
              disabled={saving || !messageInput.trim()}
            >
              {saving ? (
                <LoaderCircle size={17} className="phase3-spinner" />
              ) : (
                <Send size={17} />
              )}
              Send
            </button>
          </div>

          <div className="phase3-actions">
            <button
              className="phase3-secondary"
              onClick={() => setScreen(0)}
            >
              <ArrowLeft size={15} /> Back
            </button>

            <button
              className="phase3-primary"
              onClick={openClarification}
              disabled={loading}
            >
              Continue to clarification
              <ArrowRight size={15} />
            </button>
          </div>
        </section>
      )}

      {/* SCREEN 3: REQUIREMENT CLARIFICATION */}
      {screen === 2 && (
        <section className="phase3-card">
          <h2>Let's define your requirements</h2>
          <p className="phase3-muted">
            Review the clarification questions returned by the Orchestrator.
            Your answers will be saved as project requirements.
          </p>

          {questions.length > 0 ? (
            <>
              <div className="phase3-question">
                <div className="phase3-muted">
                  QUESTION {clarificationIndex + 1} OF {questions.length}
                </div>

                <h3>
                  {typeof currentQuestion === "string"
                    ? currentQuestion
                    : currentQuestion?.question ||
                      currentQuestion?.text}
                </h3>

                {normalizeArray(currentQuestion?.options).length > 0 && (
                  <div className="phase3-field">
                    {currentQuestion.options.map(option => (
                      <label key={option}>
                        <input
                          type="radio"
                          name={`question-${clarificationIndex}`}
                          checked={currentQuestion.answer === option}
                          onChange={() =>
                            updateClarificationAnswer(option)
                          }
                        />
                        {option}
                      </label>
                    ))}
                  </div>
                )}

                <div className="phase3-field">
                  <label>YOUR ANSWER</label>
                  <textarea
                    value={currentQuestion?.answer || ""}
                    onChange={e =>
                      updateClarificationAnswer(e.target.value)
                    }
                    placeholder="Enter your answer..."
                  />
                </div>
              </div>

              <div className="phase3-actions">
                <button
                  className="phase3-secondary"
                  disabled={clarificationIndex === 0}
                  onClick={() =>
                    setClarificationIndex(index => index - 1)
                  }
                >
                  <ArrowLeft size={15} /> Previous
                </button>

                {clarificationIndex < questions.length - 1 ? (
                  <button
                    className="phase3-primary"
                    onClick={() =>
                      setClarificationIndex(index => index + 1)
                    }
                  >
                    Next question
                    <ArrowRight size={15} />
                  </button>
                ) : (
                  <button
                    className="phase3-primary"
                    onClick={() => saveRequirements()}
                    disabled={saving}
                  >
                    {saving ? "Saving..." : "Save answers"}
                    <Check size={15} />
                  </button>
                )}
              </div>
            </>
          ) : (
            <div className="phase3-question">
              <MessageSquare size={22} />
              <h3>No clarification questions available yet</h3>
              <p className="phase3-muted">
                You can continue the Orchestrator conversation or proceed
                directly to project understanding.
              </p>

              <div className="phase3-actions">
                <button
                  className="phase3-secondary"
                  onClick={() => setScreen(1)}
                >
                  Return to conversation
                </button>

                <button
                  className="phase3-primary"
                  onClick={openUnderstanding}
                  disabled={loading}
                >
                  Continue to project understanding
                  <ArrowRight size={15} />
                </button>
              </div>
            </div>
          )}

          <div className="phase3-field">
            <label>PROJECT PURPOSE</label>
            <textarea
              value={requirements.purpose}
              onChange={e =>
                updateRequirement("purpose", e.target.value)
              }
              placeholder="Describe the primary purpose..."
            />
          </div>
        </section>
      )}

      {/* SCREEN 4: PROJECT UNDERSTANDING */}
      {screen === 3 && (
        <section className="phase3-card">
          <h2>Here's what we understand</h2>
          <p className="phase3-muted">
            Review the information gathered from your description and
            clarification responses. Correct anything that is inaccurate.
          </p>

          <div className="phase3-summary-grid">
            <div className="phase3-summary-item">
              <h3>Project purpose</h3>
              <textarea
                value={requirements.purpose}
                onChange={e =>
                  updateRequirement("purpose", e.target.value)
                }
                placeholder="Not yet specified"
              />
            </div>

            <div className="phase3-summary-item">
              <h3>Technical constraints</h3>
              <textarea
                value={requirements.technical_constraints}
                onChange={e =>
                  updateRequirement(
                    "technical_constraints",
                    e.target.value
                  )
                }
                placeholder="Not yet specified"
              />
            </div>

            <div className="phase3-summary-item">
              <h3>Main objectives</h3>

              {requirements.objectives.map((item, index) => (
                <div className="phase3-list-item" key={index}>
                  <span>{item}</span>
                  <button
                    onClick={() =>
                      removeListItem("objectives", index)
                    }
                  >
                    Remove
                  </button>
                </div>
              ))}

              <input
                value={objectiveInput}
                onChange={e => setObjectiveInput(e.target.value)}
                placeholder="Add an objective"
              />

              <button
                className="phase3-secondary"
                onClick={() => {
                  addListItem("objectives", objectiveInput);
                  setObjectiveInput("");
                }}
              >
                Add objective
              </button>
            </div>

            <div className="phase3-summary-item">
              <h3>Functional requirements</h3>

              {requirements.functional_requirements.map(
                (item, index) => (
                  <div className="phase3-list-item" key={index}>
                    <span>{item}</span>
                    <button
                      onClick={() =>
                        removeListItem(
                          "functional_requirements",
                          index
                        )
                      }
                    >
                      Remove
                    </button>
                  </div>
                )
              )}

              <input
                value={functionalInput}
                onChange={e => setFunctionalInput(e.target.value)}
                placeholder="Add a requirement"
              />

              <button
                className="phase3-secondary"
                onClick={() => {
                  addListItem(
                    "functional_requirements",
                    functionalInput
                  );
                  setFunctionalInput("");
                }}
              >
                Add requirement
              </button>
            </div>

            <div className="phase3-summary-item">
              <h3>Assumptions</h3>

              {requirements.assumptions.map((item, index) => (
                <div className="phase3-list-item" key={index}>
                  <span>{item}</span>
                  <button
                    onClick={() =>
                      removeListItem("assumptions", index)
                    }
                  >
                    Remove
                  </button>
                </div>
              ))}

              <input
                value={assumptionInput}
                onChange={e => setAssumptionInput(e.target.value)}
                placeholder="Add an assumption"
              />

              <button
                className="phase3-secondary"
                onClick={() => {
                  addListItem("assumptions", assumptionInput);
                  setAssumptionInput("");
                }}
              >
                Add assumption
              </button>
            </div>

            <div className="phase3-summary-item">
              <h3>Unknowns and open questions</h3>

              {requirements.unknowns.map((item, index) => (
                <div className="phase3-list-item" key={index}>
                  <span>{item}</span>
                  <button
                    onClick={() =>
                      removeListItem("unknowns", index)
                    }
                  >
                    Remove
                  </button>
                </div>
              ))}

              <input
                value={unknownInput}
                onChange={e => setUnknownInput(e.target.value)}
                placeholder="Add an unknown"
              />

              <button
                className="phase3-secondary"
                onClick={() => {
                  addListItem("unknowns", unknownInput);
                  setUnknownInput("");
                }}
              >
                Add unknown
              </button>
            </div>
          </div>

          <div className="phase3-actions">
            <button
              className="phase3-secondary"
              onClick={() => setScreen(2)}
            >
              <ArrowLeft size={15} /> Back
            </button>

            <button
              className="phase3-primary"
              onClick={() =>
                saveRequirements({ generateAfterSave: true })
              }
              disabled={saving || loading}
            >
              {saving || loading
                ? "Saving..."
                : "Save and generate brief"}
              <ArrowRight size={15} />
            </button>
          </div>
        </section>
      )}

      {/* SCREEN 5: PROJECT BRIEF GENERATION */}
      {screen === 4 && (
        <section className="phase3-card phase3-generation">
          {briefStatus === "generating" || loading ? (
            <>
              <LoaderCircle
                size={42}
                className="phase3-spinner"
              />

              <h2>Preparing your Project Brief</h2>

              <p className="phase3-muted">
                The backend is processing your project information.
                Check the status when processing completes.
              </p>

              <button
                className="phase3-secondary"
                onClick={openReview}
                disabled={loading}
              >
                <RefreshCw size={15} />
                Check generation status
              </button>
            </>
          ) : briefStatus === "error" ? (
            <>
              <AlertCircle size={40} />

              <h2>Brief generation failed</h2>

              <p className="phase3-muted">
                Review the error and try generating the brief again.
              </p>

              <button
                className="phase3-primary"
                onClick={generateBrief}
              >
                Try again
                <RefreshCw size={15} />
              </button>
            </>
          ) : (
            <>
              <FileText size={42} />

              <h2>Generate your Project Brief</h2>

              <p className="phase3-muted">
                The Orchestrator will organize the confirmed project
                information into project_brief.md. Unresolved items will
                remain identified as unknowns.
              </p>

              <button
                className="phase3-primary"
                onClick={generateBrief}
                disabled={loading}
              >
                Generate Project Brief
                <Sparkles size={16} />
              </button>
            </>
          )}
        </section>
      )}

      {/* SCREEN 6: PROJECT BRIEF REVIEW */}
      {screen === 5 && (
        <section className="phase3-card">
          <div className="row-between">
            <div>
              <h2>Project Brief</h2>
              <p className="phase3-muted">
                Review and edit the generated Markdown document.
              </p>
            </div>

            <span className="state-badge good">
              {briefStatus === "approved" ? "Approved" : "Generated"}
            </span>
          </div>

          <div className="phase3-repo">
            <FileText size={23} />

            <div style={{ flex: 1 }}>
              <strong>project_brief.md</strong>
              <div className="phase3-muted">Markdown document</div>
            </div>

            <button
              className="phase3-secondary"
              onClick={downloadBrief}
              disabled={!brief}
            >
              <Download size={15} />
              Download
            </button>
          </div>

          <div className="phase3-field">
            <label>PROJECT BRIEF CONTENT</label>

            <textarea
              className="phase3-editor"
              value={brief}
              onChange={e => setBrief(e.target.value)}
              placeholder="The generated project brief will appear here..."
            />
          </div>

          <div className="phase3-actions">
            <button
              className="phase3-secondary"
              onClick={() => setScreen(3)}
            >
              <ArrowLeft size={15} />
              Back
            </button>

            <div style={{
              display: "flex",
              gap: 10,
              flexWrap: "wrap"
            }}>
              <button
                className="phase3-secondary"
                onClick={saveBrief}
                disabled={saving || !brief.trim()}
              >
                <Save size={15} />
                Save changes
              </button>

              <button
                className="phase3-primary"
                onClick={approveBrief}
                disabled={saving || !brief.trim()}
              >
                Approve Project Brief
                <Check size={15} />
              </button>
            </div>
          </div>
        </section>
      )}

      {/* SCREEN 7: PROJECT BRIEF APPROVAL */}
      {screen === 6 && (
        <section className="phase3-card">
          <div className="phase3-approved">
            <div className="phase3-approved-icon">
              <CheckCircle2 size={38} />
            </div>

            <h2>Project Brief approved</h2>

            <p className="phase3-muted">
              Your project requirements have been reviewed and approved.
            </p>
          </div>

          <div className="phase3-repo">
            <FileCheck size={24} />

            <div style={{ flex: 1 }}>
              <strong>project_brief.md</strong>
              <div className="phase3-muted">{projectName}</div>
            </div>

            <span className="state-badge good">Approved</span>
          </div>

          <div className="phase3-summary-grid">
            <div className="phase3-summary-item">
              <h3>Project status</h3>
              <p>Onboarded</p>
            </div>

            <div className="phase3-summary-item">
              <h3>Brief status</h3>
              <p>Approved</p>
            </div>
          </div>

          <div className="phase3-actions">
            <button
              className="phase3-secondary"
              onClick={() => setScreen(5)}
            >
              <ArrowLeft size={15} />
              View brief
            </button>

            <button
              className="phase3-primary"
              onClick={() => {
                if (onContinue) {
                  onContinue();
                } else {
                  setNotice(
                    "Project onboarding is complete. You can continue to the next workspace section."
                  );
                }
              }}
            >
              Continue to next phase
              <ArrowRight size={15} />
            </button>
          </div>
        </section>
      )}
    </div>
  );
}