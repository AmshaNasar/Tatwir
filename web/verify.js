"use strict";

// Works as /verify/{code} or /verify.html?code={code}
const code = new URLSearchParams(location.search).get("code") || location.pathname.split("/").filter(Boolean)[1] || "";

safe(async () => {
  let v;
  try { v = await Rawi.get(`/api/v1/public/verify/${encodeURIComponent(code)}`); } catch (e) {
    show("main", el("h1", {}, "Certificate verification"), el("p", {}, "No certificate matches this code.")); return;
  }
  if (v.kind === "internship") {
    const i = v.internship;
    show("main",
      el("h1", {}, "Internship verified ✓"),
      el("p", {}, `${v.full_name} completed the internship “${i.title_en || i.title_ar}” with ${i.host_name_en || i.host_name_ar}, `
        + `${v.total_hours} verified hours (${i.track}, ${i.area}).`),
      el("p", {}, `${i.starts_on} to ${i.ends_on} · supervised by ${i.supervisor_name}`),
      i.completion_note ? el("p", {}, `“${i.completion_note}”`) : null,
      el("p", { class: "muted" }, `Code ${v.verification_code} · issued ${new Date(v.issued_at).toLocaleDateString()}`));
    return;
  }
  show("main",
    el("h1", {}, "Certificate verified ✓"),
    el("p", {}, `${v.full_name} completed ${v.total_hours} verified volunteering hours.`),
    el("p", { class: "muted" }, `Code ${v.verification_code} · issued ${new Date(v.issued_at).toLocaleDateString()}`),
    table(v.events, ["date", "title_en", "title_ar", "host_name_en", "hours"]));
})();
