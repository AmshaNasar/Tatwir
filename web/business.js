"use strict";

const B = "/api/v1/business";
const ask = (msg, def) => { const v = prompt(msg, def || ""); if (v === null) throw new Error("Cancelled"); return v; };
let ME = null;

const SECTIONS = [
  ["profile", "Profile"], ["products", "Products"], ["orders", "Orders"], ["stall", "Stall & QR"], ["gigs", "Gigs"],
  ["students", "Students"], ["collabs", "Collaborations"], ["internships", "Internships"], ["events", "Events"], ["results", "Results"],
  ["earnings", "Payments"], ["messages", "Messages"], ["notifications", "Notifications"],
];

const views = {
  async profile() {
    const p = await Rawi.get(`${B}/profile`);
    const fields = [
      ["name_en", "Name (EN)"], ["name_ar", "Name (AR)"],
      ["category", "Category", "select", ["farm", "date_grower", "food", "crafts", "family_business", "tour_guide", "experience", "other"]],
      ["area", "Area", "select", ["", "liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other"]],
      ["story_en", "Story (EN)", "textarea"], ["story_ar", "Story (AR)", "textarea"], ["address_text", "Address"],
      ["lat", "Latitude", "number"], ["lng", "Longitude", "number"],
      ["opening_hours", 'Opening hours JSON or "by_appointment"', "textarea"], ["welcomes_visitors", "Welcomes visitors", "checkbox"],
      ["whatsapp_number", "WhatsApp"], ["instagram_url", "Instagram URL"], ["tiktok_url", "TikTok URL"], ["snapchat_url", "Snapchat URL"],
      ["logo_url", "Logo URL (upload below)"], ["cover_url", "Cover URL (upload below)"],
    ];
    const f = form(fields, "Save profile", async (d) => {
      if (d.opening_hours) d.opening_hours = d.opening_hours.trim() === "by_appointment" ? "by_appointment" : JSON.parse(d.opening_hours);
      await Rawi.put(`${B}/profile`, d); flash("Saved"); go("profile");
    });
    for (const [name, , type] of fields) {
      const v = p[name];
      if (type === "checkbox") f.elements[name].checked = !!v;
      else if (v !== null && v !== undefined) f.elements[name].value = typeof v === "object" ? JSON.stringify(v) : v;
    }
    const file = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
    return el("div", {}, el("h2", {}, `Profile (${p.status})`), f,
      el("div", { class: "card" }, "Upload an image: ", file, button("Upload", async () => {
        const up = await Rawi.upload("image", file.files[0]); flash("Uploaded: " + up.url + " (paste into logo/cover URL)");
      })),
      el("p", { class: "muted" }, "Public page: ", el("a", { href: `/b/${p.id}` }, `/b/${p.id}`)));
  },

  async products() {
    const rows = await Rawi.get(`${B}/products`);
    const move = (i, dir) => async () => {
      const ids = rows.map((r) => r.id); const j = i + dir; if (j < 0 || j >= ids.length) return;
      [ids[i], ids[j]] = [ids[j], ids[i]]; await Rawi.post(`${B}/products/reorder`, { ids }); go("products");
    };
    return el("div", {}, el("h2", {}, "Products"),
      table(rows, ["name_en", "name_ar", "price_aed", "unit", "is_available"], (r) => [
        button("↑", move(rows.indexOf(r), -1)), button("↓", move(rows.indexOf(r), 1)),
        button(r.is_available ? "Mark unavailable" : "Mark available", async () => {
          await Rawi.patch(`${B}/products/${r.id}`, { is_available: !r.is_available }); go("products"); }),
        button("Price", async () => { await Rawi.patch(`${B}/products/${r.id}`, { price_aed: Number(ask("New price", r.price_aed)) }); go("products"); }),
        button("Delete", async () => { await Rawi.del(`${B}/products/${r.id}`); go("products"); }, "danger"),
      ]),
      el("h2", {}, "New product"),
      form([["name_en", "Name (EN)"], ["name_ar", "Name (AR)"], ["price_aed", "Price AED", "number"], ["unit", "Unit"],
            ["description_en", "Description (EN)", "textarea"], ["image_url", "Image URL (/uploads/...)"]],
        "Create", async (d) => { await Rawi.post(`${B}/products`, d); go("products"); }));
  },

  async orders() {
    const page = await Rawi.get(`${B}/orders?page_size=100`);
    const act = (r, status) => button(status, async () => { await Rawi.patch(`${B}/orders/${r.id}`, { status }); go("orders"); });
    return el("div", {}, el("h2", {}, "Orders"),
      table(page.items, ["reference", "created_at", "customer_name", "customer_phone", "total_aed", "channel", "status", "creator_code_id"], (r) =>
        r.status === "pending" ? [act(r, "confirmed"), act(r, "cancelled")]
          : r.status === "confirmed" ? [act(r, "fulfilled"), act(r, "cancelled")] : []));
  },

  async stall() {
    const stalls = await Rawi.get(`${B}/stalls`);
    return el("div", {}, el("h2", {}, "Festival stall"),
      table(stalls, ["stall_label", "festival_edition_id", "is_active", "created_at"], (s) => [
        s.is_active ? button("Show QR full screen", () => showQr(s)) : null]),
      el("h2", {}, "Register for the current festival"),
      form([["stall_label", "Stall label (e.g. A-12)"]], "Register stall", async (d) => {
        await Rawi.post(`${B}/stalls`, d); go("stall"); }));
  },

  async gigs() {
    const gigs = await Rawi.get(`${B}/gigs`);
    const out = el("div", {}, el("h2", {}, "Gigs"));
    out.append(table(gigs, ["title_en", "status", "fee_aed", "commission_percent", "skills_needed", "deadline", "requires_story_session"], (g) => [
      g.status === "draft" ? button("Open", async () => { await Rawi.post(`${B}/gigs/${g.id}/open`); go("gigs"); }) : null,
      ["draft", "open", "filled"].includes(g.status) ? button("Cancel", async () => { await Rawi.post(`${B}/gigs/${g.id}/cancel`); go("gigs"); }, "danger") : null,
      g.status === "open" ? button("Invite student", async () => {
        await Rawi.post(`${B}/gigs/${g.id}/invite`, { student_id: ask("Student id (see Students tab)") }); flash("Invited"); }) : null,
      button("Applicants", async () => {
        const apps = await Rawi.get(`${B}/gigs/${g.id}/applications`);
        const rows = apps.map((a) => ({ ...a, student_name: a.student.full_name, is_minor: a.student.is_minor, skills: a.student.skills }));
        show(panel, el("h3", {}, `Applicants: ${g.title_en || g.title_ar}`),
          table(rows, ["student_name", "is_minor", "skills", "initiated_by", "message", "status"], (a) =>
            a.status === "pending" && a.initiated_by === "student" ? [
              button("Accept", async () => { await Rawi.patch(`${B}/applications/${a.id}`, { status: "accepted" }); flash("Accepted: collaboration started"); go("gigs"); }),
              button("Reject", async () => { await Rawi.patch(`${B}/applications/${a.id}`, { status: "rejected" }); go("gigs"); }, "danger")] : []));
      }),
    ]));
    const panel = el("div");
    out.append(panel, el("h2", {}, "New gig"),
      form([["title_en", "Title (EN)"], ["title_ar", "Title (AR)"], ["brief_en", "Brief (EN)", "textarea"], ["brief_ar", "Brief (AR)", "textarea"],
            ["deliverables", 'Deliverables JSON e.g. [{"type":"reel","count":2,"platform":"instagram"}]', "json"],
            ["skills_needed", "Skills (comma separated)", "list"], ["fee_aed", "Fee AED", "number"],
            ["commission_percent", "Commission %", "number"], ["deadline", "Deadline", "datetime-local"],
            ["requires_story_session", "Requires story session", "checkbox"]],
        "Create draft", async (d) => { await Rawi.post(`${B}/gigs`, d); go("gigs"); }));
    return out;
  },

  async students(query = "") {
    const page = await Rawi.get(`${B}/students?page_size=100${query}`);
    return el("div", {}, el("h2", {}, "Find young creators"),
      form([["skills", "Skills (comma)"], ["platforms", "Platforms (comma)"],
            ["area", "Area", "select", ["", "liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other"]],
            ["education_level", "Level", "select", ["", "school", "university"]], ["min_rating", "Min rating", "number"]],
        "Search", async (d) => render(await views.students("&" + new URLSearchParams(d).toString()))),
      table(page.items.map((s) => ({ ...s, endorsed_by_ambassador: s.endorsements.map((e) => `${e.ambassador_first_name}: "${e.note}"`).join(" · ") })),
        ["id", "full_name", "education_level", "home_area", "skills", "platforms", "rating_avg", "is_minor", "endorsed_by_ambassador"]));
  },

  async collabs() {
    const list = await Rawi.get(`${B}/collaborations`);
    const out = el("div", {}, el("h2", {}, "Collaborations"));
    for (const c of list) {
      const card = el("div", { class: "card" }, el("h3", {}, `${c.gig.title_en || c.gig.title_ar} · ${c.student.full_name} · ${c.status}`),
        el("p", { class: "muted" }, `Creator code: ${c.creator_code || "-"}${c.student.is_minor ? " · student is under 18" : ""}`));
      const publicLabel = (s) => s.status !== "completed" ? "" : !s.shared_publicly ? "Not shared by student"
        : s.hidden_by_business_at ? "Hidden" : "On your page";
      card.append(el("strong", {}, "Story sessions"), table(c.story_sessions.map((s) => ({ ...s, public_story: publicLabel(s) })),
        ["scheduled_at", "location_text", "is_public_location", "supervisor_name", "status", "notes_en", "heritage_topics", "public_story"],
        (s) => s.status === "scheduled" ? [
            button("Confirm it happened", async () => { await Rawi.patch(`${B}/story-sessions/${s.id}`, { action: "confirm" }); go("collabs"); }),
            button("Cancel", async () => { await Rawi.patch(`${B}/story-sessions/${s.id}`, { action: "cancel" }); go("collabs"); }, "danger")]
          : s.status === "completed" && s.shared_publicly ? [
            s.hidden_by_business_at
              ? button("Show on my page", async () => { await Rawi.patch(`${B}/story-sessions/${s.id}`, { action: "show_story" }); go("collabs"); })
              : button("Hide from public", async () => { await Rawi.patch(`${B}/story-sessions/${s.id}`, { action: "hide_story" }); go("collabs"); }, "secondary")]
          : []));
      card.append(el("strong", {}, "Deliverables"), table(c.deliverables, ["platform", "post_url", "caption", "status", "feedback"], (d) =>
        d.status === "submitted" ? [
          button("Approve", async () => { await Rawi.patch(`${B}/deliverables/${d.id}`, { status: "approved" }); go("collabs"); }),
          button("Request changes", async () => { await Rawi.patch(`${B}/deliverables/${d.id}`, { status: "changes_requested", feedback: ask("Feedback") }); go("collabs"); })] : []));
      if (c.status === "approved" && !c.my_rating) {
        card.append(button("Rate student", async () => {
          await Rawi.post(`${B}/collaborations/${c.id}/ratings`, { stars: Number(ask("Stars 1-5", "5")), comment: ask("Comment") }); go("collabs"); }));
      }
      out.append(card);
    }
    if (!list.length) out.append(el("p", { class: "muted" }, "No collaborations yet."));
    return out;
  },

  async events() {
    const list = await Rawi.get(`${B}/events`);
    const panel = el("div");
    const out = el("div", {}, el("h2", {}, "Year-round events"),
      table(list, ["title_en", "type", "starts_at", "capacity", "base_price_aed", "volunteer_slots", "status", "rejection_note"], (e) => [
        e.status === "draft" ? button("Submit for approval", async () => { await Rawi.post(`${B}/events/${e.id}/submit`); go("events"); }) : null,
        ["draft", "pending", "published"].includes(e.status) ? button("Edit capacity", async () => {
          await Rawi.patch(`${B}/events/${e.id}`, { capacity: Number(ask("Capacity", e.capacity)) }); go("events"); }) : null,
        e.status === "published" ? button("Mark completed", async () => { await Rawi.patch(`${B}/events/${e.id}`, { status: "completed" }); go("events"); }) : null,
        ["draft", "pending", "published"].includes(e.status) ? button("Cancel", async () => { await Rawi.patch(`${B}/events/${e.id}`, { status: "cancelled" }); go("events"); }, "danger") : null,
        button("Attendees", async () => {
          const att = await Rawi.get(`${B}/events/${e.id}/attendees`);
          show(panel, el("h3", {}, `Attendees: ${e.title_en}`),
            form([["ticket_code", "Ticket code"]], "Check in", async (d) => {
              const r = await Rawi.post(`${B}/events/${e.id}/checkin`, d);
              flash(r.already_checked_in ? "Already checked in" : `Checked in (party of ${r.party_size})`); }),
            table(att, ["ticket_code", "holder_display_name", "party_size", "status", "checked_in_at"]));
        }),
        button("Volunteers", async () => {
          const vols = await Rawi.get(`${B}/events/${e.id}/volunteers`);
          const rows = vols.map((v) => ({ ...v, student_name: v.student.full_name, is_minor: v.student.is_minor }));
          show(panel, el("h3", {}, `Volunteers: ${e.title_en}`), table(rows, ["student_name", "is_minor", "role_text", "status", "hours"], (v) =>
            v.status === "applied" ? [
              button("Approve", async () => { await Rawi.patch(`${B}/volunteer-signups/${v.id}`, { status: "approved" }); flash("Approved"); }),
              button("Reject", async () => { await Rawi.patch(`${B}/volunteer-signups/${v.id}`, { status: "rejected" }); flash("Rejected"); }, "danger")]
            : v.status === "approved" ? [
              button("Attended", async () => { await Rawi.patch(`${B}/volunteer-signups/${v.id}`, { status: "attended", hours: Number(ask("Hours", "3")) }); flash("Hours verified"); }),
              button("No-show", async () => { await Rawi.patch(`${B}/volunteer-signups/${v.id}`, { status: "no_show" }); flash("Marked no-show"); }, "secondary")] : []));
        }),
      ]), panel,
      el("h2", {}, "New event (draft)"),
      form([["title_en", "Title (EN)"], ["title_ar", "Title (AR)"], ["description_en", "Description (EN)", "textarea"],
            ["type", "Type", "select", ["tour", "heritage_site", "farm_visit", "harvest", "workshop", "seasonal_event", "other"]],
            ["interests", "Interests (comma)", "list"],
            ["area", "Area", "select", ["liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other"]],
            ["location_text", "Location"], ["lat", "Latitude", "number"], ["lng", "Longitude", "number"],
            ["starts_at", "Starts", "datetime-local"], ["ends_at", "Ends", "datetime-local"], ["duration_minutes", "Duration (min)", "number"],
            ["capacity", "Capacity", "number"], ["base_price_aed", "Price AED", "number"], ["family_friendly", "Family friendly", "checkbox"],
            ["min_age", "Min age", "number"], ["accessibility_notes_en", "Accessibility (EN)"], ["volunteer_slots", "Volunteer slots", "number"],
            ["gives_stamp", "Gives a stamp", "checkbox"]],
        "Create draft", async (d) => { await Rawi.post(`${B}/events`, d); go("events"); }));
    return out;
  },

  async internships() {
    const list = await Rawi.get(`${B}/internships`);
    const panel = el("div");
    const endorsementText = (es) => es.map((e) => `${e.ambassador_first_name} (${e.area}): "${e.note}"`).join(" · ");
    const showPlacements = async (i) => {
      const rows = await Rawi.get(`${B}/internships/${i.id}/placements`);
      const view = rows.map((p) => ({ ...p, student_name: p.student.full_name, under_18: p.student.is_minor,
        school: p.student.institution_name, endorsed_by_ambassador: endorsementText(p.endorsements) }));
      show(panel, el("h3", {}, `Applicants and interns: ${i.title_en || i.title_ar}`),
        el("p", { class: "muted" }, `Supervisor: ${i.supervisor_name}. Under-18 interns' guardians are told when they're accepted and when they finish.`),
        table(view, ["student_name", "under_18", "school", "status", "message", "endorsed_by_ambassador", "hours_verified", "hours_submitted", "verification_code"], (p) =>
          p.status === "applied" ? [
            button("Accept", async () => { await Rawi.patch(`${B}/internship-placements/${p.id}`, { decision: "accept" }); flash("Accepted"); showPlacements(i); }),
            button("Reject", async () => { await Rawi.patch(`${B}/internship-placements/${p.id}`, { decision: "reject" }); flash("Rejected"); showPlacements(i); }, "danger")]
          : p.status === "active" ? [
            button("Hours", () => show(panel, el("h3", {}, `${p.student.full_name}: hours`),
              table(p.logs, ["work_date", "hours", "summary", "status"], (lg) => lg.status === "submitted" ? [
                button("Verify", async () => { await Rawi.patch(`${B}/internship-logs/${lg.id}`, { decision: "verify" }); flash("Verified"); showPlacements(i); }),
                button("Reject", async () => { await Rawi.patch(`${B}/internship-logs/${lg.id}`, { decision: "reject" }); flash("Rejected"); showPlacements(i); }, "danger")] : []),
              button("Back", () => showPlacements(i), "secondary"))),
            button("Complete", async () => {
              const r = await Rawi.post(`${B}/internship-placements/${p.id}/complete`, { note: ask("A short note about their work (optional)") || null });
              flash(`Completed: ${r.verified_hours} hours. Verification code ${r.verification_code}`); showPlacements(i);
            }, "secondary")]
          : []));
    };
    return el("div", {}, el("h2", {}, "Internships"),
      el("p", { class: "muted" }, "Offer young people from Al Dhafra a placement: documenting, marketing, guiding, hosting or running things. "
        + "The organisers approve each internship and decide who funds the stipend (often the festival committee)."),
      table(list, ["title_en", "track", "area", "starts_on", "ends_on", "hours_per_week", "seats_left", "stipend_aed", "funding_requested", "funding_source", "status", "applicants", "review_note"], (i) => [
        ["draft", "rejected"].includes(i.status) ? button("Submit for approval", async () => { await Rawi.post(`${B}/internships/${i.id}/submit`); flash("Sent to the organisers"); go("internships"); }) : null,
        ["open", "closed"].includes(i.status) ? button("Applicants & interns", () => showPlacements(i)) : null,
        i.status === "open" ? button("Close", async () => { await Rawi.post(`${B}/internships/${i.id}/close`); go("internships"); }, "secondary") : null,
      ].filter(Boolean)), panel,
      el("h2", {}, "New internship (draft)"),
      form([["title_en", "Title (EN)"], ["title_ar", "Title (AR)"], ["description_en", "What the intern will do (EN)", "textarea"],
            ["track", "Track", "select", ["documenting", "marketing", "guiding", "hosting", "operations"]],
            ["area", "Area", "select", ["liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other"]],
            ["starts_on", "Starts", "date"], ["ends_on", "Ends", "date"], ["hours_per_week", "Hours per week", "number"],
            ["seats", "Places", "number"], ["stipend_aed", "Stipend per intern (AED)", "number"], ["min_age", "Minimum age (optional)", "number"],
            ["supervisor_name", "Supervisor's name"], ["funding_requested", "Who should fund the stipend?", "select", ["committee", "business", "other"]]],
        "Create draft", async (d) => { await Rawi.post(`${B}/internships`, d); flash("Draft created. Submit it for approval."); go("internships"); }));
  },

  async results(query = "") {
    const [stats, codes] = await Promise.all([Rawi.get(`${B}/stats${query}`), Rawi.get(`${B}/codes`)]);
    return el("div", {}, el("h2", {}, "Results"),
      form([["from", "From", "date"], ["to", "To", "date"]], "Apply", async (d) => render(await views.results("?" + new URLSearchParams(d).toString()))),
      el("p", {}, `Followers: ${stats.followers_total} (gained in range: ${stats.followers_gained})`),
      el("h3", {}, "Stamps per day"), table(stats.stamps_per_day), el("h3", {}, "Orders per day"), table(stats.orders_per_day),
      el("h3", {}, "By creator code"), table(stats.by_creator_code), el("h3", {}, "Events"), table(stats.events),
      el("h3", {}, "Creator codes"), table(codes, ["code", "student_name", "commission_percent", "visits", "confirmed_orders", "revenue_aed", "commission_aed"]));
  },

  async earnings() {
    const page = await Rawi.get(`${B}/earnings?page_size=100`);
    const selected = new Set();
    return el("div", {}, el("h2", {}, "Payments to creators (record only)"),
      el("p", {}, `Owed ${page.totals_aed.owed} · Paid ${page.totals_aed.paid} AED`),
      table(page.items, ["student_name", "type", "amount_aed", "status", "funding_source", "paid_at"], (r) =>
        r.status === "owed" ? [el("input", { type: "checkbox", onchange: (e) => e.target.checked ? selected.add(r.id) : selected.delete(r.id) })] : []),
      form([["note", "Note"]], "Mark selected as paid by us", async (d) => {
        await Rawi.post(`${B}/earnings/mark-paid`, { ids: [...selected], funding_source: "business", ...d }); go("earnings"); }));
  },

  messages: () => threadsView(),
  notifications: () => notificationsView(),
};

// ---- full-screen rotating QR for the stall
let qrTimer = null;
function showQr(stall) {
  const screen = document.getElementById("qr-screen");
  document.getElementById("qr-label").textContent = `Stall ${stall.stall_label}`;
  screen.classList.remove("hidden");
  const tick = safe(async () => {
    const q = await Rawi.get(`${B}/stalls/${stall.id}/qr/current`);
    document.getElementById("qr-img").src = q.png_data_url;
    document.getElementById("qr-link").href = q.scan_url;
    document.getElementById("qr-timer").textContent = `Refreshes in ${q.expires_in}s`;
  });
  tick();
  clearInterval(qrTimer);
  qrTimer = setInterval(tick, 4000);
  if (screen.requestFullscreen) screen.requestFullscreen().catch(() => {});
}
document.getElementById("qr-close").addEventListener("click", () => {
  clearInterval(qrTimer); document.getElementById("qr-screen").classList.add("hidden");
  if (document.fullscreenElement) document.exitFullscreen();
});

function render(node) { show("main", node); }
const go = safe(async (key) => render(await views[key]()));

(async () => {
  ME = await Rawi.boot("business");
  if (!ME) return;
  const banner = statusBanner(ME);
  if (banner) show("banner", banner);
  show("nav", nav(ME.status === "active" ? SECTIONS : [["profile", "Profile"], ["notifications", "Notifications"]], go));
  go("profile");
})();
