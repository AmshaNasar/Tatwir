"use strict";

// Year-round calendar: events at the visitor's own price (their passport level), booking and tickets.
const API = "/api/v1/public";
const TYPES = { tour: "Tour", heritage_site: "Heritage site", farm_visit: "Farm visit", harvest: "Harvest day",
                workshop: "Workshop", seasonal_event: "Seasonal event", other: "Event" };
const INTEREST_CHIPS = [["", "All interests"], ["heritage", "Heritage"], ["desert_nature", "Desert & nature"],
                        ["farms_food", "Farms & food"], ["crafts", "Crafts"], ["adventure", "Adventure"]];
const state = { when: "", interest: "", type: "", area: "", family: false, page: 1 };
const months = document.getElementById("months");
const more = document.getElementById("more");
let lastMonth = null;

const aed = (v) => Number(v) === 0 ? "Free" : `${Number(v).toFixed(2)} AED`;
const dayFmt = (d) => d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
const timeFmt = (d) => d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function season(d) {
  const m = d.getMonth();
  if (m === 11) return "Festival season";
  if (m <= 1) return "Late winter";
  if (m <= 4) return "Spring";
  if (m <= 7) return "Summer: date harvest";
  return "Autumn";
}

function range(when) {
  const now = new Date();
  if (when === "weekend") {
    // The UAE weekend is Saturday and Sunday.
    const sat = new Date(now); sat.setDate(now.getDate() + ((6 - now.getDay() + 7) % 7));
    const sun = new Date(sat); sun.setDate(sat.getDate() + 1);
    return { from: iso(now.getDay() === 0 ? now : sat), to: iso(now.getDay() === 0 ? now : sun) };
  }
  if (when === "month") { const end = new Date(now); end.setDate(now.getDate() + 30); return { to: iso(end) }; }
  if (when === "season") { const end = new Date(now); end.setDate(now.getDate() + 90); return { to: iso(end) }; }
  return {};
}

function chips(id, options, key) {
  const box = document.getElementById(id);
  box.replaceChildren(...options.map(([v, label]) => {
    const b = el("button", { type: "button", class: "mp-chip" + (state[key] === v ? " on" : ""), "aria-pressed": String(state[key] === v) }, label);
    b.addEventListener("click", () => { state[key] = v; chips(id, options, key); load(true); });
    return b;
  }));
}

// ---------------------------------------------------------------- the passport strip

function paintPassport(p) {
  const box = document.getElementById("passport");
  if (!p.stamps) {
    box.replaceChildren(el("div", { class: "mp-mine-head" },
      el("div", {}, el("h2", {}, "Start your passport at the festival"),
        el("p", { class: "mp-sub" }, "Scan a stall's QR code at Liwa Festival to get your first stamp. Every stamp moves you up a level, "
          + "and higher levels take more off every ticket here.")),
      el("a", { class: "mp-btn", href: "/producers" }, "Meet the producers")));
    return;
  }
  const t = p.tier, n = p.next_tier;
  box.replaceChildren(el("div", { class: "mp-mine-head" },
    el("div", {}, el("h2", {}, t ? `${t.name_en || t.name_ar}: ${Number(t.discount_percent) > 0 ? Number(t.discount_percent) + "% off every ticket" : "your passport has started"}` : "Your passport"),
      el("p", { class: "mp-sub" }, n
        ? `${n.min_stamps - p.stamps} more stamp${n.min_stamps - p.stamps === 1 ? "" : "s"} to ${n.name_en || n.name_ar}${Number(n.discount_percent) > 0 ? ` (${Number(n.discount_percent)}% off)` : ""}. Checking in at an event counts.`
        : "You've reached the top level. Thank you for coming back.")),
    el("div", { class: "mp-passport" }, el("span", { class: "mp-stamps" }, el("b", {}, String(p.stamps)), ` stamp${p.stamps === 1 ? "" : "s"}`),
      t ? el("span", { class: "mp-level" }, t.name_en || t.name_ar) : null)));
}

// ---------------------------------------------------------------- tickets

async function loadTickets() {
  const all = await Rawi.get(`${API}/passport/bookings`);
  const list = all.filter((b) => b.upcoming && b.status !== "cancelled");
  const wrap = document.getElementById("tickets-wrap");
  wrap.classList.toggle("hidden", list.length === 0);
  document.getElementById("tickets").replaceChildren(...list.map(ticketCard));
}

function ticketCard(b) {
  const start = new Date(b.event.starts_at);
  const map = `https://www.google.com/maps/search/?api=1&query=${b.event.lat},${b.event.lng}`;
  const card = el("article", { class: "ca-ticket" + (b.status === "checked_in" ? " used" : "") },
    el("div", { class: "ca-ticket-main" },
      el("p", { class: "mp-tag" }, `${dayFmt(start)} · ${timeFmt(start)}`),
      el("h3", {}, b.event.title_en || b.event.title_ar),
      el("p", { class: "mp-sub" }, "With ", el("a", { href: `/b/${b.host.id}` }, b.host.name_en || b.host.name_ar), ` · ${b.event.location_text}`),
      el("p", { class: "mp-sub" }, `${b.party_size} ${b.party_size === 1 ? "person" : "people"} · ${aed(b.total_aed)}`
        + (Number(b.discount_percent_applied) > 0 ? ` (${Number(b.discount_percent_applied)}% passport discount)` : ""),
        b.event.gives_stamp ? " · earns a stamp" : ""),
      el("p", { class: "ca-ticket-actions" }, el("a", { href: map, target: "_blank", rel: "noopener" }, "Directions"),
        b.can_cancel ? el("button", { type: "button", class: "ca-link", onclick: safe(async () => {
          if (!confirm("Cancel this booking? Your places go back to other visitors.")) return;
          await Rawi.post(`${API}/passport/bookings/${b.id}/cancel`, {});
          flash("Booking cancelled"); loadTickets(); load(true);
        }) }, "Cancel booking") : null)),
    el("div", { class: "ca-code" }, el("small", {}, b.status === "checked_in" ? "Checked in" : "Ticket"), el("b", {}, b.ticket_code)));
  return card;
}

// ---------------------------------------------------------------- the calendar

function eventCard(e) {
  const start = new Date(e.starts_at);
  const hours = Math.round(e.duration_minutes / 6) / 10;
  const card = el("article", { class: "ca-event" + (e.locked ? " locked" : ""), id: `event-${e.id}` },
    el("div", { class: "ca-date" }, el("small", {}, start.toLocaleDateString([], { weekday: "short" })),
      el("b", {}, String(start.getDate())), el("small", {}, start.toLocaleDateString([], { month: "short" }))),
    el("img", { class: "ca-art", src: MP.art(e.host), alt: "", loading: "lazy" }));
  const body = el("div", { class: "ca-body" },
    el("p", { class: "mp-tag" }, [TYPES[e.type], MP.label(e.area)].join(" · "),
      e.from_your_producers ? el("span", { class: "ca-yours" }, "From your producers") : null),
    el("h3", {}, e.title_en || e.title_ar),
    e.title_ar && e.title_en ? el("p", { class: "mp-ar", dir: "rtl", lang: "ar" }, e.title_ar) : null,
    el("p", { class: "mp-sub" }, "With ", el("a", { href: `/b/${e.host.id}` }, e.host.name_en || e.host.name_ar), ` · ${e.location_text}`),
    e.description_en ? el("p", { class: "mp-story" }, e.description_en) : null,
    el("ul", { class: "mp-facts" }, el("li", {}, `${timeFmt(start)} · ${hours} h`),
      e.family_friendly ? el("li", {}, "Family friendly") : null, e.min_age ? el("li", {}, `Age ${e.min_age}+`) : null,
      e.gives_stamp ? el("li", {}, "Earns a stamp") : null,
      e.accessibility_notes_en ? el("li", {}, e.accessibility_notes_en) : null));
  const foot = el("div", { class: "ca-foot" });
  body.append(foot);
  card.append(body);
  paintFoot(e, foot);
  return card;
}

function priceTag(e) {
  const off = Number(e.discount_percent) > 0 && Number(e.base_price_aed) > 0;
  return el("p", { class: "ca-price" }, off ? el("s", {}, aed(e.base_price_aed)) : null,
    el("b", {}, aed(e.your_price_aed)), Number(e.base_price_aed) > 0 ? el("small", {}, off ? " per person with your passport" : " per person") : null);
}

function paintFoot(e, foot) {
  const seats = e.seats_left === 0 ? "Fully booked" : e.seats_left <= 5 ? `Only ${e.seats_left} place${e.seats_left === 1 ? "" : "s"} left` : `${e.seats_left} places left`;
  const left = el("div", {}, priceTag(e), el("p", { class: "ca-seats" + (e.seats_left <= 5 ? " low" : "") }, seats));
  let action;
  if (e.my_booking) {
    action = el("p", { class: "ca-booked" }, "You're going · ", el("b", {}, e.my_booking.ticket_code));
  } else if (e.locked) {
    action = el("p", { class: "ca-lock" }, `For ${e.min_tier.name_en || e.min_tier.name_ar} and above: ${e.min_tier.min_stamps} stamps`);
  } else if (e.seats_left > 0 && !e.started) {
    action = el("button", { type: "button", class: "mp-btn" }, "Book");
    action.addEventListener("click", () => openBooking(e, foot));
  } else {
    action = null;
  }
  foot.replaceChildren(left, action || "");
}

function openBooking(e, foot) {
  const max = Math.min(10, e.seats_left);
  let n = 1;
  const total = el("b", {});
  const count = el("output", {}, "1");
  const paint = () => { count.textContent = String(n); total.textContent = aed(Number(e.your_price_aed) * n); };
  const step = (d) => el("button", { type: "button", class: "mp-save", "aria-label": d > 0 ? "One more person" : "One fewer person",
    onclick: () => { n = Math.max(1, Math.min(max, n + d)); paint(); } }, d > 0 ? "+" : "−");
  const name = el("input", { name: "name", maxlength: "100", placeholder: "So the host knows who's coming", autocomplete: "name" });
  const confirmBtn = el("button", { type: "submit", class: "mp-btn" }, "Confirm booking");
  const box = el("form", { class: "ca-book" },
    el("div", { class: "ca-book-row" }, el("span", {}, "People"), el("span", { class: "mp-qty" }, step(-1), count, step(1))),
    el("label", { class: "mp-field" }, el("span", {}, "Your name (optional)"), name),
    el("div", { class: "ca-book-row" }, el("span", {}, "Total ", total), el("span", {},
      el("button", { type: "button", class: "mp-save", onclick: () => paintFoot(e, foot) }, "Back"), " ", confirmBtn)));
  box.addEventListener("submit", safe(async (ev) => {
    ev.preventDefault();
    confirmBtn.disabled = true;
    try {
      const r = await Rawi.post(`${API}/events/${e.id}/bookings`, { party_size: n, name: name.value.trim() || null });
      e.my_booking = r; e.seats_left -= n;
      paintFoot(e, foot);
      flash(`Booked. Your ticket code is ${r.ticket_code}`);
      loadTickets();
    } finally { confirmBtn.disabled = false; }
  }));
  paint();
  foot.replaceChildren(box);
  name.focus();
}

async function load(reset) {
  if (reset) { state.page = 1; lastMonth = null; months.replaceChildren(); }
  const params = new URLSearchParams({ page: state.page, page_size: 20, ...range(state.when) });
  for (const k of ["interest", "type", "area"]) if (state[k]) params.set(k, state[k]);
  if (state.family) params.set("family", "true");
  const d = await Rawi.get(`${API}/calendar?${params}`);
  if (reset) paintPassport(d.passport);
  document.getElementById("count").textContent = d.total ? `${d.total} event${d.total === 1 ? "" : "s"} coming up` : "";
  if (reset && !d.items.length) months.append(el("p", { class: "mp-empty" }, "Nothing matches yet. Try another month or interest."));
  for (const e of d.items) {
    const start = new Date(e.starts_at);
    const key = `${start.getFullYear()}-${start.getMonth()}`;
    if (key !== lastMonth) {
      lastMonth = key;
      months.append(el("h3", { class: "ca-month" }, start.toLocaleDateString([], { month: "long", year: "numeric" }),
        el("small", {}, season(start))), el("div", { class: "ca-list" }));
    }
    months.lastElementChild.append(eventCard(e));
  }
  more.classList.toggle("hidden", state.page * d.page_size >= d.total);
}

more.addEventListener("click", safe(() => { state.page += 1; return load(false); }));
document.getElementById("filters").addEventListener("change", (ev) => {
  const f = ev.currentTarget;
  state.type = f.type.value; state.area = f.area.value; state.family = f.family.checked;
  safe(() => load(true))();
});

safe(async () => {
  const q = new URLSearchParams(location.search);
  if (q.get("demo")) flash("Demo passport loaded");
  chips("when", [["", "All upcoming"], ["weekend", "This weekend"], ["month", "Next 30 days"], ["season", "Next 3 months"]], "when");
  chips("interests", INTEREST_CHIPS, "interest");
  await Promise.all([load(true), loadTickets()]);
  const target = location.hash && document.querySelector(location.hash);
  if (target) target.scrollIntoView({ block: "center" });
})();
