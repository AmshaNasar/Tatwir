"use strict";

// Shared by producers.js and b.js: labels and the fallback picture for a producer with no photo.
const MP = {
  CATEGORIES: [["", "All"], ["date_grower", "Date growers"], ["farm", "Farms"], ["food", "Food & kitchens"],
               ["crafts", "Crafts"], ["family_business", "Family businesses"], ["tour_guide", "Tour guides"],
               ["experience", "Experiences"], ["other", "Other"]],
  TOPICS: { farming: "Farming", dates: "Dates", water: "Water & falaj", crafts: "Crafts",
            family_history: "Family history", camels: "Camels", falconry: "Falconry", food: "Food", other: "Other" },
  // A heritage story card. withBusiness: show which producer it's about (on the Stories page).
  storyCard(s, withBusiness) {
    const told = new Date(s.told_on + "T00:00:00").toLocaleDateString([], { month: "long", year: "numeric" });
    return el("article", { class: "st-card" },
      withBusiness ? el("a", { class: "st-biz", href: `/b/${s.business.id}` },
        el("img", { src: MP.art(s.business), alt: "" }),
        el("span", {}, el("b", {}, s.business.name_en || s.business.name_ar),
          el("small", {}, [MP.label(s.business.category), MP.label(s.business.area)].filter(Boolean).join(" · ")))) : null,
      s.notes_en ? el("blockquote", { class: "st-quote" }, s.notes_en) : null,
      s.notes_ar ? el("blockquote", { class: "st-quote st-quote-ar", dir: "rtl", lang: "ar" }, s.notes_ar) : null,
      el("footer", { class: "st-foot" },
        el("span", {}, `Recorded by ${s.creator_first_name} · ${told}`),
        el("span", { class: "st-topics" }, s.heritage_topics.map((t) => el("i", {}, MP.TOPICS[t] || MP.label(t))))));
  },
  label(v) { return v ? v.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ") : ""; },
  art(b) {
    if (b.cover_url) return b.cover_url;
    if (b.logo_url) return b.logo_url;
    const byCat = { farm: "ch-farms", date_grower: "ch-farms", crafts: "ch-crafts", tour_guide: "ch-desert",
                    experience: "ch-desert", food: "ch-stories", family_business: "ch-stories" };
    return `/img/${byCat[b.category] || "ch-festival"}.jpg`;
  },
  levelText(t) {
    const off = Number(t.discount_percent);
    return `${t.name_en || t.name_ar}${off > 0 ? ` · ${off}% off events` : ""}`;
  },
  price(p) { return `${p.price_aed} AED${p.unit ? " / " + p.unit : ""}`; },
  async toggleSave(b, btn, onChange) {
    const saving = !btn.classList.contains("on");
    await Rawi.call(saving ? "POST" : "DELETE", `/api/v1/public/passport/saved/${encodeURIComponent(b.id)}`);
    MP.paintSave(btn, saving);
    if (onChange) onChange(saving);
  },
  paintSave(btn, on) {
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.textContent = on ? "♥ Saved" : "♡ Save";
  },
};

if (document.getElementById("grid")) {
  const state = { q: "", area: "", category: "", visitors_welcome: false, page: 1 };
  const grid = document.getElementById("grid");
  const more = document.getElementById("more");

  function card(b) {
    const href = `/b/${b.id}`;
    const save = el("button", { type: "button", class: "mp-save", "aria-pressed": "false" });
    MP.paintSave(save, b.saved);
    save.addEventListener("click", safe(() => MP.toggleSave(b, save, loadMine)));
    const post = b.latest_post;
    return el("article", { class: "mp-card" },
      el("a", { class: "mp-card-art", href, tabindex: "-1", "aria-hidden": "true" },
        el("img", { src: MP.art(b), alt: "", loading: "lazy" })),
      el("div", { class: "mp-card-body" },
        el("p", { class: "mp-tag" }, [MP.label(b.category), MP.label(b.area)].filter(Boolean).join(" · ")),
        el("h3", {}, el("a", { href }, b.name_en || b.name_ar)),
        b.name_en && b.name_ar ? el("p", { class: "mp-ar", dir: "rtl", lang: "ar" }, b.name_ar) : null,
        el("p", { class: "mp-story" }, b.story_en || b.story_ar || ""),
        b.products.length ? el("ul", { class: "mp-products" },
          b.products.map((p) => el("li", {}, el("span", {}, p.name_en || p.name_ar), el("b", {}, MP.price(p)))),
          b.product_count > b.products.length ? el("li", { class: "mp-more-products" }, `+ ${b.product_count - b.products.length} more`) : null)
          : el("p", { class: "mp-sub" }, "Visits and experiences. See their page for details."),
        b.story_count ? el("a", { class: "mp-heritage", href: `/b/${b.id}#stories` },
          `${b.story_count} heritage stor${b.story_count === 1 ? "y" : "ies"} recorded`) : null,
        post ? el("p", { class: "mp-post" }, `Latest post by ${post.creator_first_name} on ${MP.label(post.platform)}`) : null,
        el("div", { class: "mp-card-foot" },
          el("a", { class: "mp-btn", href }, b.product_count ? "Order from home" : "See their page"),
          save)));
  }

  async function load(append) {
    const p = new URLSearchParams({ page: state.page, page_size: 12 });
    if (state.q) p.set("q", state.q);
    if (state.area) p.set("area", state.area);
    if (state.category) p.set("category", state.category);
    if (state.visitors_welcome) p.set("visitors_welcome", "true");
    const data = await Rawi.get(`/api/v1/public/producers?${p}`);
    const cards = data.items.map(card);
    if (append) grid.append(...cards); else grid.replaceChildren(...cards);
    if (!append && !data.items.length) {
      grid.replaceChildren(el("p", { class: "mp-empty" }, "No producers match that yet. Try another word or area."));
    }
    document.getElementById("count").textContent =
      data.total ? `${data.total} producer${data.total === 1 ? "" : "s"} in Al Dhafra` : "";
    more.classList.toggle("hidden", data.page * data.page_size >= data.total);
  }

  async function loadMine() {
    const d = await Rawi.get("/api/v1/public/passport");
    const box = document.getElementById("mine");
    box.classList.toggle("hidden", !d.producers.length);
    if (!d.producers.length) return;
    const stamped = d.producers.filter((p) => p.stamped_at).length;
    document.getElementById("mine-sub").textContent =
      `${d.producers.length} saved${stamped ? `, ${stamped} met at the festival` : ""}. Order again any time.`;
    const t = d.tier, n = d.next_tier;
    document.getElementById("passport").replaceChildren(
      el("span", { class: "mp-stamps" }, el("b", {}, String(d.stamps)), d.stamps === 1 ? " stamp" : " stamps"),
      t ? el("span", { class: "mp-level" }, MP.levelText(t)) : null,
      n ? el("span", { class: "mp-next" }, `${n.min_stamps - d.stamps} more to ${n.name_en || n.name_ar}`) : null);
    document.getElementById("mine-list").replaceChildren(...d.producers.map((b) =>
      el("a", { class: "mp-mini", href: `/b/${b.id}` },
        el("img", { src: MP.art(b), alt: "" }),
        el("span", {}, el("b", {}, b.name_en || b.name_ar),
          el("small", {}, b.stamped_at ? "Met at the festival" : "Saved"),
          b.latest_post ? el("small", { class: "mp-new" }, `New story by ${b.latest_post.creator_first_name}`) : null))));
  }

  // category chips
  const chips = document.getElementById("chips");
  for (const [value, text] of MP.CATEGORIES) {
    const chip = el("button", { type: "button", class: "mp-chip" + (value === "" ? " on" : ""), "aria-pressed": value === "" ? "true" : "false" }, text);
    chip.addEventListener("click", safe(async () => {
      chips.querySelectorAll(".mp-chip").forEach((c) => { c.classList.remove("on"); c.setAttribute("aria-pressed", "false"); });
      chip.classList.add("on"); chip.setAttribute("aria-pressed", "true");
      state.category = value; state.page = 1; await load(false);
    }));
    chips.append(chip);
  }

  const search = document.getElementById("search");
  let timer = null;
  const refilter = safe(async () => {
    state.q = search.elements.q.value.trim();
    state.area = search.elements.area.value;
    state.visitors_welcome = search.elements.visitors_welcome.checked;
    state.page = 1;
    await load(false);
  });
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(refilter, 250); });
  search.addEventListener("change", refilter);
  search.addEventListener("submit", (e) => { e.preventDefault(); refilter(); });
  more.addEventListener("click", safe(async () => { state.page += 1; await load(true); }));

  const params = new URLSearchParams(location.search);
  if (params.get("q")) { search.elements.q.value = params.get("q"); state.q = params.get("q"); }
  const cat = params.get("category");
  if (cat && MP.CATEGORIES.some(([v]) => v === cat)) {
    state.category = cat;
    chips.querySelectorAll(".mp-chip").forEach((c, i) => {
      const on = MP.CATEGORIES[i][0] === cat; c.classList.toggle("on", on); c.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  if (params.get("scan") === "expired") {
    flash("That stall code has already changed. Scan the code on the stall's screen again to collect your stamp.", true);
  }
  safe(async () => { await Promise.all([load(false), loadMine()]); })();
}
