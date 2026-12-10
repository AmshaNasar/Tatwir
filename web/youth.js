"use strict";

// Public Youth page: Youth Ambassadors (first names only) and open internships. Uses MP from producers.js.
const TRACKS = { documenting: "Documenting heritage", marketing: "Marketing", guiding: "Guiding visitors",
                 hosting: "Hosting & events", operations: "Running the business" };
const FUNDERS = { committee: "Funded by the Liwa Festival committee", business: "Paid by the business", other: "Funded by a partner" };

function plural(n, one, many) { return `${n} ${Number(n) === 1 ? one : many}`; }
function stat(n, label) { return el("span", {}, el("b", {}, String(n)), label); }

safe(async () => {
  const d = await Rawi.get("/api/v1/public/youth");
  const t = d.totals;
  document.getElementById("totals").replaceChildren(
    stat(t.ambassadors, t.ambassadors === 1 ? " Youth Ambassador" : " Youth Ambassadors"),
    stat(t.interns_now, " interning now"),
    stat(t.internships_completed, t.internships_completed === 1 ? " internship completed" : " internships completed"));

  document.getElementById("ambassadors").replaceChildren(...(d.ambassadors.length ? d.ambassadors.map((a) =>
    el("article", { class: "yo-card yo-amb" },
      el("div", { class: "yo-avatar", "aria-hidden": "true" }, a.first_name.charAt(0)),
      el("div", {},
        el("p", { class: "mp-tag" }, `Youth Ambassador · ${MP.label(a.area)}`),
        el("h3", {}, a.first_name),
        a.citation_en ? el("p", { class: "yo-cite" }, a.citation_en) : null,
        a.citation_ar ? el("p", { class: "yo-cite", dir: "rtl", lang: "ar" }, a.citation_ar) : null,
        el("ul", { class: "mp-facts" },
          el("li", {}, plural(a.stories_recorded, "story recorded", "stories recorded")), el("li", {}, `${a.volunteer_hours} volunteer hours`),
          el("li", {}, plural(a.gigs_completed, "gig", "gigs")), el("li", {}, `Since ${new Date(a.since + "T00:00:00").toLocaleDateString([], { month: "long", year: "numeric" })}`)))))
    : [el("p", { class: "mp-empty" }, "The first ambassadors will be appointed soon.")]));

  document.getElementById("internships").replaceChildren(...(d.internships.length ? d.internships.map((i) =>
    el("article", { class: "yo-card" },
      el("p", { class: "mp-tag" }, `${TRACKS[i.track] || MP.label(i.track)} · ${MP.label(i.area)}`),
      el("h3", {}, i.title_en || i.title_ar),
      el("p", { class: "mp-sub" }, "With ", el("a", { href: `/b/${i.business_id}` }, i.business_name_en || i.business_name_ar)),
      i.description_en ? el("p", { class: "mp-story" }, i.description_en) : null,
      el("ul", { class: "mp-facts" },
        el("li", {}, `${fmtDate(i.starts_on)} to ${fmtDate(i.ends_on)}`), el("li", {}, `${i.hours_per_week} h / week`),
        Number(i.stipend_aed) > 0 ? el("li", {}, `${i.stipend_aed} AED stipend`) : null,
        el("li", {}, `${i.seats_left} place${i.seats_left === 1 ? "" : "s"} left`),
        i.min_age ? el("li", {}, `Age ${i.min_age}+`) : null),
      i.funding_source ? el("p", { class: "yo-fund" }, FUNDERS[i.funding_source] || "") : null,
      el("a", { class: "mp-btn", href: "/#login" }, "Apply as a student")))
    : [el("p", { class: "mp-empty" }, "No internships are open right now. Check back soon.")]));
})();

function fmtDate(s) { return new Date(s + "T00:00:00").toLocaleDateString([], { day: "numeric", month: "short" }); }
