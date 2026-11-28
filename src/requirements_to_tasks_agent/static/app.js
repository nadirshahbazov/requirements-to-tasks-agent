"use strict";

const byId = (id) => document.getElementById(id);
const workspaceStorageKey = "requirements-agent.current-workspace";
const state = { workspace: null, plan: null, source: null, tab: "overview", busy: false, example: false, changes: null, selectedMode: false };

function element(name, value, className) {
  const node = document.createElement(name);
  if (value !== undefined && value !== null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function button(label, action, className = "secondary") {
  const node = element("button", label, className);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function modeName(mode) {
  return mode === "openai_compatible" ? "Live AI" : "Offline rules";
}

function updateMode() {
  const mode = state.workspace?.mode || byId("mode").value;
  byId("active-mode").textContent = modeName(mode);
  byId("mode-note").textContent = mode === "demo"
    ? "Offline rules analyze supported patterns locally and need no API key."
    : "Live AI sends the document and applicable answers to the server-configured provider.";
}

async function api(path, method = "GET", data) {
  const options = { method, headers: { Accept: "application/json" } };
  if (data instanceof FormData) {
    options.body = data;
  } else if (data !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) {
    const error = new Error([payload.code, payload.message].filter(Boolean).join(" — ") || "The request failed.");
    error.code = payload.code;
    throw error;
  }
  return payload;
}

function savedWorkspace() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(workspaceStorageKey));
    return saved && /^w-[a-f0-9]{32}$/.test(saved.id) ? saved : null;
  } catch {
    return null;
  }
}

function rememberWorkspace() {
  try {
    if (state.workspace) {
      sessionStorage.setItem(workspaceStorageKey, JSON.stringify({
        id: state.workspace.id,
        example: state.example,
      }));
    } else {
      sessionStorage.removeItem(workspaceStorageKey);
    }
  } catch {
    // The current workspace remains open when the browser disables tab storage.
  }
}

function endpoint(route = "") {
  return `/api/workspaces/${state.workspace.id}${route}`;
}

async function work(message, operation) {
  if (state.busy) return;
  state.busy = true;
  byId("error").hidden = true;
  byId("progress").textContent = message;
  document.querySelector("main").setAttribute("aria-busy", "true");
  try {
    await operation();
  } catch (error) {
    byId("error").textContent = error.message || "An unexpected error occurred.";
    byId("error").hidden = false;
    byId("error").scrollIntoView({ block: "nearest" });
  } finally {
    state.busy = false;
    byId("progress").textContent = "";
    document.querySelector("main").removeAttribute("aria-busy");
  }
}

function readFile(picker) {
  const file = picker.files[0];
  if (file && !/\.(txt|md)$/i.test(file.name)) throw new Error("Upload a .txt or .md file.");
  if (file && file.size > 262144) throw new Error("The document exceeds the 256 KiB limit.");
  return file;
}

async function loadInitial({ kind, source, file, title, mode, filename }) {
  state.plan = null;
  state.changes = null;
  state.tab = "overview";
  state.example = kind === "example";
  if (file || filename) {
    const data = new FormData();
    data.set("title", title);
    data.set("mode", mode);
    data.set("file", file || new File([source], filename, { type: "text/markdown" }));
    state.workspace = await api("/api/workspaces/upload", "POST", data);
  } else {
    state.workspace = await api("/api/workspaces", "POST", { title, mode, source_text: source });
  }
  rememberWorkspace();
  showWorkspace();
  await showSource(state.workspace.source_revision_id);
  await runPlan(mode);
}

async function refreshPlan(plan) {
  state.workspace = await api(endpoint());
  state.plan = plan;
  state.changes = plan.changes;
  if (state.source?.source.revision_id !== state.workspace.source_revision_id) {
    await showSource(state.workspace.source_revision_id);
  }
  showWorkspace();
}

async function runPlan(mode) {
  state.workspace.mode = mode;
  showWorkspace();
  try {
    const result = await api(endpoint("/analyze"), "POST", { mode });
    await refreshPlan(result.plan);
  } catch (error) {
    state.workspace = await api(endpoint());
    showWorkspace();
    throw error;
  }
}

function showWorkspace() {
  byId("import-panel").hidden = !!state.workspace;
  byId("workspace").hidden = !state.workspace;
  updateMode();
  if (!state.workspace) return;
  const current = state.workspace;
  byId("workspace-title").textContent = current.title;
  const planLabel = state.plan ? ` · plan ${state.plan.plan_version}` : "";
  const priorRevision = state.plan && state.plan.source_revision_id !== current.source_revision_id
    ? ` from ${state.plan.source_revision_id}` : "";
  byId("workspace-state").textContent = `${current.source_revision_id} · ${current.status}${planLabel}${priorRevision}`;
  byId("run-actions").hidden = !["failed", "imported"].includes(current.status);
  byId("retry-offline").hidden = current.mode === "demo";
  byId("example-v2").hidden = !state.example || current.revisions.length > 1;
  byId("exports").replaceChildren();
  if (state.plan) {
    for (const [format, label] of [["json", "Download JSON"], ["md", "Markdown"], ["csv", "Task CSV"], ["requirements-csv", "Requirements CSV"]]) {
      const link = element("a", label, "button secondary export-link");
      link.href = endpoint(`/export?format=${format}&plan_version=${state.plan.plan_version}`);
      link.download = "";
      if (format === "json") link.title = "Includes the complete normalized source document.";
      byId("exports").append(link);
    }
  }
  byId("source-version").replaceChildren(...current.revisions.map(({id}) => {
    const option = element("option", id);
    option.value = id;
    return option;
  }));
  byId("source-version").value = state.source?.source.revision_id || current.source_revision_id;
  renderPlan();
}

async function showSource(revision, highlight) {
  if (!state.source || state.source.source.revision_id !== revision) {
    state.source = await api(endpoint(`/source/${revision}`));
  }
  byId("source-version").value = revision;
  byId("source-filename").textContent = state.source.source.filename;
  const lines = state.source.lines.map((line) => {
    const row = element("div", null, "source-line");
    const text = element("span", null, "line-text");
    text.dataset.start = line.start;
    const number = element("span", line.number, "line-number");
    number.setAttribute("aria-hidden", "true");
    if (highlight && line.start < highlight.end && line.end > highlight.start) {
      // Source offsets use Unicode code points. JavaScript string slicing uses UTF-16 units.
      const chars = Array.from(line.text);
      const start = Math.max(0, highlight.start - line.start);
      const end = Math.min(chars.length, highlight.end - line.start);
      text.append(chars.slice(0, start).join(""), element("mark", chars.slice(start, end).join("")), chars.slice(end).join(""));
    } else {
      text.textContent = line.text;
    }
    row.append(number, text);
    return row;
  });
  byId("source-lines").replaceChildren(...lines);
  if (highlight) byId("source-lines").querySelector("mark")?.scrollIntoView({ behavior: "auto", block: "nearest" });
}

function spanLink(span, labelled = true) {
  const line = span.line_start === span.line_end ? `Line ${span.line_start}` : `Lines ${span.line_start}–${span.line_end}`;
  return button(labelled ? `${line} · ${span.source_revision_id}` : line, () =>
    work("Opening source evidence…", () => showSource(span.source_revision_id, span)),
  "secondary evidence-link");
}

function evidenceLinks(items) {
  const row = element("div", null, "actions");
  for (const item of items) {
    if (item.span) row.append(spanLink(item.span));
    else row.append(element("span", `${item.answer_id} · ${item.quote}`, "badge"));
  }
  return row;
}

function list(items, format, empty = "None recorded.") {
  if (!items.length) return element("p", empty, "muted");
  const ul = element("ul", null, "plan-list");
  for (const item of items) {
    const li = element("li", null, "plan-item");
    li.append(...format(item));
    ul.append(li);
  }
  return ul;
}

function formatQuestion(question) {
  const result = [
    element("p", `${question.id} · ${question.question}`),
    element("span", question.state === "open" ? (question.blocking ? "Unresolved" : "Review") : question.state, question.state === "open" ? "badge warning-badge" : "badge"),
    element("p", question.reason, "hint"),
    evidenceLinks(question.evidence),
  ];
  if (question.state === "open" && state.plan.source_revision_id === state.workspace.source_revision_id) {
    const form = element("form");
    const id = `answer-${question.id}`;
    const label = element("label", `Answer ${question.id}`);
    label.htmlFor = id;
    const input = element("textarea");
    input.id = id;
    input.maxLength = 4000;
    input.required = true;
    const submit = element("button", "Save answer and regenerate");
    form.append(label, input, submit);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      work("Applying clarification…", async () => {
        const result = await api(endpoint("/answers"), "POST", { answers: [{ question_id: question.id, text: input.value }] });
        await refreshPlan(result.plan);
      });
    });
    result.push(form);
  }
  return result;
}

function overview(plan) {
  const metrics = element("div", null, "plan-summary");
  const open = plan.questions.filter((question) => question.state === "open").length;
  for (const [value, label] of [[plan.requirements.length, "Requirements"], [open, "Open questions"], [plan.tasks.length, "Tasks"]]) {
    const card = element("div", null, "metric");
    card.append(element("strong", value), element("span", label));
    metrics.append(card);
  }
  return [
    metrics,
    element("h3", "Questions"),
    list(plan.questions, formatQuestion, "No open or recorded questions."),
    element("h3", "Requirements"),
    list(plan.requirements, (req) => [
      element("p", `${req.id} · ${req.description}`),
      element("span", req.extraction_status, "badge"), element("span", req.type, "badge"),
      ...req.source_spans.map((span) => spanLink(span, false)),
    ], "No supported requirement pattern found. Mark a source span or add an explicit requirement label."),
    element("h3", "Assumptions"),
    list(plan.assumptions, (assumption) => [
      element("span", assumption.state, "badge warning-badge"),
      element("p", assumption.value), element("p", assumption.reason, "hint"),
    ]),
  ];
}

function stories(plan) {
  return [
    element("h3", "Proposed stories"),
    list(plan.stories, (story) => [
      element("p", `${story.id} · ${story.requirement_ids.join(", ")}`),
      element("span", "Implementation proposal", "badge"),
      element("p", `Actor: ${story.actor || "Unspecified"} · Goal: ${story.goal || "Unspecified"}`),
      ...(story.benefit ? [element("p", `Benefit: ${story.benefit}`)] : []),
    ]),
    element("h3", "Acceptance criteria"),
    list(plan.criteria, (criterion) => [
      element("p", `${criterion.id} · ${criterion.requirement_ids.join(", ")}`),
      element("span", criterion.readiness.replaceAll("_", " "), criterion.readiness === "ready" ? "badge" : "badge warning-badge"),
      element("p", criterion.condition),
      element("p", criterion.outcome || `Blocked by ${criterion.blocked_by.join(", ")}.`),
      evidenceLinks(criterion.evidence),
    ]),
  ];
}

function tasks(plan) {
  return [
    element("h3", "Implementation and verification"),
    list(plan.tasks, (task) => [
      element("p", `${task.id} · ${task.title}`), element("span", "Implementation proposal", "badge"),
      element("p", task.description), element("p", `Requirements: ${task.requirement_ids.join(", ")} · Criteria: ${task.criterion_ids.join(", ")}`, "hint"),
      ...(task.blockers.length ? [element("p", `Blocked by ${task.blockers.join(", ")}.`, "hint")] : []),
    ]),
    element("h3", "Dependencies"),
    list(plan.dependencies, (edge) => [
      element("p", `${edge.predecessor_id} → ${edge.successor_id}`), element("p", edge.reason, "hint"),
    ]),
    element("p", `Execution order: ${plan.validation.topological_order.join(" → ") || "No tasks"}`, "hint"),
  ];
}

function changes(plan) {
  const report = state.changes || plan.changes;
  if (!report?.from_plan_version) return [element("p", "Analyze a revision or save a clarification to compare its plan.", "muted")];
  const select = element("select");
  select.id = "compare";
  for (const version of state.workspace.plan_versions.filter((row) => row.version < plan.plan_version)) {
    const option = element("option", `Plan ${version.version} · ${version.source_revision_id}`);
    option.value = version.version;
    select.append(option);
  }
  select.value = report.from_plan_version;
  select.addEventListener("change", () => work("Comparing plans…", async () => {
    state.changes = await api(endpoint(`/changes?from_plan=${select.value}&to_plan=${plan.plan_version}`));
    renderPlan();
  }));
  const label = element("label", "Compare current plan with");
  label.htmlFor = select.id;
  return [
    label, select,
    element("h3", "Requirement impact"),
    list(report.requirements, (row) => [
      element("p", `${row.requirement_id} · ${row.state}`),
      element("p", row.after[0]?.quote || row.before[0]?.quote),
      ...(row.unresolved_relationship ? [element("span", "Possible rewrite, continuity unresolved", "badge warning-badge")] : []),
      ...(row.before.length ? [spanLink(row.before[0])] : []),
      ...(row.after.length ? [spanLink(row.after[0])] : []),
      ...(row.task_ids.length ? [element("p", `Affected tasks: ${row.task_ids.join(", ")}`, "hint")] : []),
      ...(row.criterion_ids.length ? [element("p", `Affected criteria: ${row.criterion_ids.join(", ")}`, "hint")] : []),
      ...(row.story_ids.length ? [element("p", `Affected stories: ${row.story_ids.join(", ")}`, "hint")] : []),
    ]),
    element("h3", "Clarification impact"),
    list(report.clarification_changes, (row) => [
      element("p", `${row.answer_id} · ${row.disposition}`), evidenceLinks(row.evidence),
    ]),
  ];
}

function evidence(plan) {
  const applicability = new Map(plan.answer_applicability.map((row) => [row.answer_id, row]));
  return [
    element("h3", "Validation"),
    ...plan.validation.notes.map((note) => element("p", note)),
    element("h3", "Clarification history"),
    list(plan.clarification_answers, (answer) => [
      element("p", `${answer.id} · ${applicability.get(answer.id)?.disposition} · ${answer.source_revision_id}`),
      element("p", answer.text),
      evidenceLinks(applicability.get(answer.id)?.evidence || []),
    ]),
    element("h3", "Source identity"),
    element("p", `${plan.source_revision_id} · SHA-256 ${plan.source_sha256}`, "mono"),
  ];
}

function renderPlan() {
  const tabs = { overview, stories, tasks, changes, evidence };
  for (const item of document.querySelectorAll("[data-tab]")) {
    item.setAttribute("aria-pressed", String(item.dataset.tab === state.tab));
  }
  const view = byId("plan-view");
  view.replaceChildren(...(state.plan ? tabs[state.tab](state.plan) : [
    element("p", "Run a plan to inspect the extracted requirements and proposals.", "muted"),
  ]));
}

async function revise(source, filename) {
  if (!source.trim()) throw new Error("Paste or upload the revised source.");
  state.workspace = await api(endpoint("/revisions"), "POST", { filename, source_text: source });
  byId("revision-panel").open = false;
  byId("revision").reset();
  await showSource(state.workspace.source_revision_id);
  state.tab = "changes";
  await runPlan(state.workspace.mode);
}

function markedRange() {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || !selection.rangeCount || state.source?.source.revision_id !== state.workspace.source_revision_id) {
    throw new Error("Select text in the current numbered source revision.");
  }
  const range = selection.getRangeAt(0);
  const offset = (container, position) => {
    const parent = (container.nodeType === Node.TEXT_NODE ? container.parentElement : container).closest(".line-text");
    if (!parent) throw new Error("Select source text, excluding line numbers.");
    const prefix = document.createRange();
    prefix.selectNodeContents(parent);
    prefix.setEnd(container, position);
    return Number(parent.dataset.start) + Array.from(prefix.toString()).length;
  };
  return { start: offset(range.startContainer, range.startOffset), end: offset(range.endContainer, range.endOffset) };
}

byId("try-example").addEventListener("click", () => work("Analyzing the invoice approval example…", async () => {
  const fixture = await api("/api/examples/v1");
  await loadInitial({ kind: "example", source: fixture.source_text, title: fixture.title, filename: fixture.filename, mode: "demo" });
}));

byId("import").addEventListener("submit", (event) => {
  event.preventDefault();
  work("Importing and analyzing requirements…", async () => {
    const file = readFile(byId("upload"));
    const source = byId("paste").value;
    if (file && source.trim()) throw new Error("Choose either pasted text or an uploaded file.");
    if (!file && !source.trim()) throw new Error("Paste or upload a requirements document.");
    await loadInitial({ source, file, mode: byId("mode").value, title: byId("title").value.trim() || file?.name || "Requirements document" });
  });
});
byId("mode").addEventListener("change", () => { state.selectedMode = true; updateMode(); });
byId("retry").addEventListener("click", () => work("Retrying the plan…", () => runPlan(state.workspace.mode)));
byId("retry-offline").addEventListener("click", () => work("Analyzing with Offline rules…", () => runPlan("demo")));
byId("source-version").addEventListener("change", () => work("Opening source revision…", () => showSource(byId("source-version").value)));
function closeWorkspace() {
  Object.assign(state, { workspace: null, plan: null, source: null, changes: null, example: false });
  rememberWorkspace();
  byId("import").reset();
  byId("error").hidden = true;
  showWorkspace();
}

byId("new").addEventListener("click", () => {
  if (!state.busy) closeWorkspace();
});
byId("delete").addEventListener("click", () => {
  if (!window.confirm("Delete this workspace and all its saved revisions?")) return;
  work("Deleting workspace…", async () => {
    await api(endpoint(), "DELETE");
    closeWorkspace();
  });
});
byId("mark").addEventListener("click", () => work("Validating source selection…", async () => {
  const result = await api(endpoint("/requirements"), "POST", markedRange());
  await refreshPlan(result.plan);
}));
byId("mark").addEventListener("mousedown", (event) => event.preventDefault());
byId("example-v2").addEventListener("click", () => work("Analyzing the example revision…", async () => {
  const fixture = await api("/api/examples/v2");
  await revise(fixture.source_text, fixture.filename);
}));
byId("revision").addEventListener("submit", (event) => {
  event.preventDefault();
  work("Analyzing the revised requirements…", async () => {
    const file = readFile(byId("revision-upload"));
    const pasted = byId("revision-paste").value;
    if (file && pasted.trim()) throw new Error("Choose either pasted text or an uploaded file.");
    let source = pasted;
    if (file) {
      try {
        source = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      } catch {
        throw new Error("The new revision must use UTF-8 text.");
      }
    }
    await revise(source, file?.name || "revision.md");
  });
});
for (const item of document.querySelectorAll("[data-tab]")) {
  item.addEventListener("click", () => {
    state.tab = item.dataset.tab;
    renderPlan();
  });
}

updateMode();
const saved = savedWorkspace();
if (saved) {
  work("Reopening the current workspace…", async () => {
    try {
      state.workspace = await api(`/api/workspaces/${saved.id}`);
    } catch (error) {
      if (error.code === "WORKSPACE_EXPIRED") rememberWorkspace();
      throw error;
    }
    state.plan = state.workspace.plan;
    state.changes = state.plan?.changes;
    state.example = saved.example === true;
    showWorkspace();
    await showSource(state.workspace.source_revision_id);
  });
}
api("/readyz").then(({ default_mode }) => {
  if (!state.workspace && !state.selectedMode && default_mode) {
    byId("mode").value = default_mode;
    updateMode();
  }
}).catch(() => {});
