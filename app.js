const byId = (id) => document.getElementById(id);
const pdfInput = byId("pdf");
const demo = byId("demo");
const question = byId("question");
const submit = byId("submit");
const status = byId("status");
const result = byId("result");
const examples = byId("examples");
const dialog = byId("preview");
let activeDocument;
let busy = false;

async function post(path, body, type) {
  const headers = {"X-ScanSift": "1"};
  if (type) headers["Content-Type"] = type;
  const response = await fetch(path, {method: "POST", headers, body});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function setBusy(value) {
  busy = value;
  pdfInput.disabled = value;
  demo.disabled = value;
  byId("mode").disabled = value;
  question.disabled = value || !activeDocument;
  submit.disabled = question.disabled;
  for (const example of examples.children) example.disabled = value;
}

function makeButton(label, className, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.addEventListener("click", action);
  return button;
}

function openPage(page) {
  const image = byId("page-image");
  byId("preview-title").textContent = `Page ${page}`;
  byId("preview-error").hidden = true;
  image.hidden = false;
  image.alt = `Scan of page ${page}`;
  image.src = `/api/pages/${activeDocument.id}/${page}`;
  dialog.showModal();
}

byId("page-image").addEventListener("error", (event) => {
  event.currentTarget.hidden = true;
  byId("preview-error").hidden = false;
});

function showDocument(documentInfo) {
  activeDocument = documentInfo;
  byId("document-name").textContent = documentInfo.name;
  byId("document-stats").textContent = `${documentInfo.pages.length} pages · ${documentInfo.passages} passages`;
  byId("pages").replaceChildren(...documentInfo.pages.map((mode, index) => {
    const item = document.createElement("li");
    const button = makeButton(`Page ${index + 1}`, "page-link", () => openPage(index + 1));
    const label = document.createElement("span");
    label.textContent = mode;
    item.append(button, label);
    return item;
  }));
  examples.replaceChildren(...documentInfo.examples.map((example) =>
    makeButton(example, "example", () => {
      question.value = example;
      byId("question-form").requestSubmit();
    })
  ));
  byId("document-summary").hidden = false;
  question.value = "";
  result.hidden = true;
  status.textContent = "Document ready.";
}

async function loadDocument(file) {
  setBusy(true);
  status.textContent = "Reading pages and building the search index…";
  try {
    if (file && file.size > 15 * 1024 * 1024) throw new Error("Choose a PDF under 15 MB.");
    const documentInfo = file
      ? await post("/api/documents", file, "application/pdf")
      : await post("/api/demo");
    if (file) documentInfo.name = file.name;
    showDocument(documentInfo);
  } catch (error) {
    status.textContent = error.message;
  } finally {
    pdfInput.value = "";
    setBusy(false);
  }
}

demo.addEventListener("click", () => loadDocument());
pdfInput.addEventListener("change", () => {
  if (pdfInput.files.length) loadDocument(pdfInput.files[0]);
});

byId("question-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !activeDocument) return;
  setBusy(true);
  result.hidden = true;
  status.textContent = "Searching the document…";
  try {
    const payload = {document: activeDocument.id, question: question.value, mode: byId("mode").value};
    const data = await post("/api/ask", JSON.stringify(payload), "application/json");
    byId("answer-title").textContent = data.found ? "Answer excerpt" : "No matching evidence";
    byId("answer").textContent = data.answer;
    byId("evidence").hidden = !data.found;
    byId("sources").replaceChildren(...data.sources.map((source) => {
      const snippet = document.createElement("blockquote");
      const quote = document.createElement("p");
      quote.textContent = source.text;
      snippet.append(makeButton(`Page ${source.page}`, "citation", () => openPage(source.page)), quote);
      return snippet;
    }));
    status.textContent = data.found ? "Source passages found." : "Search complete.";
    result.hidden = false;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    setBusy(false);
  }
});
