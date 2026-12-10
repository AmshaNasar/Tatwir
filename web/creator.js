"use strict";

const C = "/api/v1/creator";
const ask = (msg, def) => { const v = prompt(msg, def || ""); if (v === null) throw new Error("Cancelled"); return v; };
const SKILLS = ["video", "photography", "copywriting_ar", "copywriting_en", "design", "editing", "voiceover"];
const PLATFORMS = ["instagram", "tiktok", "snapchat", "youtube", "x"];
const TOPICS = ["farming", "dates", "water", "crafts", "family_history", "camels", "falconry", "food", "other"];
const AREAS = ["", "liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other"];
let ME = null;

const SECTIONS = [
  ["profile", "Profile"], ["guardian", "Guardian"], ["portfolio", "Portfolio"], ["gigs", "Gig board"],
  ["applications", "Applications"], ["collabs", "Collaborations"], ["internships", "Internships"], ["codes", "Codes"],
  ["earnings", "Earnings"], ["volunteering", "Volunteering"], ["ambassador", "Ambassador"], ["certificates", "Certificates"], ["badges", "Badges"],
  ["messages", "Messages"], ["notifications", "Notifications"],
];

const views = {
  async profile() {
    const p = await Rawi.get(`${C}/profile`);
    const fields = [
      ["full_name", "Full name"], ["education_level", "Education", "select", ["school", "university"]],
      ["institution_name", "School / university"], ["grade_or_year", "Grade or year"],
      ["home_area", "Home area", "select", AREAS], ["bio_en", "Bio (EN)", "textarea"], ["bio_ar", "Bio (AR)", "textarea"],
      ["skills", `Skills (comma list: ${SKILLS.join(", ")})`, "list"], ["platforms", `Platforms (${PLATFORMS.join(", ")})`, "list"],
      ["languages", "Languages (comma list)", "list"], ["avatar_url", "Avatar URL (upload below)"],
      ["proof_of_enrolment_url", "Proof of enrolment URL (upload below)"],
    ];
    const f = form(fields, "Save profile", async (d) => {
      for (const k of ["skills", "platforms", "languages"]) d[k] = d[k] || [];
      await Rawi.put(`${C}/profile`, d); flash("Saved"); go("profile");
    });
    for (const [name] of fields) {
      const v = p[name];
      if (v !== null && v !== undefined) f.elements[name].value = Array.isArray(v) ? v.join(", ") : v;
    }
    const img = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
    const doc = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp,application/pdf" });
    return el("div", {}, el("h2", {}, `Profile (${p.status})`),
      el("p", { class: "muted" }, `Date of birth ${p.date_of_birth} · ${p.is_minor ? "under 18, guardian consent: " + p.consent_status : "adult"} · rating ${p.rating_avg} (${p.rating_count})`),
      f,
      el("div", { class: "card" }, "Avatar image: ", img, button("Upload", async () => {
        const up = await Rawi.upload("image", img.files[0]); f.elements.avatar_url.value = up.url; flash("Uploaded; save the profile.");
      })),
      el("div", { class: "card" }, "Proof of enrolment (private): ", doc, button("Upload", async () => {
        const up = await Rawi.upload("private_doc", doc.files[0]); f.elements.proof_of_enrolment_url.value = up.url; flash("Uploaded; save the profile.");
      })));
  },

  async guardian() {
    const g = await Rawi.get(`${C}/guardian`);
    if (!g.consent_required) return el("div", {}, el("h2", {}, "Guardian"), el("p", {}, "You're 18 or over, so no guardian consent is needed."));
    return el("div", {}, el("h2", {}, "Guardian consent"),
      el("p", {}, `Status: ${g.status}`),
      g.guardian_name ? el("p", { class: "muted" }, `${g.guardian_name} (${g.relationship}) · ${g.guardian_phone || ""} ${g.guardian_email || ""}`) : null,
      g.status === "approved" ? null : form([["guardian_name", "Guardian's name"], ["relationship", "Relationship (e.g. mother)"],
        ["guardian_phone", "Guardian's phone"], ["guardian_email", "Guardian's email", "email"]],
        g.status === "pending" ? "Send a new link" : "Send consent link", async (d) => {
          await Rawi.post(`${C}/guardian`, d); flash("Consent link queued (see the API log in dev)."); go("guardian");
        }));
  },

  async portfolio() {
    const items = await Rawi.get(`${C}/portfolio`);
    return el("div", {}, el("h2", {}, "Portfolio"),
      table(items, ["title", "url", "platform", "collaboration_id"], (i) => [
        button("Rename", async () => { await Rawi.patch(`${C}/portfolio/${i.id}`, { title: ask("Title", i.title) }); go("portfolio"); }),
        button("Remove", async () => { if (confirm("Remove?")) { await Rawi.del(`${C}/portfolio/${i.id}`); go("portfolio"); } }, "secondary"),
      ]),
      el("h3", {}, "Add item"),
      form([["title", "Title"], ["url", "Link (https)"], ["platform", "Platform", "select", ["", ...PLATFORMS]]], "Add", async (d) => {
        await Rawi.post(`${C}/portfolio`, d); go("portfolio");
      }));
  },

  async gigs() {
    const out = el("div", {}, el("h2", {}, "Gig board"));
    const results = el("div");
    const load = async (q) => {
      const params = new URLSearchParams(Object.entries(q || {}).filter(([, v]) => v));
      const page = await Rawi.get(`${C}/gigs?${params}`);
      results.replaceChildren(table(page.items.map((g) => ({ ...g, business: g.business.name_en || g.business.name_ar,
        area: g.business.area, deliverables: g.deliverables.map((d) => `${d.count}× ${d.type} (${d.platform})`).join("; ") })),
        ["title_en", "title_ar", "business", "area", "fee_aed", "commission_percent", "deliverables", "skills_needed", "deadline", "my_application_status"],
        (g) => g.my_application_status ? [] : [button("Apply", async () => {
          await Rawi.post(`${C}/gigs/${g.id}/apply`, { message: ask("Message to the business (optional)") || null });
          flash("Applied"); load(q);
        })]));
    };
    out.append(form([["skills", "Skills (comma)"], ["platforms", "Platforms (comma)"], ["area", "Area", "select", AREAS]], "Filter", load), results);
    await load({});
    return out;
  },

  async applications() {
    const apps = await Rawi.get(`${C}/applications`);
    return el("div", {}, el("h2", {}, "Applications and invitations"),
      table(apps.map((a) => ({ ...a, business: a.business.name_en || a.business.name_ar })),
        ["gig_title_en", "business", "initiated_by", "status", "message", "fee_aed", "created_at"], (a) => {
          if (a.status !== "pending") return [];
          const act = (action) => async () => { await Rawi.patch(`${C}/applications/${a.id}`, { action }); flash("Done"); go("applications"); };
          return a.initiated_by === "business"
            ? [button("Accept", act("accept")), button("Decline", act("decline"), "secondary")]
            : [button("Withdraw", act("withdraw"), "secondary")];
        }));
  },

  async collabs() {
    const list = await Rawi.get(`${C}/collaborations`);
    const out = el("div", {}, el("h2", {}, "Collaborations"));
    if (!list.length) out.append(el("p", { class: "muted" }, "No collaborations yet."));
    for (const c of list) {
      const card = el("div", { class: "card" },
        el("h3", {}, `${c.gig ? (c.gig.title_en || c.gig.title_ar) : "Gig"} · ${c.business ? (c.business.name_en || c.business.name_ar) : ""} · ${c.status}`),
        el("p", { class: "muted" }, `Creator code: ${c.creator_code || "-"} · my rating: ${c.my_rating || "-"}`),
        el("h4", {}, "Story sessions"),
        table(c.story_sessions, ["scheduled_at", "location_text", "is_public_location", "supervisor_name", "status", "heritage_topics", "shared_publicly", "student_submitted_at", "business_confirmed_at"],
          (s) => s.status === "scheduled" ? [
            button("Submit notes", async () => {
              const notes_en = ask("What did you learn? (English)"); const notes_ar = ask("ماذا تعلمت؟ (Arabic, optional)");
              const topics = ask(`Heritage topics (comma: ${TOPICS.join(", ")})`).split(",").map((t) => t.trim()).filter(Boolean);
              const share_publicly = confirm("Share this story in Stories of Al Dhafra and on the business's page?\n\n"
                + "Only your first name is shown, and phone numbers, emails and social handles are removed. "
                + "The business can hide it at any time.");
              await Rawi.patch(`${C}/story-sessions/${s.id}`, { notes_en: notes_en || null, notes_ar: notes_ar || null, heritage_topics: topics, share_publicly });
              flash("Submitted"); go("collabs");
            }),
            button("Cancel", async () => { await Rawi.patch(`${C}/story-sessions/${s.id}`, { action: "cancel" }); go("collabs"); }, "secondary"),
          ] : []),
        el("h4", {}, "Deliverables"),
        table(c.deliverables, ["platform", "post_url", "caption", "status", "feedback"]));
      if (c.status === "story_session" && !c.story_sessions.some((s) => s.status === "scheduled")) {
        card.append(el("h4", {}, "Schedule the story session"),
          el("p", { class: "muted" }, "Under 18: it must be in a public place with a named supervisor."),
          form([["scheduled_at", "When", "datetime-local"], ["location_text", "Where"], ["is_public_location", "Public place", "checkbox"],
                ["supervisor_name", "Supervisor's name"]], "Schedule", async (d) => {
            await Rawi.post(`${C}/collaborations/${c.id}/story-session`, d); flash("Scheduled"); go("collabs");
          }));
      }
      if (["creating", "changes_requested", "submitted"].includes(c.status)) {
        card.append(el("h4", {}, "Submit a deliverable link"),
          form([["platform", "Platform", "select", PLATFORMS], ["post_url", "Post URL (https)"], ["caption", "Caption", "textarea"]], "Submit", async (d) => {
            await Rawi.post(`${C}/collaborations/${c.id}/deliverables`, { items: [d] }); flash("Submitted"); go("collabs");
          }));
      }
      if (c.status === "approved" && !c.my_rating) {
        card.append(form([["stars", "Rate the business (1-5)", "number"], ["comment", "Comment", "textarea"]], "Rate", async (d) => {
          await Rawi.post(`${C}/collaborations/${c.id}/ratings`, d); go("collabs");
        }));
      }
      out.append(card);
    }
    return out;
  },

  async codes() {
    const codes = await Rawi.get(`${C}/codes`);
    return el("div", {}, el("h2", {}, "Creator codes"),
      table(codes.map((c) => ({ ...c, business: c.business.name_en || c.business.name_ar })),
        ["code", "business", "share_link", "commission_percent", "visits", "confirmed_orders", "commission_owed_aed", "commission_paid_aed", "is_active"],
        (c) => [button("Copy link", async () => { await navigator.clipboard.writeText(c.share_link); flash("Copied"); })]));
  },

  async earnings() {
    const page = await Rawi.get(`${C}/earnings?page_size=100`);
    const s = page.summary;
    return el("div", {}, el("h2", {}, "Earnings"),
      el("p", {}, `Owed: ${s.owed_aed} AED · Paid: ${s.paid_aed} AED`),
      el("h3", {}, "By collaboration and type"), table(s.by_collaboration, ["gig_title_en", "type", "owed_aed", "paid_aed"]),
      el("h3", {}, "All earnings"),
      table(page.items, ["created_at", "type", "amount_aed", "status", "gig_title_en", "business_name_en", "order_reference", "paid_at"]));
  },

  async internships(query = "") {
    const [mine, open] = await Promise.all([Rawi.get(`${C}/internship-placements`), Rawi.get(`${C}/internships${query}`)]);
    const out = el("div", {}, el("h2", {}, "Internships"),
      el("p", { class: "muted" }, "Paid placements with farms, families and guides across Al Dhafra, many funded by the festival committee. "
        + "Log your hours as you go; the business verifies them, and when you finish you get a record anyone can check."));
    for (const p of mine) {
      const i = p.internship;
      const card = el("div", { class: "card" },
        el("h3", {}, `${i.title_en || i.title_ar} · ${i.business_name_en || i.business_name_ar} · ${p.status}`),
        el("p", { class: "muted" }, `${i.track} · ${i.area} · ${i.starts_on} to ${i.ends_on} · ${i.hours_per_week} h/week · stipend ${i.stipend_aed} AED · supervisor ${i.supervisor_name}`),
        el("p", {}, `Verified hours: ${p.hours_verified} · waiting for the business: ${p.hours_submitted}`));
      if (p.status === "applied") card.append(button("Withdraw", async () => { await Rawi.post(`${C}/internship-placements/${p.id}/withdraw`); go("internships"); }, "secondary"));
      if (p.status === "active") {
        card.append(el("h4", {}, "Log hours"),
          form([["work_date", "Date", "date"], ["hours", "Hours", "number"], ["summary", "What did you do?", "textarea"]], "Log", async (d) => {
            await Rawi.post(`${C}/internship-placements/${p.id}/logs`, d); flash("Logged. The business will verify it."); go("internships"); }));
      }
      if (p.status === "completed") {
        card.append(el("p", {}, "Completed. Verification code: ", el("a", { href: `/verify/${p.verification_code}`, target: "_blank" }, p.verification_code),
          p.completion_note ? ` · “${p.completion_note}”` : ""));
      }
      if (p.logs.length) card.append(table(p.logs, ["work_date", "hours", "summary", "status"]));
      out.append(card);
    }
    out.append(el("h2", {}, "Open internships"),
      form([["track", "Track", "select", ["", "documenting", "marketing", "guiding", "hosting", "operations"]], ["area", "Area", "select", AREAS]],
        "Filter", async (d) => render(await views.internships("?" + new URLSearchParams(Object.entries(d).filter(([, v]) => v)).toString()))),
      table(open, ["title_en", "business_name_en", "track", "area", "starts_on", "ends_on", "hours_per_week", "stipend_aed", "funding_source", "seats_left", "min_age", "my_status"], (i) =>
        !i.my_status && i.eligible && i.seats_left > 0 ? [button("Apply", async () => {
          await Rawi.post(`${C}/internships/${i.id}/apply`, { message: ask("Why would you like this internship?") || null }); flash("Applied"); go("internships");
        })] : []));
    return out;
  },

  async ambassador() {
    const { ambassador: a } = await Rawi.get(`${C}/ambassador`);
    if (!a) {
      return el("div", {}, el("h2", {}, "Youth Ambassadors"),
        el("p", {}, "Youth Ambassadors lead the young people of their area: they welcome new creators, endorse students to businesses and mentor interns."),
        el("p", { class: "muted" }, "The festival committee appoints ambassadors from students who have done the most: completed gigs, recorded stories, "
          + "volunteered and finished internships. Keep going and you could be next."));
    }
    const [students, interns] = await Promise.all([Rawi.get(`${C}/ambassador/students`), Rawi.get(`${C}/ambassador/interns`)]);
    return el("div", {}, el("h2", {}, `Youth Ambassador · ${a.area}`),
      el("p", {}, a.citation_en || "Appointed by the Liwa Festival committee."),
      el("p", { class: "muted" }, `Since ${fmt(a.appointed_at)} · ${a.endorsements_given} endorsements given`),
      el("h2", {}, "Interns in your area"),
      el("p", { class: "muted" }, "Check in with anyone who hasn't logged hours for over a week."),
      table(interns.map((x) => ({ ...x, check_in: x.needs_check_in ? "Check in" : "" })),
        ["intern_name", "internship_title_en", "business_name_en", "track", "status", "starts_on", "ends_on", "hours_verified", "last_log", "check_in"]),
      el("h2", {}, "Students in your area"),
      el("p", { class: "muted" }, "Endorse students you can vouch for. Businesses see your endorsement when they choose who to work with."),
      table(students, ["full_name", "education_level", "institution_name", "is_minor", "gigs_completed", "stories_recorded", "volunteer_hours", "internships_completed", "my_endorsement"], (s) => [
        button(s.endorsed ? "Edit endorsement" : "Endorse", async () => {
          await Rawi.put(`${C}/ambassador/endorsements/${s.id}`, { note: ask(`What makes ${s.full_name} stand out?`, s.my_endorsement || "") }); flash("Saved"); go("ambassador");
        }),
        s.endorsed ? button("Remove", async () => { await Rawi.del(`${C}/ambassador/endorsements/${s.id}`); go("ambassador"); }, "danger") : null,
      ].filter(Boolean)));
  },

  async volunteering() {
    const [events, mine] = await Promise.all([Rawi.get(`${C}/volunteering/events?page_size=50`), Rawi.get(`${C}/volunteering`)]);
    return el("div", {}, el("h2", {}, "Volunteering"),
      el("p", {}, `Verified hours: ${mine.verified_hours}`),
      el("h3", {}, "Open events"),
      table(events.items, ["title_en", "host_name_en", "starts_at", "location_text", "slots_left", "my_signup_status"],
        (e) => e.my_signup_status ? [] : [button("Sign up", async () => {
          await Rawi.post(`${C}/volunteering/events/${e.id}/signup`, { role_text: ask("Role you'd like (optional)") || null });
          flash("Signed up"); go("volunteering");
        })]),
      el("h3", {}, "My signups"),
      table(mine.items, ["event_title_en", "starts_at", "role_text", "status", "hours", "verified_at"]));
  },

  async certificates() {
    const certs = await Rawi.get(`${C}/certificates`);
    return el("div", {}, el("h2", {}, "Certificates"),
      button("Generate certificate of my verified hours", async () => { await Rawi.post(`${C}/certificates`); go("certificates"); }),
      table(certs, ["issued_at", "total_hours", "verification_code"], (c) => [
        button("Download PDF", () => Rawi.download(c.pdf_url, `rawi-certificate-${c.verification_code}.pdf`)),
        el("a", { href: `/verify/${c.verification_code}`, target: "_blank", rel: "noopener" }, "Verify page"),
      ]));
  },

  async badges() {
    return el("div", {}, el("h2", {}, "Badges"), table(await Rawi.get(`${C}/badges`), ["kind", "awarded_at"]));
  },

  messages: threadsView,
  notifications: notificationsView,
};

function render(node) { show("main", node); }
const go = safe(async (key) => render(await views[key]()));

(async () => {
  ME = await Rawi.boot("student");
  if (!ME) return;
  const banner = statusBanner(ME);
  if (banner) show("banner", banner);
  show("nav", nav(ME.status === "active" ? SECTIONS
    : [["profile", "Profile"], ["guardian", "Guardian"], ["notifications", "Notifications"]], go));
  go("profile");
})();
