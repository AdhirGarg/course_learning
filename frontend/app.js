const ANALYZE_URL = "http://localhost:8000/analyze-profile";
const COURSES_URL = "http://localhost:8000/recommend-courses";

const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("resumeFile");
const fileNameDisplay = document.getElementById("fileNameDisplay");
const uploadForm = document.getElementById("uploadForm");
const analyzeBtn = document.getElementById("analyzeBtn");
const analyzeLoader = document.getElementById("analyzeLoader");
const analyzeStatusText = analyzeLoader.querySelector("span");
const errorBanner = document.getElementById("errorBanner");

const verificationSection = document.getElementById("verificationSection");
const gapChoices = document.getElementById("gapChoices");
const customTopicInput = document.getElementById("customTopicInput");
const addTopicBtn = document.getElementById("addTopicBtn");
const findCoursesBtn = document.getElementById("findCoursesBtn");
const coursesLoader = document.getElementById("coursesLoader");
const coursesSection = document.getElementById("coursesSection");

// Live streaming preview box
const liveStreamBox = document.createElement("pre");
liveStreamBox.style.cssText =
  "display:none;background:#0f172a;color:#38bdf8;padding:0.85rem;border-radius:8px;font-size:0.8rem;max-height:140px;overflow-y:auto;margin-top:0.75rem;white-space:pre-wrap;";
analyzeLoader.parentNode.appendChild(liveStreamBox);

// Collapsible MCP & Agent Logs panel
const logsDetails = document.createElement("details");
logsDetails.style.cssText =
  "margin-top:1rem;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:8px;padding:0.6rem 0.9rem;font-size:0.82rem;";
logsDetails.innerHTML = `<summary style="cursor:pointer;font-weight:600;color:#334155;">View MCP & Agent Logs (microsoft-learn / course-finder)</summary><pre id="mcpLogsContent" style="margin:0.6rem 0 0;white-space:pre-wrap;color:#1e293b;max-height:220px;overflow-y:auto;"></pre>`;
document.querySelector(".container").appendChild(logsDetails);
const mcpLogsContent = document.getElementById("mcpLogsContent");

function appendLog(line) {
  if (!line) return;
  mcpLogsContent.textContent += line + "\n";
  mcpLogsContent.scrollTop = mcpLogsContent.scrollHeight;
}

dropZone.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  if (fileInput.files.length) {
    fileNameDisplay.textContent = `Selected: ${fileInput.files.item(0).name}`;
  }
});
dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("dragover");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("dragover");
  if (e.dataTransfer.files.length) {
    fileInput.files = e.dataTransfer.files;
    fileNameDisplay.textContent = `Selected: ${e.dataTransfer.files.item(0).name}`;
  }
});

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function appendTopicCheckbox(topic, checked = true) {
  const label = document.createElement("label");
  label.className = "choice-pill";
  label.innerHTML = `<input type="checkbox" value="${escapeHtml(topic)}" ${checked ? "checked" : ""} /> ${escapeHtml(topic)}`;
  gapChoices.appendChild(label);
}

addTopicBtn.addEventListener("click", () => {
  const val = customTopicInput.value.trim();
  if (val) {
    appendTopicCheckbox(val, true);
    customTopicInput.value = "";
  }
});
// STEP 1: Streamed Profile Analysis
uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!fileInput.files.length) {
      errorBanner.textContent = "Please select a PDF file first.";
      errorBanner.style.display = "block";
      return;
    }
  
    const formData = new FormData();
    formData.append("file", fileInput.files.item(0));
    formData.append("target_role", document.getElementById("targetRole").value);
  
    analyzeBtn.disabled = true;
    let baseStatus = "Uploading PDF...";
    let seconds = 0;
    analyzeStatusText.textContent = baseStatus;
    const timer = setInterval(() => {
      seconds += 1;
      analyzeStatusText.textContent = `${baseStatus} (${seconds}s)`;
    }, 1000);
  
    analyzeLoader.classList.add("active");
    liveStreamBox.style.display = "block";
    liveStreamBox.textContent = "Waiting for stream...\n";
    mcpLogsContent.textContent = "";
    errorBanner.style.display = "none";
    verificationSection.classList.add("hidden");
    coursesSection.classList.add("hidden");
  
    try {
      const res = await fetch(ANALYZE_URL, { method: "POST", body: formData });
      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail || "Profile verification failed.");
      }
  
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finalData = null;
  
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
  
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop();
  
        for (const line of lines) {
          if (!line.trim()) continue;
          const msg = JSON.parse(line);
          if (msg.error) throw new Error(msg.error);
          if (msg.log) appendLog(msg.log);
          if (msg.status) {
            baseStatus = msg.status;
            analyzeStatusText.textContent = `${baseStatus} (${seconds}s)`;
          }
          if (msg.chunk) {
            if (liveStreamBox.textContent === "Waiting for stream...\n") {
              liveStreamBox.textContent = "";
            }
            liveStreamBox.textContent += msg.chunk;
            liveStreamBox.scrollTop = liveStreamBox.scrollHeight;
          }
          if (msg.done) finalData = msg.result;
        }
      }
  
      if (!finalData) throw new Error("No analysis result received.");
  
      document.getElementById("candidateSummary").textContent = finalData.candidate_summary || "";
      document.getElementById("experienceVerification").textContent = finalData.experience_verification || "";
  
      const skills = finalData.verified_skills || new Array();
      document.getElementById("verifiedSkills").innerHTML = skills.length
        ? skills.map((s) => `<span class="tag">${escapeHtml(s)}</span>`).join("")
        : `<span style="color:#64748b;">No specific skills extracted.</span>`;
  
      const certsEl = document.getElementById("certificationsList");
      if (certsEl) {
        const certs = finalData.certifications || new Array();
        certsEl.innerHTML = certs.length
          ? certs.map((c) => `<span class="tag" style="background:#fef3c7;color:#92400e;">${escapeHtml(c)}</span>`).join("")
          : `<span style="color:#64748b;">No certifications found in PDF.</span>`;
      }
  
      gapChoices.innerHTML = "";
      (finalData.suggested_gaps || new Array()).forEach((gap) => appendTopicCheckbox(gap, true));
  
      verificationSection.classList.remove("hidden");
    } catch (err) {
      errorBanner.textContent = `Error: ${err.message}`;
      errorBanner.style.display = "block";
    } finally {
      clearInterval(timer);
      analyzeBtn.disabled = false;
      analyzeLoader.classList.remove("active");
      liveStreamBox.style.display = "none";
    }
  });
  
  // STEP 2 -> 3: Grouped Course Recommendations + MCP Logs
  findCoursesBtn.addEventListener("click", async () => {
    const selectedTopics = Array.from(
      gapChoices.querySelectorAll("input[type='checkbox']:checked")
    ).map((cb) => cb.value);
  
    const selectedPlatforms = Array.from(
      document.querySelectorAll("#platformChoices input[type='checkbox']:checked")
    ).map((cb) => cb.value);
  
    if (!selectedTopics.length) {
      errorBanner.textContent = "Please select or add at least one topic before searching courses.";
      errorBanner.style.display = "block";
      return;
    }
  
    findCoursesBtn.disabled = true;
    coursesLoader.classList.add("active");
    errorBanner.style.display = "none";
    coursesSection.classList.add("hidden");
  
    try {
      const res = await fetch(COURSES_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_role: document.getElementById("targetRole").value,
          selected_topics: selectedTopics,
          platforms: selectedPlatforms.length ? selectedPlatforms : new Array("all"),
        }),
      });
  
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Course search failed.");
  
      if (data.logs && data.logs.length) {
        data.logs.forEach((l) => appendLog(l));
        logsDetails.open = true;
      }
  
      const grouped = data.courses_by_topic || {};
      const topicKeys = Object.keys(grouped);
      const coursesContainer = document.getElementById("coursesList");
  
      if (!topicKeys.length) {
        coursesContainer.innerHTML = `<p style="color:#64748b;">No courses found for those selections.</p>`;
      } else {
        coursesContainer.innerHTML = topicKeys
          .map((topic) => {
            const platformMap = grouped[topic] || {};
            const platformNames = Object.keys(platformMap);
  
            const subgroupsHtml = platformNames
              .map((platName, idx) => {
                const items = platformMap[platName] || new Array();
                const cardsHtml = items.length
                  ? items
                      .map((c) => {
                        const safeUrl =
                          c.url && c.url.startsWith("http") ? c.url : "#";
                        return `<div class="course-card" style="margin-top:0.6rem;"><div class="course-header"><a class="course-title" href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.title || "Untitled Course")}</a><span class="platform-badge">${escapeHtml(c.platform || platName)}</span></div><p class="course-reason">${escapeHtml(c.reason || "")}</p></div>`;
                      })
                      .join("")
                  : `<p style="color:#64748b;font-size:0.88rem;margin:0.5rem 0;">No results returned from ${escapeHtml(platName)} for "${escapeHtml(topic)}".</p>`;
  
                // Open subgroups that have results by default (or the first one)
                const openAttr = items.length > 0 || idx === 0 ? "open" : "";
                return `<details ${openAttr} style="margin-bottom:0.75rem;border:1px solid #e2e8f0;border-radius:8px;padding:0.55rem 0.9rem;background:#ffffff;">
                  <summary style="cursor:pointer;font-weight:600;color:#0f172a;font-size:0.95rem;">
                    ${escapeHtml(platName)} <span style="color:#2563eb;font-weight:700;">(${items.length})</span>
                  </summary>
                  <div style="margin-top:0.5rem;">${cardsHtml}</div>
                </details>`;
              })
              .join("");
  
            return `<div style="margin-bottom:1.75rem;">
              <h3 style="font-size:1.1rem;color:#1e40af;border-bottom:2px solid #dbeafe;padding-bottom:0.35rem;margin-bottom:0.85rem;">
                Topic: ${escapeHtml(topic)}
              </h3>
              ${subgroupsHtml}
            </div>`;
          })
          .join("");
      }
  
  
      coursesSection.classList.remove("hidden");
    } catch (err) {
      errorBanner.textContent = `Error: ${err.message}`;
      errorBanner.style.display = "block";
    } finally {
      findCoursesBtn.disabled = false;
      coursesLoader.classList.remove("active");
    }
  });
  