const MAX_UPLOAD_BYTES = 4 * 1024 * 1024;

function clearResults() {
  document.getElementById("ticketTable").replaceChildren();
  document.getElementById("totalCount").textContent = "0";
  document.getElementById("highCount").textContent = "0";
  document.getElementById("skippedCount").textContent = "0";
}

function showError(message) {
  const statusMsg = document.getElementById("statusMsg");
  statusMsg.textContent = message;
  statusMsg.classList.add("status-error");
}

function analyzeTickets() {
  const fileInput = document.getElementById("csvFile");
  const statusMsg = document.getElementById("statusMsg");
  const file = fileInput.files[0];

  clearResults();
  statusMsg.classList.remove("status-error");

  if (!file) {
    showError("Please choose a CSV, Excel, or JSON file first.");
    return;
  }

  if (file.size > MAX_UPLOAD_BYTES) {
    showError("File is larger than 4 MB.");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);
  statusMsg.textContent = "Analyzing...";

  fetch("/analyze", { method: "POST", body: formData })
    .then(async (res) => {
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        showError(data && data.error ? data.error : "Something went wrong.");
        return;
      }

      renderTable(data.tickets || []);
      document.getElementById("totalCount").textContent = data.total_tickets;
      document.getElementById("highCount").textContent = data.high_priority_count;
      document.getElementById("skippedCount").textContent = data.skipped ?? 0;

      const skipped = data.skipped ?? 0;
      if (skipped === 1) {
        statusMsg.textContent = "Done. Skipped 1 empty row.";
      } else if (skipped > 1) {
        statusMsg.textContent = `Done. Skipped ${skipped} empty rows.`;
      } else {
        statusMsg.textContent = "Done.";
      }
    })
    .catch((err) => {
      showError("Something went wrong.");
      console.error(err);
    });
}

function renderTable(tickets) {
  const tbody = document.getElementById("ticketTable");
  tbody.replaceChildren();

  tickets.forEach((ticket) => {
    const row = document.createElement("tr");
    const route = ticket.route_to ?? ticket["Route To"] ?? "";
    [ticket.id, ticket.text, ticket.category, ticket.priority, route].forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = value ?? "";
      row.appendChild(cell);
    });
    tbody.appendChild(row);
  });
}

document.getElementById("csvFile").addEventListener("change", function () {
  const label = document.getElementById("fileLabel");
  label.textContent = this.files.length
    ? this.files[0].name
    : "Choose file (CSV, Excel, or JSON)";
});
