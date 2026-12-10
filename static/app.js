// Cogni AI — page logic

const $ = (id) => document.getElementById(id);
const esc = (text) =>
  String(text ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let meta = null;
let lastBriefing = null;
const selectedInterests = new Set();

// ---------- tabs ----------
document.querySelectorAll(".tab").forEach((tab) => {
  tab.onclick = () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t === tab));
    document.querySelectorAll(".panel").forEach((panel) =>
      panel.classList.toggle("hidden", panel.id !== `tab-${tab.dataset.tab}`));
  };
});

// ---------- markdown ----------
function renderMarkdown(md) {
  const inline = (text) =>
    esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\[(.+?)\]\((https?:[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  const out = [];
  let list = null;
  const closeList = () => { if (list) out.push(`</${list}>`); list = null; };
  for (const raw of md.split("\n")) {
    const line = raw.trim();
    if (!line) { closeList(); continue; }
    if (line === "---") { closeList(); out.push("<hr>"); continue; }
    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    if (heading) {
      closeList();
      out.push(`<h${heading[1].length}>${inline(heading[2])}</h${heading[1].length}>`);
      continue;
    }
    const bullet = line.match(/^[-*]\s+(.*)$/);
    const numbered = line.match(/^\d+\.\s+(.*)$/);
    if (bullet || numbered) {
      const tag = bullet ? "ul" : "ol";
      if (list !== tag) { closeList(); out.push(`<${tag}>`); list = tag; }
      out.push(`<li>${inline((bullet || numbered)[1])}</li>`);
      continue;
    }
    closeList();
    out.push(`<p>${inline(line)}</p>`);
  }
  closeList();
  return out.join("");
}

// ---------- load page ----------
async function loadMeta() {
  meta = await fetch("/api/meta").then((r) => r.json());
  const { counts, llm, backend } = meta;
  $("status").textContent =
    `Database: ${backend} · Classifier: ${llm.enabled ? llm.model : "rules (no LLM key)"} · ` +
    `${counts.tools} tools · ${counts.updates} updates · ${counts.news} news items`;

  $("user-select").innerHTML = meta.users
    .map((user) => `<option value="${user.id}">${esc(user.name)} (${esc(user.email)})</option>`)
    .join("");

  $("interest-chips").innerHTML = meta.categories
    .map((category) => `<span class="chip" data-slug="${esc(category.slug)}">${esc(category.name)}</span>`)
    .join("");
  $("interest-chips").onclick = (event) => {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    const slug = chip.dataset.slug;
    if (selectedInterests.has(slug)) { selectedInterests.delete(slug); chip.classList.remove("on"); }
    else { selectedInterests.add(slug); chip.classList.add("on"); }
  };
}

// ---------- briefing ----------
function renderItems(items) {
  $("brief-items").innerHTML = items.map((item) => {
    const kind = item.kind === "new_tool" ? '<span class="badge new">New tool</span>'
      : '<span class="badge">Update</span>';
    const bar = (label, value) => `
      <div>
        <div class="bar-label">${label} ${Math.round(value * 100)}</div>
        <div class="bar"><i style="width:${Math.round(value * 100)}%"></i></div>
      </div>`;
    return `<article class="item">
      <div class="item-head">
        <div>
          <span class="meta">${esc(item.category)} · ${item.published_at.slice(0, 10)}</span>
          <h3>${esc(item.tool)}</h3>
        </div>
        <div>
          ${kind} <span class="score">${Math.round(item.score * 100)}</span>
        </div>
      </div>
      <p>${esc(item.summary)}</p>
      <div class="bars">
        ${bar("Interest", item.interest)}
        ${bar("Recency", item.recency)}
        ${bar("Novelty", item.novelty)}
      </div>
    </article>`;
  }).join("");
}

$("make-brief").onclick = async () => {
  const userId = $("user-select").value;
  $("make-brief").disabled = true;
  try {
    const response = await fetch(`/api/briefings?user_id=${encodeURIComponent(userId)}`, { method: "POST" });
    if (!response.ok) throw new Error(`Server returned ${response.status}`);
    lastBriefing = await response.json();
    renderItems(lastBriefing.items);
    $("brief-markdown").innerHTML = renderMarkdown(lastBriefing.markdown);
    $("brief-output").classList.remove("hidden");
    $("status").textContent = `Briefing #${lastBriefing.briefing_id} ready · model ${lastBriefing.model}`;
    $("brief-output").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    $("status").textContent = "Error: " + error.message;
  } finally {
    $("make-brief").disabled = false;
  }
};

$("toggle-form").onclick = () => $("brief-form").classList.toggle("hidden");

$("create-user").onclick = async () => {
  const body = {
    name: $("new-name").value.trim() || "Student",
    email: $("new-email").value.trim(),
    interests: [...selectedInterests],
  };
  if (!body.email) { $("status").textContent = "Add an email first."; return; }
  const response = await fetch("/api/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) { $("status").textContent = "Could not create the student."; return; }
  await loadMeta();
  $("user-select").value = String((await response.json()).id);
  $("brief-form").classList.add("hidden");
  $("status").textContent = "Student saved. Click Make briefing.";
};

$("toggle-md").onclick = () => {
  const box = $("brief-markdown");
  const hidden = box.classList.toggle("hidden");
  $("toggle-md").textContent = hidden ? "Show text" : "Hide text";
};

$("download-md").onclick = () => {
  if (!lastBriefing) return;
  const blob = new Blob([lastBriefing.markdown], { type: "text/markdown" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `cogni-briefing-${lastBriefing.briefing_id}.md`;
  link.click();
  URL.revokeObjectURL(link.href);
};

// ---------- news lab ----------
function showClassification(result) {
  const box = $("classify-result");
  const kindClass = result.kind === "new_tool" ? "new" : result.kind === "unrelated" ? "off" : "";
  box.innerHTML = `
    <div><span class="badge ${kindClass}">${esc(result.kind.replace("_", " "))}</span>
      <strong>${esc(result.category)}</strong>${result.tool_name ? " · " + esc(result.tool_name) : ""}
      · confidence ${Math.round(result.confidence * 100)}%</div>
    <p>${esc(result.rationale)}</p>
    <p class="muted">Classifier: ${esc(result.model)}</p>`;
  box.classList.remove("hidden");
}

$("classify").onclick = async () => {
  const headline = $("headline").value.trim();
  if (!headline) return;
  const result = await fetch("/api/classify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ headline }),
  }).then((r) => r.json());
  showClassification(result);
};

$("store").onclick = async () => {
  const headline = $("headline").value.trim();
  if (!headline) return;
  const url = $("news-url").value.trim() || `https://manual.local/${Date.now()}`;
  const response = await fetch("/api/news", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ headline, url, source: $("news-source").value.trim() || "manual" }),
  });
  const report = await response.json();
  if (!response.ok) {
    $("classify-result").innerHTML = `<p>${esc(report.detail || "Could not store the item.")}</p>`;
    $("classify-result").classList.remove("hidden");
    return;
  }
  showClassification({
    kind: report.kind,
    category: report.category,
    tool_name: report.tool,
    confidence: report.confidence,
    rationale: report.rationale,
    model: report.classifier,
  });
  $("classify-result").innerHTML += `<p><strong>Two-sentence brief:</strong> ${esc(report.summary)}</p>`;
  await Promise.all([loadMeta(), loadNews(), loadCatalog()]);
};

async function loadNews() {
  const items = await fetch("/api/news?limit=12").then((r) => r.json());
  $("news-list").innerHTML = items.map((item) => {
    const c = item.classification;
    const kind = c ? `<span class="badge ${c.kind === "new_tool" ? "new" : c.kind === "unrelated" ? "off" : ""}">${esc(c.kind.replace("_", " "))}</span>` : "";
    return `<div class="row-item">
      <div class="top">
        <span>${kind}${esc(item.headline)}</span>
        <span class="small">${item.published_at.slice(0, 10)}</span>
      </div>
      <div class="small">${c ? `${esc(c.category || "")}${c.tool ? " · " + esc(c.tool) : ""} · ${Math.round(c.confidence * 100)}% · ${esc(c.model)}` : "not classified"}</div>
      <a href="${esc(item.url)}" target="_blank" rel="noopener">source</a>
    </div>`;
  }).join("");
}

// ---------- catalog ----------
async function loadCatalog() {
  const tools = await fetch("/api/tools").then((r) => r.json());
  $("catalog-note").textContent = `${tools.length} tools. Each card shows the stored update history and source links.`;
  $("tool-list").innerHTML = tools.map((tool) => `
    <div class="row-item">
      <div class="top">
        <span><strong>${esc(tool.name)}</strong> · ${esc(tool.category)}</span>
        <span class="small">${tool.free_tier ? "free plan" : "$" + tool.price_usd_month + "/mo"}</span>
      </div>
      <div class="small">${esc(tool.description)}</div>
      <div class="small">${tool.updates.length} update(s) · first seen ${tool.first_seen_at.slice(0, 10)}</div>
      ${tool.updates.map((u) => `<div class="small">• ${u.published_at.slice(0, 10)} — ${esc(u.summary)}</div>`).join("")}
      <a href="${esc(tool.website_url)}" target="_blank" rel="noopener">${esc(tool.website_url)}</a>
    </div>`).join("");
}

loadMeta().then(() => Promise.all([loadNews(), loadCatalog()]))
  .catch((error) => ($("status").textContent = "Error: " + error.message));
