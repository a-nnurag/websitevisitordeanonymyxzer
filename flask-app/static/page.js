// Small helpers for every page: times in the reader's own time zone, and Copy buttons.
for (const t of document.querySelectorAll("time[datetime]")) {
  const d = new Date(t.dateTime);
  if (isNaN(d)) continue;
  const day = document.createElement("small");
  t.textContent = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
  day.textContent = d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  t.title = t.dateTime.replace("T", " ").replace("Z", " UTC");
  t.append(day);
}
for (const button of document.querySelectorAll("[data-copy]")) {
  button.onclick = async () => {
    try { await navigator.clipboard.writeText(button.parentElement.querySelector("pre").textContent); button.textContent = "Copied"; }
    catch { button.textContent = "Select and copy it"; }  // no permission, or plain http
    setTimeout(() => { button.textContent = "Copy"; }, 2000);
  };
}
