"use strict";

// The Al Dhafra map: upcoming events (at the visitor's price) and producers, with the visitor's own businesses
// highlighted. Pins and the list share one filter state; clicking a list item opens its pin.
const TYPES = { tour: "Tour", heritage_site: "Heritage site", farm_visit: "Farm visit", harvest: "Harvest day",
                workshop: "Workshop", seasonal_event: "Seasonal event", other: "Event" };
const INTERESTS = [["", "All interests"], ["heritage", "Heritage"], ["desert_nature", "Desert & nature"],
                   ["farms_food", "Farms & food"], ["crafts", "Crafts"], ["family", "Family"]];
// What a producer offers, for the interest filter.
const CAT_INTERESTS = { date_grower: ["farms_food"], farm: ["farms_food", "family"], food: ["farms_food"],
                        crafts: ["crafts", "heritage"], tour_guide: ["desert_nature", "heritage"],
                        experience: ["desert_nature", "heritage", "family"], family_business: ["heritage"], other: [] };
const DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
const state = { show: "all", interest: "", when: "", from: "", to: "" };
let data = null;
let pins = [];

const map = L.map("map", { scrollWheelZoom: true }).setView([23.4, 53.3], 8);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 18, attribution: "© OpenStreetMap contributors",
}).addTo(map);
const layer = L.layerGroup().addTo(map);

const aed = (v) => Number(v) === 0 ? "Free" : `${Number(v).toFixed(2)} AED`;
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const when = (s) => new Date(s).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const directions = (p) => `https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}`;

function todayHours(p) {
  const h = p.opening_hours && p.opening_hours[DAYS[new Date().getDay()]];
  if (!h) return null;
  return h.length ? "Open today " + h.map((s) => `${s.open}–${s.close}`).join(", ") : "Closed today";
}

function range() {
  if (state.from || state.to) return { from: state.from, to: state.to };
  const now = new Date(), end = new Date(now);
  if (state.when === "weekend") {
    const sat = new Date(now); sat.setDate(now.getDate() + ((6 - now.getDay() + 7) % 7));
    const sun = new Date(sat); sun.setDate(sat.getDate() + 1);
    return now.getDay() === 0 ? { from: iso(now), to: iso(now) } : { from: iso(sat), to: iso(sun) };
  }
  if (state.when === "month") { end.setDate(now.getDate() + 30); return { to: iso(end) }; }
  if (state.when === "season") { end.setDate(now.getDate() + 90); return { to: iso(end) }; }
  return {};
}

// ---------------------------------------------------------------- popups (built as DOM, never HTML strings)

function eventPopup(e) {
  const off = Number(e.discount_percent) > 0 && Number(e.base_price_aed) > 0;
  return el("div", { class: "mx-pop" },
    el("img", { src: MP.art(e.host), alt: "" }),
    el("p", { class: "mp-tag" }, `${TYPES[e.type]} · ${MP.label(e.area)}`),
    el("h3", {}, e.title_en || e.title_ar),
    el("p", {}, when(e.starts_at), " · with ", el("a", { href: `/b/${e.host.id}` }, e.host.name_en || e.host.name_ar)),
    el("p", { class: "ca-price" }, off ? el("s", {}, aed(e.base_price_aed)) : null, el("b", {}, aed(e.your_price_aed)),
      Number(e.base_price_aed) > 0 ? el("small", {}, " per person") : null),
    el("p", { class: "mx-small" }, [e.seats_left ? `${e.seats_left} places left` : "Fully booked",
      e.family_friendly ? "family friendly" : null, e.gives_stamp ? "earns a stamp" : null].filter(Boolean).join(" · ")),
    e.locked ? el("p", { class: "ca-lock" }, `For ${e.min_tier.name_en} and above`) : null,
    el("p", { class: "mx-actions" },
      e.my_booking ? el("span", { class: "ca-booked" }, `You're going · ${e.my_booking.ticket_code}`)
        : el("a", { class: "mp-btn", href: `/calendar#event-${e.id}` }, e.locked || !e.seats_left ? "Details" : "Book"),
      el("a", { href: directions(e), target: "_blank", rel: "noopener" }, "Directions")));
}

function producerPopup(p) {
  const hours = todayHours(p);
  return el("div", { class: "mx-pop" },
    el("img", { src: MP.art(p), alt: "" }),
    el("p", { class: "mp-tag" }, `${MP.label(p.category)} · ${MP.label(p.area)}`,
      p.yours ? el("span", { class: "ca-yours" }, "Yours") : null),
    el("h3", {}, p.name_en || p.name_ar),
    p.story_en ? el("p", { class: "mp-story" }, p.story_en) : null,
    el("p", { class: "mx-small" }, [p.welcomes_visitors ? "Welcomes visitors" : "Order from home", hours].filter(Boolean).join(" · ")),
    p.next_event ? el("p", {}, "Next: ", el("a", { href: `/calendar#event-${p.next_event.id}` },
      `${p.next_event.title_en || p.next_event.title_ar}, ${when(p.next_event.starts_at)}`)) : null,
    el("p", { class: "mx-actions" }, el("a", { class: "mp-btn", href: `/b/${p.id}` }, "Visit their page"),
      p.welcomes_visitors ? el("a", { href: directions(p), target: "_blank", rel: "noopener" }, "Directions") : null));
}

// ---------------------------------------------------------------- pins and list

function icon(kind, yours) {
  return L.divIcon({ className: `mx-pin ${kind}${yours ? " yours" : ""}`, iconSize: [22, 22], iconAnchor: [11, 11],
                     popupAnchor: [0, -10], html: "" });
}

function visible() {
  const showEvents = state.show === "all" || state.show === "events";
  const showProducers = state.show === "all" || state.show === "producers" || state.show === "yours";
  const ev = showEvents ? data.events.filter((e) => !state.interest || e.interests.includes(state.interest)
    || (state.interest === "family" && e.family_friendly)) : [];
  const pr = showProducers ? data.producers.filter((p) => (state.show !== "yours" || p.yours)
    && (!state.interest || (CAT_INTERESTS[p.category] || []).includes(state.interest))) : [];
  return { ev, pr };
}

function paint() {
  layer.clearLayers();
  pins = [];
  const { ev, pr } = visible();
  const items = [];
  // Events at the same place as their host are nudged apart so both pins stay clickable.
  const seen = new Map();
  const spot = (lat, lng) => {
    const k = `${(+lat).toFixed(4)},${(+lng).toFixed(4)}`;
    const n = seen.get(k) || 0; seen.set(k, n + 1);
    return [+lat + n * 0.004, +lng + n * 0.004];
  };
  for (const p of pr) {
    const m = L.marker(spot(p.lat, p.lng), { icon: icon("pr", p.yours), title: p.name_en || p.name_ar, riseOnHover: true })
      .bindPopup(() => producerPopup(p), { maxWidth: 280 });
    layer.addLayer(m);
    items.push({ m, label: p.name_en || p.name_ar, sub: `${MP.label(p.category)} · ${MP.label(p.area)}${p.yours ? " · yours" : ""}`,
                 kind: "pr", yours: p.yours });
  }
  for (const e of ev) {
    const m = L.marker(spot(e.lat, e.lng), { icon: icon("ev", e.from_your_producers), title: e.title_en || e.title_ar, riseOnHover: true })
      .bindPopup(() => eventPopup(e), { maxWidth: 280 });
    layer.addLayer(m);
    items.push({ m, label: e.title_en || e.title_ar, sub: `${when(e.starts_at)} · ${aed(e.your_price_aed)}`, kind: "ev",
                 yours: e.from_your_producers, at: e.starts_at });
  }
  pins = items.map((i) => i.m);
  document.getElementById("count").textContent = `${ev.length} event${ev.length === 1 ? "" : "s"} · ${pr.length} producer${pr.length === 1 ? "" : "s"}`;
  items.sort((a, b) => (a.kind === b.kind ? (a.at || a.label).localeCompare(b.at || b.label) : a.kind === "ev" ? -1 : 1));
  document.getElementById("list").replaceChildren(...items.map((i) => {
    const b = el("button", { type: "button", class: "mx-item" }, el("i", { class: `mx-dot ${i.kind}${i.yours ? " yours" : ""}` }),
      el("span", {}, el("b", {}, i.label), el("small", {}, i.sub)));
    b.addEventListener("click", () => {
      map.flyTo(i.m.getLatLng(), Math.max(map.getZoom(), 12), { duration: .6 });
      map.once("moveend", () => i.m.openPopup());
      if (window.matchMedia("(max-width: 900px)").matches) document.getElementById("map").scrollIntoView({ behavior: "smooth" });
    });
    return el("li", {}, b);
  }));
  if (pins.length) map.fitBounds(L.featureGroup(pins).getBounds().pad(0.15), { maxZoom: 11 });
}

function chips(id, options, key, after) {
  const box = document.getElementById(id);
  box.replaceChildren(...options.map(([v, label]) => {
    const b = el("button", { type: "button", class: "mp-chip" + (state[key] === v ? " on" : ""), "aria-pressed": String(state[key] === v) }, label);
    b.addEventListener("click", () => { state[key] = v; chips(id, options, key, after); after(); });
    return b;
  }));
}

const load = safe(async () => {
  const q = new URLSearchParams(Object.entries(range()).filter(([, v]) => v));
  data = await Rawi.get(`/api/v1/public/map${q.size ? "?" + q : ""}`);
  const t = data.passport.tier;
  document.getElementById("level").textContent = data.passport.stamps
    ? `${data.passport.stamps} stamps · ${MP.levelText(t)}` : "Scan stalls at Liwa Festival to unlock discounts.";
  paint();
});

chips("show", [["all", "Everything"], ["events", "Events"], ["producers", "Producers"], ["yours", "Your businesses"]], "show", paint);
chips("interests", INTERESTS, "interest", paint);
const whenOpts = [["", "All upcoming"], ["weekend", "This weekend"], ["month", "Next 30 days"], ["season", "Next 3 months"]];
const clearTrip = () => { const f = document.getElementById("trip"); f.from.value = ""; f.to.value = ""; state.from = state.to = ""; };
chips("when", whenOpts, "when", () => { clearTrip(); load(); });
document.getElementById("trip").addEventListener("change", (ev) => {
  const f = ev.currentTarget;
  state.from = f.from.value; state.to = f.to.value;
  if (state.from || state.to) { state.when = "-"; chips("when", whenOpts, "when", () => { clearTrip(); load(); }); }
  load();
});
load();
