"use strict";

// Stories of Al Dhafra: public heritage notes from story sessions. Uses MP from producers.js.
const state = { q: "", area: "", topic: "", page: 1 };
const list = document.getElementById("list");
const more = document.getElementById("more");
const chips = document.getElementById("chips");
let chipsBuilt = false;

function buildChips(counts) {
  chipsBuilt = true;
  const topics = [["", "All topics"], ...Object.keys(MP.TOPICS).filter((t) => counts[t]).map((t) => [t, `${MP.TOPICS[t]} · ${counts[t]}`])];
  for (const [value, text] of topics) {
    const chip = el("button", { type: "button", class: "mp-chip" + (value === state.topic ? " on" : ""),
                                "aria-pressed": value === state.topic ? "true" : "false" }, text);
    chip.addEventListener("click", safe(async () => {
      chips.querySelectorAll(".mp-chip").forEach((c) => { c.classList.remove("on"); c.setAttribute("aria-pressed", "false"); });
      chip.classList.add("on"); chip.setAttribute("aria-pressed", "true");
      state.topic = value; state.page = 1; await load(false);
    }));
    chips.append(chip);
  }
}

async function load(append) {
  const p = new URLSearchParams({ page: state.page, page_size: 10 });
  for (const k of ["q", "area", "topic"]) if (state[k]) p.set(k, state[k]);
  const data = await Rawi.get(`/api/v1/public/stories?${p}`);
  if (!chipsBuilt) buildChips(data.topics);
  const cards = data.items.map((s) => MP.storyCard(s, true));
  if (append) list.append(...cards); else list.replaceChildren(...cards);
  if (!append && !data.items.length) list.replaceChildren(el("p", { class: "mp-empty" }, "No stories match that yet."));
  document.getElementById("count").textContent =
    data.total ? `${data.total} stor${data.total === 1 ? "y" : "ies"} recorded by young creators` : "";
  more.classList.toggle("hidden", data.page * data.page_size >= data.total);
}

const search = document.getElementById("search");
let timer = null;
const refilter = safe(async () => {
  state.q = search.elements.q.value.trim(); state.area = search.elements.area.value; state.page = 1;
  await load(false);
});
search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(refilter, 250); });
search.addEventListener("change", refilter);
search.addEventListener("submit", (e) => { e.preventDefault(); refilter(); });
more.addEventListener("click", safe(async () => { state.page += 1; await load(true); }));

const t = new URLSearchParams(location.search).get("topic");
if (t && MP.TOPICS[t]) state.topic = t;
safe(() => load(false))();
