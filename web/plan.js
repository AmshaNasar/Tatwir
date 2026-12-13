"use strict";

// Trip planner: the form, the day-by-day plan, swapping activities, sharing the plan as a link, booking it.
const API = "/api/v1/public";
const INTERESTS = [["heritage", "Heritage"], ["desert_nature", "Desert & nature"], ["farms_food", "Farms & food"],
                   ["crafts", "Crafts"], ["adventure", "Adventure"]];
const TYPES = { tour: "Tour", heritage_site: "Heritage site", farm_visit: "Farm visit", harvest: "Harvest day",
                workshop: "Workshop", seasonal_event: "Seasonal event", other: "Event" };
const SLOT_LABEL = { morning: "Morning", afternoon: "Afternoon", evening: "Evening" };
const tripForm = document.getElementById("trip");
const result = document.getElementById("result");
const counts = { adults: 2, seniors: 0 };
let kids = [];
let picked = new Set();
let plan = null;     // the last plan from the server
let swaps = {};      // "dayIndex.slot" -> activity key chosen instead

const aed = (v) => `${Number(v).toFixed(2)} AED`;
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function km(a, b) {
  const r = (x) => x * Math.PI / 180;
  const h = Math.sin(r(b.lat - a.lat) / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(r(b.lng - a.lng) / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(h));
}

// ---------------------------------------------------------------- the form

function stepper(key, min, max) {
  const box = tripForm.querySelector(`[data-n="${key}"]`);
  const out = el("output", {}, String(counts[key]));
  const btn = (d, label) => el("button", { type: "button", class: "mp-save", "aria-label": label,
    onclick: () => { counts[key] = Math.max(min, Math.min(max, counts[key] + d)); out.textContent = String(counts[key]); } }, d > 0 ? "+" : "−");
  box.replaceChildren(btn(-1, `Fewer ${key}`), out, btn(1, `More ${key}`));
}

function paintKids() {
  document.getElementById("kids").replaceChildren(...kids.map((age, i) => {
    const sel = el("select", { "aria-label": `Child ${i + 1} age` },
      ...Array.from({ length: 18 }, (_, a) => el("option", { value: String(a) }, a === 0 ? "under 1" : String(a))));
    sel.value = String(age);
    sel.addEventListener("change", () => { kids[i] = Number(sel.value); });
    return el("span", { class: "pl-kid" }, sel, el("button", { type: "button", class: "ca-link", "aria-label": `Remove child ${i + 1}`,
      onclick: () => { kids.splice(i, 1); paintKids(); } }, "×"));
  }));
}

function paintInterests() {
  document.getElementById("interests").replaceChildren(...INTERESTS.map(([v, label]) => {
    const on = picked.has(v);
    return el("button", { type: "button", class: "mp-chip" + (on ? " on" : ""), "aria-pressed": String(on),
      onclick: () => { on ? picked.delete(v) : picked.add(v); paintInterests(); } }, label);
  }));
}

function params() {
  const p = new URLSearchParams({ start: tripForm.start.value, days: tripForm.days.value, adults: counts.adults, seniors: counts.seniors });
  if (kids.length) p.set("children", kids.join(","));
  if (picked.size) p.set("interests", [...picked].join(","));
  if (tripForm.area.value) p.set("area", tripForm.area.value);
  if (tripForm.budget.value) p.set("budget", tripForm.budget.value);
  if (tripForm.accessible.checked) p.set("accessible", "true");
  return p;
}

function fillFrom(q) {
  tripForm.start.value = q.get("start");
  tripForm.days.value = q.get("days") || "2";
  counts.adults = Number(q.get("adults") || 2); counts.seniors = Number(q.get("seniors") || 0);
  kids = (q.get("children") || "").split(",").filter(Boolean).map(Number);
  picked = new Set((q.get("interests") || "").split(",").filter(Boolean));
  tripForm.area.value = q.get("area") || ""; tripForm.budget.value = q.get("budget") || "";
  tripForm.accessible.checked = q.get("accessible") === "true";
  swaps = Object.fromEntries(q.getAll("swap").map((s) => { const [k, v] = s.split("="); return [k, v]; }));
}

// ---------------------------------------------------------------- the plan

function chosen(di, s) {
  const key = swaps[`${di}.${s.slot}`];
  return (key && [s.activity, ...s.alternatives].find((a) => a && a.key === key)) || s.activity;
}

function activityCard(a, di, s, prev, fromBase) {
  const isEvent = a.kind === "event";
  const time = isEvent ? new Date(a.starts_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : `Open ${a.hours}`;
  const dist = prev ? km(prev, a) : null;
  const from = fromBase ? "from where you're staying" : "from your last stop";
  const travel = dist === null ? null : dist < 1 ? (fromBase ? "Close to where you're staying" : "Same place as your last stop")
    : `${dist.toFixed(0)} km, about ${Math.round(dist / 70 * 60 + 5)} min drive ${from}`;
  const options = [s.activity, ...s.alternatives].filter(Boolean);
  const swap = options.length > 1 ? el("label", { class: "pl-swap" }, el("span", {}, "Swap"),
    el("select", { onchange: (ev) => { swaps[`${di}.${s.slot}`] = ev.target.value; render(); } },
      ...options.map((o) => el("option", { value: o.key, selected: o.key === a.key }, `${o.title_en || o.title_ar}${o.kind === "event" ? " (event)" : ""}`)))) : null;
  return el("article", { class: "pl-act" + (isEvent ? " ev" : "") },
    el("img", { src: MP.art(isEvent ? a.host : a), alt: "", loading: "lazy" }),
    el("div", { class: "pl-act-body" },
      el("p", { class: "mp-tag" }, isEvent ? `${TYPES[a.type]} · ${time}` : `${MP.label(a.category)} · ${time}`),
      el("h4", {}, a.title_en || a.title_ar),
      el("p", { class: "mp-sub" }, isEvent ? el("span", {}, "With ", el("a", { href: `/b/${a.host.id}` }, a.host.name_en || a.host.name_ar), ` · ${a.location_text}`)
        : el("span", {}, el("a", { href: `/b/${a.id}` }, "Their page"), ` · ${a.location_text}. Free to visit; shop for dates, crafts and more.`)),
      isEvent && a.my_booking ? el("p", { class: "pl-cost" }, el("span", { class: "ca-booked" },
        `You've booked this for ${a.my_booking.party_size} · ${a.my_booking.ticket_code}`), ` ${aed(a.cost_aed)}`) : null,
      isEvent && !a.my_booking ? el("p", { class: "pl-cost" }, el("b", {}, aed(a.cost_aed)), ` for ${plan.party} (${aed(a.price_per_person_aed)} each`,
        Number(a.discount_percent) > 0 ? `, ${Number(a.discount_percent)}% passport discount` : "", ")",
        a.gives_stamp ? " · earns a stamp" : "") : null,
      a.access_note ? el("p", { class: "pl-access" }, `Access: ${a.access_note}`) : null,
      travel ? el("p", { class: "pl-travel" }, travel) : null,
      swap));
}

function render() {
  if (!plan) return;
  let total = 0, prev = plan.base_point, events = [];
  const dayCards = plan.days.map((d, di) => {
    const date = new Date(d.date + "T00:00:00");
    if (plan.base_point) prev = plan.base_point;
    const slots = d.slots.map((s) => {
      const a = chosen(di, s);
      if (!a) {
        return el("div", { class: "pl-slot" }, el("h3", {}, SLOT_LABEL[s.slot]),
          el("p", { class: "pl-free" }, s.slot === "evening" ? "Free evening: dinner with a local family kitchen, or rest after the drive."
            : "Free time: nothing listed is open then. ", el("a", { href: "/producers?category=food" }, "Find a family kitchen")));
      }
      total += Number(a.cost_aed);
      if (a.kind === "event" && !a.my_booking) events.push(a);
      const card = activityCard(a, di, s, prev, prev === plan.base_point);
      prev = a;
      return el("div", { class: "pl-slot" }, el("h3", {}, SLOT_LABEL[s.slot]), card);
    });
    return el("section", { class: "pl-day" },
      el("h2", {}, `Day ${di + 1}`, el("small", {}, date.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" }))),
      ...slots);
  });
  const over = plan.budget_aed !== null && total > Number(plan.budget_aed);
  const share = el("button", { type: "button", class: "mp-save", onclick: safe(async () => {
    await navigator.clipboard.writeText(location.href); flash("Link copied. Send it to your family.");
  }) }, "Copy link to share");
  const bookAll = events.length ? el("button", { type: "button", class: "mp-btn", onclick: safe(() => bookEvents(events)) },
    `Book ${events.length === 1 ? "the event" : `all ${events.length} events`} for ${plan.party}`) : null;
  const t = plan.passport.tier;
  result.replaceChildren(
    el("div", { class: "pl-summary" },
      el("div", {}, el("h2", {}, `Your ${plan.days.length}-day plan`),
        el("p", { class: "mp-sub" }, `${plan.party} ${plan.party === 1 ? "person" : "people"}`,
          plan.youngest !== null ? ` · youngest is ${plan.youngest}` : "",
          ` · tickets ${aed(total)}`, plan.budget_aed !== null ? (over ? ` · over your ${aed(plan.budget_aed)} budget` : ` · within your ${aed(plan.budget_aed)} budget`) : "",
          t && Number(t.discount_percent) > 0 ? ` · ${t.name_en} prices` : ""),
        plan.events_found === 0 ? el("p", { class: "mp-sub" }, "No events fit these dates, so this plan visits farms and workshops. ",
          el("a", { href: "/calendar" }, "See what's on other days")) : null),
      el("div", { class: "pl-actions" }, share, bookAll)),
    ...dayCards);
  result.classList.remove("hidden");
  const q = params();
  for (const [k, v] of Object.entries(swaps)) q.append("swap", `${k}=${v}`);
  history.replaceState(null, "", `/plan?${q}`);
}

async function bookEvents(events) {
  if (!confirm(`Book ${events.length} event${events.length === 1 ? "" : "s"} for ${plan.party} people?`)) return;
  const ok = [], failed = [];
  for (const e of events) {
    try {
      const r = await Rawi.post(`${API}/events/${e.id}/bookings`, { party_size: plan.party });
      ok.push(r.ticket_code);
    } catch (err) {
      failed.push(e.title_en || e.title_ar);
    }
  }
  flash(ok.length ? `Booked: ${ok.join(", ")}. Your tickets are on the What's on page.` : "Nothing was booked.");
  if (failed.length) flash(`Couldn't book: ${failed.join(", ")}`, true);
  await make();
}

async function make() {
  if (!tripForm.start.value) { flash("Pick your first day", true); return; }
  plan = await Rawi.get(`${API}/planner?${params()}`);
  render();
  result.scrollIntoView({ behavior: "smooth", block: "start" });
}

tripForm.addEventListener("submit", safe(async (ev) => { ev.preventDefault(); swaps = {}; await make(); }));
document.getElementById("add-kid").addEventListener("click", () => { if (kids.length < 8) { kids.push(8); paintKids(); } });

const q = new URLSearchParams(location.search);
if (q.get("start")) {
  fillFrom(q);
} else {
  const sat = new Date(); sat.setDate(sat.getDate() + ((6 - sat.getDay() + 7) % 7 || 7));
  tripForm.start.value = iso(sat);
}
stepper("adults", 1, 10); stepper("seniors", 0, 10); paintKids(); paintInterests();
if (q.get("start")) safe(make)();
