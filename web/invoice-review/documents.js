const upload = document.querySelector("#document-upload");
const fileInput = document.querySelector("#tool-file");
const runButton = document.querySelector("#tool-run");
const preview = document.querySelector("#tool-preview");
const emptyPreview = document.querySelector("#tool-empty");
const uploadStatus = document.querySelector("#tool-status");
const resultStatus = document.querySelector("#tool-result-status");
const resultTitle = document.querySelector("#tool-result-heading");
const textResult = document.querySelector("#tool-text-result");
const output = document.querySelector("#tool-text");
const copyStatus = document.querySelector("#tool-copy-status");
const structured = document.querySelector("#tool-structured-result");
const receiptFields = document.querySelector("#tool-receipt-fields");
const transactionEditor = document.querySelector("#tool-transaction-editor");
const transactions = document.querySelector("#tool-transactions");
const confirmResult = document.querySelector("#tool-confirm");
const exportButton = document.querySelector("#tool-download-csv");
const structuredHint = document.querySelector("#tool-structured-hint");
const addTransaction = document.querySelector("#tool-add-transaction");

const receiptColumns = [
  ["merchant_name", "Merchant"], ["date", "Date"], ["currency", "Currency"],
  ["total", "Total paid", true], ["payment_method", "Payment method (optional)"],
];
const transactionColumns = [
  ["date", "Date"], ["description", "Description"], ["debit", "Debit", true],
  ["credit", "Credit", true], ["balance", "Balance", true],
];

const modes = {
  text: { title: "Extracted text", action: "Extract text" },
  receipt: { title: "Receipt fields", action: "Extract receipt" },
  bank_statement: { title: "Transactions", action: "Extract transactions" },
};
const sampleText = "Workshop notice\nRoom 204 will be closed on 18 November.\nPlease use Room 206.";
const sampleReceipt = {
  merchant_name: "Padma Office Supplies", date: "2026-11-18",
  currency: "BDT", total: "850.00", payment_method: "Cash",
};
const sampleTransactions = [
  { date: "2026-11-18", description: "Office supplies", debit: "850.00", balance: "4150.00" },
  { date: "2026-11-19", description: "Customer payment", credit: "1200.00", balance: "5350.00" },
];
const mimeTypes = { pdf: "application/pdf", jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif" };
const decimalPattern = "[0-9]+(?:[.][0-9]+)?";
let mode = "text";
let selected;
let activeRequest;
let previewUrl;

function message(element, text, tone = "") {
  element.hidden = !text;
  element.textContent = text;
  element.dataset.tone = tone;
}

function resetConfirmation() {
  confirmResult.checked = false;
  exportButton.disabled = true;
}

function resetResult() {
  activeRequest?.abort();
  activeRequest = null;
  resultTitle.textContent = modes[mode].title;
  runButton.textContent = modes[mode].action;
  runButton.disabled = !selected;
  textResult.hidden = true;
  structured.hidden = true;
  output.value = "";
  message(copyStatus, "");
  receiptFields.replaceChildren();
  transactions.replaceChildren();
  resetConfirmation();
  message(uploadStatus, "");
  message(resultStatus, "Choose a document or try the sample.");
}

function resetPreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  preview.replaceChildren();
  preview.hidden = true;
  emptyPreview.hidden = false;
}

function showPreview(...elements) {
  preview.replaceChildren(...elements);
  preview.hidden = false;
  emptyPreview.hidden = true;
}

document.querySelector(".document-modes").addEventListener("change", (event) => {
  mode = event.target.value;
  if (!selected) resetPreview();
  resetResult();
});

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  fileInput.value = "";
  selected = undefined;
  resetPreview();
  const extension = file?.name.split(".").pop().toLowerCase();
  const mime = Object.hasOwn(mimeTypes, extension) ? mimeTypes[extension] : undefined;
  if (mime && file.size > 0 && file.size <= 10 * 1024 * 1024) selected = { file, mime };
  resetResult();
  if (!selected) {
    message(uploadStatus, "Choose a supported file between 1 byte and 10 MB.", "error");
    return;
  }
  previewUrl = URL.createObjectURL(file.slice(0, file.size, mime));
  const link = document.createElement("a");
  link.href = previewUrl;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = "Open " + file.name + " in a new tab";
  link.className = "preview-file-name";
  const isPdf = mime === "application/pdf";
  const original = document.createElement(isPdf ? "object" : "img");
  if (isPdf) {
    original.type = mime;
    original.data = previewUrl;
    original.setAttribute("aria-label", "Original PDF");
  } else {
    original.src = previewUrl;
    original.alt = "Original uploaded document";
  }
  showPreview(link, original);
});

function makeInput(column, value, required = false) {
  const [name, , decimal] = column;
  const input = document.createElement("input");
  input.type = "text";
  input.name = name;
  input.value = value ?? "";
  input.required = required;
  if (decimal) {
    input.pattern = (name === "balance" ? "(?:[+]|[\\x2d])?" : "") + decimalPattern;
    input.inputMode = "decimal";
    input.title = "Enter a decimal amount without separators.";
  }
  return input;
}

function appendTransaction(data = {}) {
  const row = transactions.insertRow();
  for (const column of transactionColumns) {
    const [name, label] = column;
    const input = makeInput(column, data[name], name === "date" || name === "description");
    input.setAttribute("aria-label", label);
    row.insertCell().append(input);
  }
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "button secondary";
  remove.textContent = "Remove";
  remove.setAttribute("aria-label", "Remove transaction");
  remove.addEventListener("click", () => {
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    resetConfirmation();
    (next?.querySelector("input") || addTransaction).focus();
  });
  row.insertCell().append(remove);
  return row;
}

function showResult(result, isPdf = false) {
  if (mode === "text") {
    output.value = result.text || "";
    textResult.hidden = !output.value.trim();
    const count = result.total_pages_processed;
    const complete = result.complete === true;
    const uncertain = result.complete === undefined && !Number.isInteger(result.total_pages);
    const incomplete = result.complete === false || (Number.isInteger(result.total_pages) && count < result.total_pages);
    const warning = isPdf && !complete && (incomplete || uncertain);
    const summary = incomplete ? `Read ${count} of ${result.total_pages ?? "an unknown number of"} pages. Check the original for missing pages.`
      : result.message || (textResult.hidden ? "No readable text was found." : "Text is ready to copy or download.");
    const note = warning && !incomplete ? " Check the original for missing pages. The PDF reader accepts up to five pages." : "";
    message(resultStatus, summary + note, warning ? "warn" : "");
    return;
  }

  structured.hidden = false;
  receiptFields.hidden = mode !== "receipt";
  transactionEditor.hidden = mode !== "bank_statement";
  if (mode === "receipt") {
    for (const column of receiptColumns) {
      const [name, label] = column;
      const field = document.createElement("label");
      field.textContent = label;
      field.append(makeInput(column, result.data?.[name], name !== "payment_method"));
      receiptFields.append(field);
    }
    structuredHint.textContent = "Use a decimal point for the total. Payment method is optional.";
    message(resultStatus, "Check and correct the receipt fields before exporting.");
    return;
  }
  const rows = Array.isArray(result.data?.transactions) ? result.data.transactions : [];
  for (const row of rows) appendTransaction(row);
  structuredHint.textContent = "Use positive amounts for debit and credit, and leave unused cells blank. Use a decimal point and omit separators.";
  message(resultStatus, rows.length
    ? "Check every row and its amount against the original. Add missing rows and remove any extras."
    : "No transaction rows were extracted. Add rows from the original to export.", "warn");
}

document.querySelector("#tool-sample").addEventListener("click", () => {
  selected = undefined;
  resetPreview();
  resetResult();
  const paper = document.createElement("pre");
  paper.className = "sample-sheet tool-sample-preview";
  const source = {
    text: sampleText,
    receipt: "Padma Office Supplies\nCash receipt · 18 November 2026\nPrinter paper     BDT 850.00\nTOTAL             BDT 850.00",
    bank_statement: "Sample account statement\nOpening balance: BDT 5,000.00\n2026-11-18   Office supplies       Debit 850.00   Balance 4150.00\n2026-11-19   Customer payment      Credit 1200.00 Balance 5350.00",
  };
  paper.textContent = "SYNTHETIC SAMPLE\n\n" + source[mode];
  showPreview(paper);
  if (mode === "text") showResult({ text: sampleText });
  if (mode === "receipt") showResult({ data: sampleReceipt });
  if (mode === "bank_statement") showResult({ data: { transactions: sampleTransactions } });
});

upload.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selected || activeRequest) return;
  resetResult();
  const request = new AbortController();
  activeRequest = request;
  runButton.disabled = true;
  runButton.textContent = "Extracting…";
  message(uploadStatus, "Processing the document…");
  const { file, mime } = selected;
  const isPdf = mime === "application/pdf";
  const body = new FormData();
  body.append(isPdf ? "pdf" : "image", file.slice(0, file.size, mime), file.name);
  const key = document.querySelector("#tool-api-key").value.trim();
  const endpoint = mode === "text" ? "/v1/extract-text" + (isPdf ? "/pdf" : "") : "/v1/analyze?schema=" + mode;
  try {
    const response = await fetch(endpoint, {
      method: "POST", body, credentials: "same-origin", redirect: "error", signal: request.signal,
      headers: key ? { "X-API-Key": key } : {},
    });
    const result = await response.json().catch(() => null);
    if (activeRequest !== request) return;
    if (!response.ok || result?.success !== true) {
      message(uploadStatus, result?.detail?.error_message || `Extraction failed (HTTP ${response.status}).`, "error");
      return;
    }
    message(uploadStatus, "");
    showResult(result, isPdf);
  } catch {
    if (activeRequest === request) message(uploadStatus, "Could not reach the extraction API.", "error");
  } finally {
    if (activeRequest === request) {
      activeRequest = null;
      runButton.disabled = false;
      runButton.textContent = modes[mode].action;
    }
  }
});

function download(content, type, name) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

document.querySelector("#tool-copy-text").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(output.value);
    message(copyStatus, "Text copied.");
  } catch {
    output.focus();
    output.select();
    message(copyStatus, "Text selected. Use your browser’s copy command.");
  }
});

document.querySelector("#tool-download-text").addEventListener("click", () => {
  download(output.value, "text/plain;charset=utf-8", "extracted-text.txt");
});

addTransaction.addEventListener("click", () => {
  appendTransaction().querySelector("input").focus();
  resetConfirmation();
});
structured.addEventListener("input", (event) => {
  if (event.target !== confirmResult) resetConfirmation();
});
confirmResult.addEventListener("change", () => {
  for (const input of structured.querySelectorAll('input[type="text"]')) {
    input.value = input.value.trim();
  }
  if (mode === "bank_statement") {
    if (!transactions.rows.length) {
      resetConfirmation();
      message(resultStatus, "Add at least one transaction before confirming.", "warn");
      addTransaction.focus();
      return;
    }
    for (const row of transactions.rows) {
      const debit = row.querySelector('[name="debit"]');
      const credit = row.querySelector('[name="credit"]');
      debit.setCustomValidity(debit.value.trim() || credit.value.trim() ? "" : "Enter a debit or credit amount.");
    }
  }
  const valid = !confirmResult.checked || structured.reportValidity();
  confirmResult.checked = confirmResult.checked && valid;
  exportButton.disabled = !confirmResult.checked;
});

function csvCell(value, decimal) {
  const trimmed = value.trim();
  const safe = !decimal && /^[=+\-@＝＋－＠]/u.test(trimmed) ? "'" + trimmed : trimmed;
  return '"' + safe.replaceAll('"', '""') + '"';
}

structured.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!confirmResult.checked || exportButton.disabled) return;
  const isReceipt = mode === "receipt";
  const columns = isReceipt ? receiptColumns : transactionColumns;
  const rows = isReceipt ? [receiptFields] : [...transactions.rows];
  const header = columns.map(([name]) => name).join(",");
  const lines = rows.map((row) => columns.map(([name, , decimal]) => csvCell(row.querySelector(`[name="${name}"]`).value, decimal)).join(","));
  const name = isReceipt ? "receipt.csv" : "bank-statement.csv";
  download("\uFEFF" + [header, ...lines].join("\r\n") + "\r\n", "text/csv;charset=utf-8", name);
});
