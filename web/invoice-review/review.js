const columns = ["vendor_name", "invoice_number", "invoice_date", "currency", "total"];
const uploadForm = document.querySelector("#upload-form");
const fileInput = document.querySelector("#document-file");
const extractButton = document.querySelector("#extract-button");
const filePreview = document.querySelector("#file-preview");
const sampleSheet = document.querySelector("#sample-sheet");
const sampleMark = document.querySelector("#sample-mark");
const documentEmpty = document.querySelector("#document-empty");
const uploadStatus = document.querySelector("#upload-status");
const selectionStatus = document.querySelector("#file-selection-status");
const reviewQueue = document.querySelector("#review-queue");
const queueList = document.querySelector("#queue-list");
const queueCount = document.querySelector("#queue-count");
const duplicateWarning = document.querySelector("#duplicate-warning");
const downloadBatch = document.querySelector("#download-batch");
const batchStatus = document.querySelector("#batch-status");
const reviewJump = document.querySelector("#review-jump");
const workflowSteps = [...document.querySelectorAll("#workflow [data-step]")];
const reviewForm = document.querySelector("#review-form");
const editableFields = document.querySelector("#editable-fields");
const reviewStatus = document.querySelector("#review-status");
const emptyReviewMessage = reviewStatus.textContent.trim();
const evidenceSummary = document.querySelector("#evidence-summary");
const sourceDetails = document.querySelector("#source-details");
const sourceHeading = document.querySelector("#source-heading");
const sourceSnippet = document.querySelector("#source-snippet");
const confirm = document.querySelector("#confirm");
const downloadButton = document.querySelector("#download-button");
const fields = columns.map((column) => reviewForm.elements.namedItem(column));
const totalInput = reviewForm.elements.namedItem("total");

const mimeByExtension = {
  pdf: "application/pdf",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  gif: "image/gif",
};
const decimal = /^-?\d+(?:\.\d+)?$/;
const invoices = [];
let selectedFile = null;
let previewUrl = null;
let activeRequest = null;
let sourceTrigger = null;
let highlightedSample = null;

function readFields() {
  return Object.fromEntries(fields.map((input) => [input.name, input.value]));
}

function findDuplicates(entries) {
  const groups = new Map();
  for (const entry of entries) {
    if (!entry.draft) {
      continue;
    }
    const [vendor, number] = [entry.draft.vendor_name, entry.draft.invoice_number]
      .map((value) => value.normalize("NFC").trim().replace(/\s+/g, " ").toLowerCase());
    if (vendor && number) {
      const key = JSON.stringify([vendor, number]);
      if (!groups.has(key)) {
        groups.set(key, []);
      }
      groups.get(key).push(entry);
    }
  }
  return new Set([...groups.values()].filter((group) => group.length > 1).flat());
}

function renderQueue(focusEntry) {
  reviewQueue.hidden = invoices.length === 0;
  const reviewed = invoices.filter((entry) => entry.confirmed).length;
  setMessage(queueCount, `${reviewed} of ${invoices.length} reviewed`);
  downloadBatch.disabled = reviewed === 0;
  batchStatus.hidden = true;
  const duplicates = findDuplicates(invoices);
  duplicateWarning.hidden = duplicates.size === 0;
  setMessage(duplicateWarning, duplicates.size
    ? "Possible duplicates share the same vendor and invoice number. Check the marked invoices."
    : "");

  const list = document.createDocumentFragment();
  let focusTarget;
  for (const entry of invoices) {
    const row = document.createElement("li");
    const open = document.createElement("button");
    open.type = "button";
    open.className = "queue-item";
    if (entry === selectedFile) {
      open.setAttribute("aria-current", "true");
    }
    const name = document.createElement("strong");
    name.textContent = entry.file.name;
    const state = document.createElement("span");
    state.textContent = entry.confirmed ? "Reviewed"
      : entry.draft ? "Needs review"
      : entry.error ? "Extraction failed"
      : entry === selectedFile && activeRequest ? "Extracting…" : "Ready to extract";
    open.append(name, state);
    if (duplicates.has(entry)) {
      const badge = document.createElement("span");
      badge.className = "duplicate-label";
      badge.textContent = "Possible duplicate";
      open.append(badge);
    }
    open.addEventListener("click", () => {
      if (entry !== selectedFile) {
        openInvoice(entry, true);
      }
    });

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "queue-remove";
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", "Remove " + entry.file.name);
    remove.addEventListener("click", () => {
      const index = invoices.indexOf(entry);
      invoices.splice(index, 1);
      const nextEntry = invoices[index] || invoices[index - 1];
      if (entry === selectedFile) {
        openInvoice(nextEntry, true);
      } else {
        renderQueue(nextEntry);
      }
      if (!nextEntry) {
        fileInput.focus();
      }
    });
    row.append(open, remove);
    list.append(row);
    if (entry === focusEntry) {
      focusTarget = open;
    }
  }
  queueList.replaceChildren(list);
  focusTarget?.focus();
}

function closeSource() {
  sourceDetails.hidden = true;
  sourceHeading.textContent = "";
  sourceSnippet.textContent = "";
  highlightedSample?.classList.remove("sample-highlight");
  highlightedSample = null;
  sourceTrigger = null;
}

document.querySelector("#source-back").addEventListener("click", () => {
  const trigger = sourceTrigger;
  closeSource();
  trigger?.focus();
});

function showSource(button, label, evidence, sample) {
  closeSource();
  sourceTrigger = button;
  sourceHeading.textContent = label + " · " + (sample ? "Sample invoice" : "OCR match for extracted value");
  sourceSnippet.textContent = evidence.snippet;

  if (sample) {
    sample.classList.add("sample-highlight");
    highlightedSample = sample;
  } else if (selectedFile?.mime === "application/pdf" && Number.isSafeInteger(evidence.page) && evidence.page > 0) {
    const pageUrl = previewUrl + "#page=" + evidence.page;
    const preview = filePreview.querySelector("object");
    const originalLink = filePreview.querySelector("a");
    preview.data = pageUrl;
    originalLink.href = pageUrl;
    originalLink.textContent = `Open page ${evidence.page} in a new tab`;
    sourceHeading.textContent += ` · Page ${evidence.page}`;
  }

  sourceDetails.hidden = false;
  sourceDetails.focus();
}

function addFieldSource(input, evidence, sample) {
  if (!evidence?.snippet && !input.value.trim()) {
    return;
  }

  const actions = document.createElement("div");
  actions.className = "field-source";
  const note = document.createElement("span");
  note.className = "field-source-note";
  if (evidence?.snippet) {
    const label = input.labels[0].textContent.trim();
    const button = document.createElement("button");
    button.type = "button";
    button.className = "field-source-button";
    button.textContent = "Show source";
    button.setAttribute("aria-label", "Show source for " + label);
    button.setAttribute("aria-controls", "source-details");
    button.addEventListener("click", () => showSource(button, label, evidence, sample));
    actions.append(button);
    note.hidden = true;
    note.textContent = "Edited value";
    actions.dataset.extractedValue = input.value;
  } else {
    note.textContent = "No OCR match found";
  }
  actions.append(note);
  input.after(actions);
}

function setMessage(element, message, tone = "") {
  if (element.textContent !== message) {
    element.textContent = message;
  }
  element.dataset.tone = tone;
}

function setUploadStatus(message = "", tone = "") {
  uploadStatus.hidden = message === "";
  setMessage(uploadStatus, message, tone);
}

function setStep(activeStep) {
  const activeIndex = workflowSteps.findIndex((step) => step.dataset.step === activeStep);
  workflowSteps.forEach((step, index) => {
    if (index === activeIndex) {
      step.setAttribute("aria-current", "step");
    } else {
      step.removeAttribute("aria-current");
    }
    if (index < activeIndex) {
      step.dataset.complete = "true";
    } else {
      delete step.dataset.complete;
    }
  });
}

function markMissing(input, isMissing) {
  const markerId = input.name + "-missing";
  document.getElementById(markerId).hidden = !isMissing;
  const descriptions = [];
  if (isMissing) {
    descriptions.push(markerId);
  }
  if (input === totalInput) {
    descriptions.push("total-hint");
  }
  if (descriptions.length) {
    input.setAttribute("aria-describedby", descriptions.join(" "));
  } else {
    input.removeAttribute("aria-describedby");
  }
}

function clearReview() {
  editableFields.disabled = true;
  closeSource();
  evidenceSummary.hidden = true;
  evidenceSummary.textContent = "";
  editableFields.querySelectorAll(".field-source").forEach((actions) => actions.remove());
  fields.forEach((input) => {
    input.value = "";
    input.removeAttribute("aria-invalid");
    markMissing(input, false);
  });
  confirm.checked = false;
  confirm.disabled = true;
  downloadButton.disabled = true;
  reviewJump.hidden = true;
  setStep("document");
  setMessage(reviewStatus, emptyReviewMessage);
}

function checkFields() {
  let missing = 0;
  fields.forEach((input) => {
    const isMissing = input.value.trim() === "";
    markMissing(input, isMissing);
    if (isMissing) {
      missing += 1;
      input.setAttribute("aria-invalid", "true");
    } else {
      input.removeAttribute("aria-invalid");
    }
  });

  const invalidTotal = totalInput.value.trim() !== "" && !decimal.test(totalInput.value.trim());
  if (invalidTotal) {
    totalInput.setAttribute("aria-invalid", "true");
  }
  confirm.disabled = missing > 0 || invalidTotal;
  downloadButton.disabled = confirm.disabled || !confirm.checked;
  setStep(downloadButton.disabled ? "review" : "export");

  if (missing > 0) {
    setMessage(reviewStatus, missing === 1 ? "Fill in the missing field." : `Fill in the ${missing} missing fields.`, "warn");
  } else if (invalidTotal) {
    setMessage(reviewStatus, "Enter the total as a decimal, for example 8640.00.", "warn");
  } else if (confirm.checked) {
    setMessage(reviewStatus, "Ready to download the CSV.");
  } else {
    setMessage(reviewStatus, "Check the values against the source and confirm before downloading.");
  }
}

function showFields(data, evidence = {}, showSample = false) {
  setUploadStatus();
  reviewJump.hidden = false;
  editableFields.disabled = false;
  let extractedCount = 0;
  let matchCount = 0;
  fields.forEach((input) => {
    const value = data[input.name];
    input.value = typeof value === "string" || typeof value === "number" ? String(value) : "";
    const sample = showSample ? sampleSheet.querySelector(`[data-sample-field="${input.name}"]`) : null;
    const match = sample ? { snippet: sample.textContent } : evidence?.[input.name];
    addFieldSource(input, match, sample);
    const actions = input.nextElementSibling;
    if (selectedFile?.extracted && actions?.matches(".field-source[data-extracted-value]")) {
      const original = String(selectedFile.extracted[input.name] ?? "");
      actions.dataset.extractedValue = original;
      actions.querySelector(".field-source-note").hidden = input.value === original;
    }
    if (input.value.trim()) {
      extractedCount += 1;
      matchCount += match?.snippet ? 1 : 0;
    }
  });
  evidenceSummary.hidden = !showSample && extractedCount === 0;
  evidenceSummary.textContent = showSample
    ? "Use Show source to find each field on the sample."
    : `OCR matches for ${matchCount} of ${extractedCount} extracted fields.`;
  confirm.checked = selectedFile?.confirmed === true;
  checkFields();
}

function clearDocument() {
  activeRequest?.abort();
  activeRequest = null;
  extractButton.textContent = "Extract fields";
  extractButton.disabled = true;
  selectedFile = null;

  filePreview.replaceChildren();
  filePreview.hidden = true;
  if (previewUrl !== null) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  sampleSheet.hidden = true;
  sampleMark.hidden = true;
  documentEmpty.hidden = false;
  setUploadStatus();
  clearReview();
}

function previewFile(file, mime) {
  previewUrl = URL.createObjectURL(file.slice(0, file.size, mime));
  const isPdf = mime === "application/pdf";
  const title = document.createElement("p");
  title.className = "preview-file-name";
  title.textContent = file.name;
  const preview = document.createElement(isPdf ? "object" : "img");
  if (isPdf) {
    preview.type = mime;
    preview.data = previewUrl;
    preview.setAttribute("aria-label", "Original PDF invoice");
  } else {
    preview.src = previewUrl;
    preview.alt = "Original invoice image";
  }
  const link = document.createElement("a");
  link.href = previewUrl;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = "Open original in a new tab";
  filePreview.replaceChildren(title, link, preview);
  filePreview.hidden = false;
  documentEmpty.hidden = true;
}

function openInvoice(entry, moveFocus = false) {
  clearDocument();
  if (entry) {
    selectedFile = entry;
    previewFile(entry.file, entry.mime);
    extractButton.disabled = entry.draft !== undefined;
    if (entry.draft) {
      showFields(entry.draft, entry.evidence);
    } else {
      setUploadStatus(entry.error || "File ready. Select Extract fields.", entry.error ? "error" : "");
    }
  }
  renderQueue(moveFocus ? entry : undefined);
}

fileInput.addEventListener("change", () => {
  let firstAdded;
  let skipped = 0;
  for (const file of fileInput.files) {
    const extension = file.name.split(".").pop().toLowerCase();
    const mime = Object.hasOwn(mimeByExtension, extension) ? mimeByExtension[extension] : null;
    if (!mime || file.size === 0 || file.size > 10 * 1024 * 1024) {
      skipped += 1;
      continue;
    }
    const entry = { file, mime, confirmed: false };
    invoices.push(entry);
    firstAdded ??= entry;
  }
  fileInput.value = "";
  selectionStatus.hidden = skipped === 0;
  setMessage(selectionStatus, skipped ? `${skipped} file(s) skipped. Choose a supported format between 1 byte and 10 MB.` : "", "error");
  if (firstAdded) {
    openInvoice(firstAdded);
  }
});

document.querySelector("#sample-button").addEventListener("click", () => {
  fileInput.value = "";
  clearDocument();
  selectionStatus.hidden = true;
  renderQueue();
  documentEmpty.hidden = true;
  sampleSheet.hidden = false;
  sampleMark.hidden = false;
  showFields({
    vendor_name: "পদ্মা অফিস সাপ্লাই",
    invoice_number: "POS-1042",
    invoice_date: "",
    currency: "BDT",
    total: "8640.00",
  }, {}, true);
});

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedFile || selectedFile.draft || activeRequest) {
    return;
  }

  const entry = selectedFile;
  const { file, mime } = entry;
  const controller = new AbortController();
  activeRequest = controller;
  entry.error = "";
  clearReview();
  extractButton.disabled = true;
  extractButton.textContent = "Extracting…";
  setUploadStatus("Extracting invoice fields. This may take a moment.");
  renderQueue();

  const formData = new FormData();
  formData.append(mime === "application/pdf" ? "pdf" : "image", file.slice(0, file.size, mime), file.name);
  const key = document.querySelector("#api-key").value.trim();

  try {
    const response = await fetch("/v1/analyze?schema=invoice", {
      method: "POST",
      body: formData,
      headers: key ? { "X-API-Key": key } : {},
      credentials: "same-origin",
      redirect: "error",
      signal: controller.signal,
    });
    const result = await response.json().catch(() => null);
    if (activeRequest !== controller) {
      return;
    }
    if (!response.ok || result?.success !== true || !result.data) {
      entry.error = result?.detail?.error_message || `Extraction failed (HTTP ${response.status}).`;
      setUploadStatus(entry.error, "error");
      return;
    }
    entry.extracted = result.data;
    entry.draft = result.data;
    entry.evidence = result.field_evidence;
    showFields(entry.draft, entry.evidence);
  } catch {
    if (activeRequest === controller) {
      entry.error = "Could not reach the analysis API. Check the connection and try again.";
      setUploadStatus(entry.error, "error");
    }
  } finally {
    if (activeRequest === controller) {
      activeRequest = null;
      extractButton.disabled = entry.draft !== undefined;
      extractButton.textContent = "Extract fields";
      renderQueue();
    }
  }
});

editableFields.addEventListener("input", (event) => {
  const input = event.target;
  const actions = input.nextElementSibling;
  if (actions?.matches(".field-source[data-extracted-value]")) {
    actions.querySelector(".field-source-note").hidden = input.value === actions.dataset.extractedValue;
  }
  confirm.checked = false;
  checkFields();
  if (selectedFile) {
    const wasConfirmed = selectedFile.confirmed;
    selectedFile.draft = readFields();
    selectedFile.confirmed = false;
    if (wasConfirmed || input.name === "vendor_name" || input.name === "invoice_number") {
      renderQueue();
    }
  }
});
confirm.addEventListener("change", () => {
  checkFields();
  if (selectedFile) {
    selectedFile.draft = readFields();
    selectedFile.confirmed = !downloadButton.disabled;
    renderQueue();
  }
});

function csvCell(value, isDecimal) {
  const trimmed = value.trim();
  // Preserve strictly validated numerical totals. Guard text cells that spreadsheet apps might evaluate.
  const safe = !isDecimal && /^[\s\uFEFF]*[=+\-@＝＋－＠]/u.test(trimmed) ? "'" + trimmed : trimmed;
  return '"' + safe.replaceAll('"', '""') + '"';
}

function downloadCsv(rows, filename) {
  const values = rows.map((row) => columns.map((name) => csvCell(row[name], name === "total")).join(","));
  const csv = "\uFEFF" + [columns.join(","), ...values].join("\r\n") + "\r\n";
  const downloadUrl = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = downloadUrl;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
}

reviewForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (editableFields.disabled || !confirm.checked) {
    return;
  }
  checkFields();
  if (downloadButton.disabled) {
    return;
  }
  if (findDuplicates(invoices).has(selectedFile)
      && !window.confirm("This invoice matches another invoice in the queue. Download it anyway?")) {
    return;
  }
  downloadCsv([readFields()], "invoice.csv");
  setMessage(reviewStatus, "CSV downloaded.");
});

downloadBatch.addEventListener("click", () => {
  const reviewed = invoices.filter((entry) => entry.confirmed);
  if (reviewed.length === 0) {
    return;
  }
  if (findDuplicates(reviewed).size
      && !window.confirm("Some reviewed invoices share the same vendor and invoice number. Download them anyway?")) {
    return;
  }
  const rows = reviewed.map((entry) => entry.draft);
  downloadCsv(rows, "invoices.csv");
  batchStatus.hidden = false;
  setMessage(batchStatus, `Downloaded ${rows.length} reviewed invoice${rows.length === 1 ? "" : "s"}.`);
});
