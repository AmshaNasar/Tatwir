"use strict";

const O = "/api/v1/organiser";
const ask = (msg) => { const v = prompt(msg); if (v === null) throw new Error("Cancelled"); return v; };

const SECTIONS = [
  ["approvals", "Approvals"], ["festivals", "Festivals"], ["tiers", "Stamp levels"], ["users", "Users"],
  ["internships", "Internships"], ["ambassadors", "Ambassadors"],
  ["reports", "Reports"], ["payments", "Payments"], ["audit", "Audit log"], ["dashboard", "Dashboard"],
];

const AREAS = ["liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other"];

const views = {
  async internships() {
    const [pending, all] = await Promise.all([Rawi.get(`${O}/internships?status=pending`), Rawi.get(`${O}/internships`)]);
    const cols = ["title_en", "business_name_en", "track", "area", "starts_on", "ends_on", "hours_per_week", "seats", "stipend_aed", "supervisor_name"];
    return el("div", {}, el("h2", {}, "Internships waiting for approval"),
      el("p", { class: "muted" }, "Approving opens the internship to students. Choose who funds the stipend: the committee (government), the business, or other. "
        + "Stipends are recorded in Payments when the business completes a placement."),
      table(pending, [...cols, "funding_requested"], (i) => [
        button("Approve", async () => {
          const f = ask("Who funds the stipend? committee, business or other", i.funding_requested);
          await Rawi.post(`${O}/internships/${i.id}/decision`, { decision: "approve", funding_source: f || null }); flash("Approved"); go("internships");
        }),
        button("Reject", async () => { await Rawi.post(`${O}/internships/${i.id}/decision`, { decision: "reject", note: ask("Reason") }); go("internships"); }, "danger")]),
      el("h2", {}, "All internships"), table(all, [...cols, "funding_source", "seats_left", "status"]));
  },

  async ambassadors(area = "") {
    const [current, candidates] = await Promise.all([Rawi.get(`${O}/ambassadors`), Rawi.get(`${O}/ambassadors/candidates${area ? "?area=" + area : ""}`)]);
    return el("div", {}, el("h2", {}, "Youth Ambassadors"),
      el("p", { class: "muted" }, "Ambassadors lead the young people of their area: they endorse students to businesses and mentor interns. "
        + "They appear by first name on the public Youth page."),
      table(current, ["full_name", "area", "citation_en", "appointed_at", "endorsements_given", "gigs_completed", "stories_recorded", "volunteer_hours"], (a) => [
        button("End role", async () => { await Rawi.post(`${O}/ambassadors/${a.id}/end`); go("ambassadors"); }, "danger")]),
      el("h2", {}, "Candidates"),
      form([["area", "Area", "select", ["", ...AREAS]]], "Filter", async (d) => render(await views.ambassadors(d.area || ""))),
      el("p", { class: "muted" }, "Active students ranked by what they've done. You decide."),
      table(candidates, ["full_name", "home_area", "is_minor", "gigs_completed", "stories_recorded", "volunteer_hours", "internships_completed", "rating_avg"], (c) => [
        button("Appoint", async () => {
          const a = ask(`Area (${AREAS.join(", ")})`, c.home_area || "liwa");
          await Rawi.post(`${O}/ambassadors`, { student_id: c.student_id, area: a, citation_en: ask("Why are they being appointed? (shown publicly)") || null });
          flash("Appointed"); go("ambassadors");
        })]));
  },

  async approvals() {
    const out = el("div");
    for (const type of ["business", "student", "event"]) {
      const rows = await Rawi.get(`${O}/approvals?type=${type}`);
      const cols = type === "business" ? ["name_en", "name_ar", "category", "area", "lat", "lng", "email", "status"]
        : type === "student" ? ["full_name", "education_level", "institution_name", "is_minor", "consent_status", "email", "can_approve"]
        : ["title_en", "type", "area", "starts_at", "capacity", "base_price_aed", "status"];
      out.append(el("h2", {}, `Pending ${type}`), table(rows, cols, (r) => {
        const id = type === "event" ? r.id : r.user_id;
        const approve = button("Approve", async () => {
          await Rawi.post(`${O}/approvals/${type}/${id}`, { decision: "approve" }); flash("Approved"); views.approvals().then(render);
        });
        if (type === "student" && !r.can_approve) approve.disabled = true;  // minor without approved consent
        const extra = [];
        if (type === "student" && r.proof_of_enrolment_url) {
          extra.push(button("Enrolment doc", () => Rawi.download(r.proof_of_enrolment_url, "enrolment")));
        }
        return [approve, button("Reject", async () => {
          await Rawi.post(`${O}/approvals/${type}/${id}`, { decision: "reject", note: ask("Reason for rejection") });
          flash("Rejected"); views.approvals().then(render);
        }, "danger"), ...extra];
      }));
    }
    return out;
  },

  async festivals() {
    const rows = await Rawi.get(`${O}/festival-editions`);
    return el("div", {}, el("h2", {}, "Festival editions"),
      table(rows, ["name", "year", "starts_on", "ends_on", "is_current"], (r) => [
        button("Set current", async () => { await Rawi.post(`${O}/festival-editions/${r.id}/set-current`); go("festivals"); }),
        button("Edit dates", async () => {
          await Rawi.patch(`${O}/festival-editions/${r.id}`, { starts_on: ask("Starts on (YYYY-MM-DD)"), ends_on: ask("Ends on (YYYY-MM-DD)") });
          go("festivals");
        }),
        button("Delete", async () => { await Rawi.del(`${O}/festival-editions/${r.id}`); go("festivals"); }, "danger"),
      ]),
      el("h2", {}, "New edition"),
      form([["name", "Name"], ["year", "Year", "number"], ["starts_on", "Starts on", "date"], ["ends_on", "Ends on", "date"],
            ["is_current", "Set as current", "checkbox"]], "Create", async (d) => {
        await Rawi.post(`${O}/festival-editions`, d); go("festivals");
      }));
  },

  async tiers() {
    const rows = await Rawi.get(`${O}/tiers`);
    const move = (i, dir) => async () => {
      const ids = rows.map((r) => r.id); const j = i + dir;
      if (j < 0 || j >= ids.length) return;
      [ids[i], ids[j]] = [ids[j], ids[i]];
      await Rawi.post(`${O}/tiers/reorder`, { ids }); go("tiers");
    };
    return el("div", {}, el("h2", {}, "Stamp levels"),
      table(rows, ["sort_order", "name_en", "name_ar", "min_stamps", "discount_percent", "perks_en"], (r) => {
        const i = rows.indexOf(r);
        return [button("↑", move(i, -1)), button("↓", move(i, 1)),
          button("Edit", async () => {
            await Rawi.patch(`${O}/tiers/${r.id}`, { min_stamps: Number(ask("Min stamps")), discount_percent: Number(ask("Discount %")) });
            go("tiers");
          }),
          button("Delete", async () => { await Rawi.del(`${O}/tiers/${r.id}`); go("tiers"); }, "danger")];
      }),
      el("h2", {}, "New level"),
      form([["name_en", "Name (EN)"], ["name_ar", "Name (AR)"], ["min_stamps", "Min stamps", "number"],
            ["discount_percent", "Discount %", "number"], ["perks_en", "Perks (EN)"], ["perks_ar", "Perks (AR)"]],
        "Create", async (d) => { await Rawi.post(`${O}/tiers`, d); go("tiers"); }));
  },

  async users(params = "") {
    const page = await Rawi.get(`${O}/users?page_size=100${params}`);
    const filter = form([["role", "Role", "select", ["", "business", "student", "organiser"]],
                         ["status", "Status", "select", ["", "pending", "active", "suspended", "rejected"]], ["q", "Search"]],
      "Filter", async (d) => render(await views.users("&" + new URLSearchParams(d).toString())));
    return el("div", {}, el("h2", {}, `Users (${page.total})`), filter,
      table(page.items, ["display_name", "email", "role", "status", "open_reports", "flagged", "status_note"], (r) => [
        r.status === "suspended"
          ? button("Reactivate", async () => { await Rawi.patch(`${O}/users/${r.id}`, { status: "active", reason: ask("Reason") }); go("users"); })
          : button("Suspend", async () => { await Rawi.patch(`${O}/users/${r.id}`, { status: "suspended", reason: ask("Reason") }); go("users"); }, "danger"),
      ]),
      el("h2", {}, "Create organiser"),
      form([["email", "Email", "email"], ["password", "Password (10+)", "password"], ["phone", "Phone"]], "Create",
        async (d) => { await Rawi.post(`${O}/organisers`, d); flash("Organiser created"); go("users"); }),
      el("h2", {}, "Revoke guardian consent"),
      form([["student_id", "Student profile id"], ["reason", "Reason"]], "Revoke", async (d) => {
        await Rawi.post(`${O}/students/${d.student_id}/revoke-consent`, { reason: d.reason }); flash("Consent revoked");
      }));
  },

  async reports() {
    const page = await Rawi.get(`${O}/reports?page_size=100`);
    return el("div", {}, el("h2", {}, "Reports (flagged users first)"),
      table(page.items, ["flagged", "subject_display", "subject_open_reports", "target_type", "reason", "details", "status",
                         "target_snapshot", "resolution_note"], (r) => [
        button("Reviewing", async () => { await Rawi.patch(`${O}/reports/${r.id}`, { status: "reviewing" }); go("reports"); }),
        button("Resolve", async () => { await Rawi.patch(`${O}/reports/${r.id}`, { status: "resolved", note: ask("Resolution note") }); go("reports"); }),
        button("Dismiss", async () => { await Rawi.patch(`${O}/reports/${r.id}`, { status: "dismissed", note: ask("Note") }); go("reports"); }, "secondary"),
      ]));
  },

  async payments(params = "") {
    const page = await Rawi.get(`${O}/earnings?page_size=100${params}`);
    const selected = new Set();
    const filter = form([["status", "Status", "select", ["", "owed", "paid", "void"]], ["type", "Type", "select", ["", "gig_fee", "commission", "stipend"]],
                         ["funding_source", "Funding", "select", ["", "committee", "business", "other"]], ["student_id", "Student id"]],
      "Filter", async (d) => render(await views.payments("&" + new URLSearchParams(d).toString())));
    const t = table(page.items, ["student_name", "type", "amount_aed", "status", "funding_source", "paid_at", "note", "created_at"], (r) => {
      if (r.status !== "owed") return [];
      const cb = el("input", { type: "checkbox", onchange: (e) => e.target.checked ? selected.add(r.id) : selected.delete(r.id) });
      return [cb];
    });
    return el("div", {}, el("h2", {}, "Student payments record"), filter,
      el("p", {}, `Totals: owed ${page.totals_aed.owed} · paid ${page.totals_aed.paid} · void ${page.totals_aed.void} AED`), t,
      form([["funding_source", "Funding source", "select", ["committee", "business", "other"]], ["note", "Note"]], "Mark selected as paid",
        async (d) => {
          await Rawi.post(`${O}/earnings/mark-paid`, { ids: [...selected], ...d }); flash("Marked paid"); go("payments");
        }));
  },

  async audit() {
    const page = await Rawi.get(`${O}/audit-log?page_size=100`);
    return el("div", {}, el("h2", {}, "Audit log"), table(page.items, ["at", "action", "target_type", "target_id", "actor_user_id", "data"]));
  },

  async dashboard(query = "") {
    const editions = await Rawi.get(`${O}/festival-editions`);
    const out = el("div", {}, el("h2", {}, "Impact dashboard"),
      form([["edition_id", "Edition", "select", ["", ...editions.map((e) => e.id)]], ["from", "From", "date"], ["to", "To", "date"]],
        "Apply", async (d) => render(await views.dashboard("?" + new URLSearchParams(d).toString()))),
      el("p", { class: "muted" }, editions.map((e) => `${e.id} = ${e.name} ${e.year}${e.is_current ? " (current)" : ""}`).join(" · ")));
    for (const section of ["overview", "festival", "returns", "orders", "youth", "heritage", "loop"]) {
      const data = await Rawi.get(`${O}/dashboard/${section}${query}`);
      const sep = query ? "&" : "?";
      out.append(el("h2", {}, section, " ", button("CSV", () => Rawi.download(`${O}/dashboard/${section}${query}${sep}format=csv`, `${section}.csv`))));
      const scalars = Object.entries(data).filter(([, v]) => !Array.isArray(v)).map(([k, v]) => ({ metric: k, value: fmt(v) }));
      out.append(table(scalars));
      for (const [k, v] of Object.entries(data)) if (Array.isArray(v)) out.append(el("h3", {}, k), table(v));
    }
    return out;
  },
};

function render(node) { show("main", node); }
const go = safe(async (key) => render(await views[key]()));

(async () => {
  if (!(await Rawi.boot("organiser"))) return;
  show("nav", nav(SECTIONS, go));
  go("approvals");
})();
