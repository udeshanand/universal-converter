const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const browseBtn = document.getElementById("browseBtn");
const fileListWrap = document.getElementById("fileListWrap");
const fileList = document.getElementById("fileList");
const fileCount = document.getElementById("fileCount");
const clearFilesBtn = document.getElementById("clearFilesBtn");
const targetSection = document.getElementById("targetSection");
const targetGrid = document.getElementById("targetGrid");
const targetHint = document.getElementById("targetHint");
const optionsSection = document.getElementById("optionsSection");
const qualityGroup = document.getElementById("qualityGroup");
const resizeGroup = document.getElementById("resizeGroup");
const dpiGroup = document.getElementById("dpiGroup");
const mergeGroup = document.getElementById("mergeGroup");
const qualityInput = document.getElementById("qualityInput");
const qualityVal = document.getElementById("qualityVal");
const widthInput = document.getElementById("widthInput");
const heightInput = document.getElementById("heightInput");
const keepAspectInput = document.getElementById("keepAspectInput");
const dpiInput = document.getElementById("dpiInput");
const mergePdfInput = document.getElementById("mergePdfInput");
const actionBar = document.getElementById("actionBar");
const convertBtn = document.getElementById("convertBtn");
const statusBox = document.getElementById("statusBox");
const supportedMatrix = document.getElementById("supportedMatrix");
const themeToggle = document.getElementById("themeToggle");
const themeIcon = document.getElementById("themeIcon");
const limitTags = document.getElementById("limitTags");
const step1Chip = document.getElementById("step1Chip");
const step2Chip = document.getElementById("step2Chip");
const step3Chip = document.getElementById("step3Chip");

const API_BASE = ((window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) || "").replace(/\/$/, "");

let registry = { ffmpeg_available: false, formats: {}, limits: null };
let selectedFiles = [];
let selectedTarget = null;
let objectUrls = [];

async function loadFormats() {
  try {
    const res = await fetch(`${API_BASE}/api/formats`);
    registry = await res.json();
    if (registry.limits) {
      limitTags.innerHTML = `
        <span>Max ${registry.limits.max_file_size_mb} MB / file</span>
        <span>Up to ${registry.limits.max_files} files</span>
        <span>Batch ZIP &amp; Photo-to-PDF</span>
      `;
    }
    renderSupportedMatrix();
  } catch (err) {
    showStatus("Could not reach conversion server. If on Render Free tier, wait ~30s and refresh.", "error");
  }
}

function renderSupportedMatrix() {
  const byCat = { image: [], document: [], data: [], audio: [], video: [] };
  for (const [ext, info] of Object.entries(registry.formats || {})) {
    if (byCat[info.category]) byCat[info.category].push(ext.toUpperCase());
  }
  const labels = {
    image: "Photos & Images",
    document: "Documents",
    data: "Spreadsheets & Data",
    audio: "Audio (FFmpeg)",
    video: "Video (FFmpeg)",
  };
  supportedMatrix.innerHTML = "";
  for (const [cat, exts] of Object.entries(byCat)) {
    if (!exts.length) continue;
    const div = document.createElement("div");
    div.className = "matrix-box";
    div.innerHTML = `<h4>${labels[cat]}</h4><p>${exts.join(", ")}</p>`;
    supportedMatrix.appendChild(div);
  }
}

function getExt(filename) {
  const idx = filename.lastIndexOf(".");
  return idx >= 0 ? filename.slice(idx + 1).toLowerCase() : "";
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function setStep(step) {
  step1Chip.classList.toggle("active", step >= 1);
  step2Chip.classList.toggle("active", step >= 2);
  step3Chip.classList.toggle("active", step >= 3);
}

function addFiles(files) {
  for (const f of files) {
    selectedFiles.push(f);
  }
  renderFiles();
}

function clearThumbUrls() {
  objectUrls.forEach((u) => URL.revokeObjectURL(u));
  objectUrls = [];
}

function renderFiles() {
  clearThumbUrls();
  fileList.innerHTML = "";
  fileCount.textContent = selectedFiles.length;

  if (selectedFiles.length === 0) {
    fileListWrap.classList.add("hidden");
    targetSection.classList.add("hidden");
    optionsSection.classList.add("hidden");
    actionBar.classList.add("hidden");
    selectedTarget = null;
    setStep(1);
    return;
  }

  setStep(2);
  fileListWrap.classList.remove("hidden");

  selectedFiles.forEach((f, idx) => {
    const ext = getExt(f.name);
    const info = registry.formats[ext];
    const cat = info ? info.category : "unsupported";
    const isPreviewable = f.type.startsWith("image/") && f.size < 10 * 1024 * 1024;
    let mediaEl = `<span class="badge">${ext || "?"}</span>`;
    if (isPreviewable) {
      const thumbUrl = URL.createObjectURL(f);
      objectUrls.push(thumbUrl);
      mediaEl = `<img src="${thumbUrl}" alt="" class="thumb" />`;
    }

    const li = document.createElement("li");
    li.className = "file-item";
    li.innerHTML = `
      <div class="file-meta">
        ${mediaEl}
        <div class="file-text">
          <span class="file-name" title="${f.name}">${f.name}</span>
          <span class="file-size">${formatSize(f.size)} · ${cat}</span>
        </div>
      </div>
      <button class="remove-btn" type="button" data-idx="${idx}" title="Remove">✕</button>
    `;
    fileList.appendChild(li);
  });

  document.querySelectorAll(".remove-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      const idx = Number(e.currentTarget.dataset.idx);
      selectedFiles.splice(idx, 1);
      renderFiles();
    });
  });

  computeCommonTargets();
}

function computeCommonTargets() {
  targetGrid.innerHTML = "";
  const targetSets = selectedFiles.map((f) => {
    const info = registry.formats[getExt(f.name)];
    return info ? new Set(info.targets) : new Set();
  });

  let common = [];
  if (targetSets.length > 0) {
    common = [...targetSets[0]].filter((t) => targetSets.every((s) => s.has(t)));
  }

  targetSection.classList.remove("hidden");
  actionBar.classList.remove("hidden");

  if (common.length === 0) {
    targetHint.textContent = "No common output format for these files.";
    selectedTarget = null;
    convertBtn.disabled = true;
    optionsSection.classList.add("hidden");
    return;
  }

  targetHint.textContent =
    selectedFiles.length > 1
      ? "Multiple files bundle into a ZIP (or 1 PDF for photos)."
      : "Pick your output format";

  if (!common.includes(selectedTarget)) {
    selectedTarget = common[0];
  }

  common.forEach((t) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `target-btn ${t === selectedTarget ? "active" : ""}`;
    btn.textContent = `.${t}`;
    btn.addEventListener("click", () => {
      selectedTarget = t;
      document.querySelectorAll(".target-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      updateOptionsVisibility();
    });
    targetGrid.appendChild(btn);
  });

  convertBtn.disabled = false;
  updateOptionsVisibility();
}

function updateOptionsVisibility() {
  const categories = selectedFiles.map((f) => {
    const info = registry.formats[getExt(f.name)];
    return info ? info.category : "";
  });
  const allImages = categories.length > 0 && categories.every((c) => c === "image");
  const hasPdfToImage =
    categories.includes("document") &&
    selectedFiles.some((f) => getExt(f.name) === "pdf") &&
    ["png", "jpg", "jpeg"].includes(selectedTarget);

  qualityGroup.classList.toggle("hidden", !allImages);
  resizeGroup.classList.toggle("hidden", !allImages);
  mergeGroup.classList.toggle("hidden", !(allImages && selectedFiles.length > 1 && selectedTarget === "pdf"));
  dpiGroup.classList.toggle("hidden", !hasPdfToImage);

  const anyVisible =
    !qualityGroup.classList.contains("hidden") ||
    !resizeGroup.classList.contains("hidden") ||
    !mergeGroup.classList.contains("hidden") ||
    !dpiGroup.classList.contains("hidden");

  optionsSection.classList.toggle("hidden", !anyVisible);
}

function showStatus(msg, type = "info") {
  statusBox.textContent = msg;
  statusBox.className = `status-banner ${type}`;
  statusBox.classList.remove("hidden");
}

async function handleConvert() {
  if (!selectedFiles.length || !selectedTarget) return;

  convertBtn.disabled = true;
  convertBtn.querySelector("span").textContent = "Converting...";
  showStatus("Converting your file(s) securely...", "info");

  const formData = new FormData();
  selectedFiles.forEach((f) => formData.append("files", f));
  formData.append("target_format", selectedTarget);
  formData.append("quality", qualityInput.value);
  if (widthInput.value) formData.append("width", widthInput.value);
  if (heightInput.value) formData.append("height", heightInput.value);
  formData.append("keep_aspect", keepAspectInput.checked ? "true" : "false");
  formData.append("dpi", dpiInput.value);
  formData.append("merge_images_pdf", mergePdfInput.checked ? "true" : "false");

  try {
    const res = await fetch(`${API_BASE}/api/convert`, { method: "POST", body: formData });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || `Server error (${res.status})`);
    }

    const blob = await res.blob();
    let filename = `converted.${selectedTarget}`;
    const disp = res.headers.get("Content-Disposition");
    if (disp) {
      const match = disp.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i);
      if (match && match[1]) filename = decodeURIComponent(match[1]);
    }

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);

    setStep(3);
    showStatus(`Done! Downloaded ${filename}`, "success");
  } catch (err) {
    showStatus(`Conversion failed: ${err.message}`, "error");
  } finally {
    convertBtn.disabled = false;
    convertBtn.querySelector("span").textContent = "Convert & Download";
  }
}

browseBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  fileInput.click();
});
dropZone.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  if (fileInput.files.length) addFiles(fileInput.files);
  fileInput.value = "";
});

dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("drag-over");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("drag-over");
  if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
});

clearFilesBtn.addEventListener("click", () => {
  selectedFiles = [];
  renderFiles();
  statusBox.classList.add("hidden");
});

qualityInput.addEventListener("input", () => {
  qualityVal.textContent = qualityInput.value;
});

convertBtn.addEventListener("click", handleConvert);

themeToggle.addEventListener("click", () => {
  document.body.classList.toggle("light");
  themeIcon.textContent = document.body.classList.contains("light") ? "🌙" : "☀️";
});

loadFormats();
