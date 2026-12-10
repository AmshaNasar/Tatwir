"use strict";

// A producer's page: their story, what they sell, ordering from home, and the young creators' stories.
// Works as /b/{id} or /b.html?id={id}. ?stamped=new|again comes from scanning the stall QR (/s/{token}).
const params = new URLSearchParams(location.search);
const bizId = params.get("id") || location.pathname.split("/").filter(Boolean)[1];

safe(async () => {
  const [data, pass] = await Promise.all([
    Rawi.get(`/api/v1/public/businesses/${encodeURIComponent(bizId)}`),
    Rawi.get("/api/v1/public/passport"),
  ]);
  const b = data.business;
  document.title = `Rawi · ${b.name_en || b.name_ar}`;
  const saved = pass.producers.some((p) => p.id === b.id);

  // ---- stamp banner (after scanning the stall's QR)
  let banner = null;
  const stamped = params.get("stamped");
  if (stamped) {
    const t = pass.tier, n = pass.next_tier;
    banner = el("section", { class: "mp-stamp", role: "status" },
      el("span", { class: "mp-stamp-mark", "aria-hidden": "true" }, "✓"),
      el("div", {},
        el("b", {}, stamped === "new" ? "Stamp collected!" : "You already have this stamp."),
        el("p", {}, `${b.name_en || b.name_ar} is saved to your producers, so you can find them and order again after the festival.`),
        el("p", { class: "mp-sub" }, `${pass.stamps} stamp${pass.stamps === 1 ? "" : "s"}`,
          t ? ` · ${MP.levelText(t)}` : "",
          n ? ` · ${n.min_stamps - pass.stamps} more to ${n.name_en || n.name_ar}` : "")));
    history.replaceState(null, "", location.pathname);
  }

  // ---- header
  const save = el("button", { type: "button", class: "mp-save" });
  MP.paintSave(save, saved);
  save.addEventListener("click", safe(() => MP.toggleSave(b, save)));
  const socials = [["instagram_url", "Instagram"], ["tiktok_url", "TikTok"], ["snapchat_url", "Snapchat"]]
    .filter(([k]) => b[k]).map(([k, label]) => el("a", { href: b[k], target: "_blank", rel: "noopener noreferrer" }, label));
  const head = el("section", { class: "mp-profile" },
    el("div", { class: "mp-profile-art" }, el("img", { src: MP.art(b), alt: "" })),
    el("div", { class: "mp-profile-body" },
      el("p", { class: "mp-tag" }, [MP.label(b.category), MP.label(b.area)].filter(Boolean).join(" · ")),
      el("h1", {}, b.name_en || b.name_ar),
      b.name_en && b.name_ar ? el("p", { class: "mp-ar mp-ar-lg", dir: "rtl", lang: "ar" }, b.name_ar) : null,
      b.story_en ? el("p", { class: "mp-story-full" }, b.story_en) : null,
      b.story_ar ? el("p", { class: "mp-story-full", dir: "rtl", lang: "ar" }, b.story_ar) : null,
      el("ul", { class: "mp-facts" },
        b.address_text ? el("li", {}, b.address_text) : null,
        b.welcomes_visitors ? el("li", {}, "Welcomes visitors") : null,
        b.rating_count ? el("li", {}, `★ ${b.rating_avg} from ${b.rating_count} creator rating${b.rating_count === 1 ? "" : "s"}`) : null),
      el("div", { class: "mp-card-foot" },
        data.products.length ? el("a", { class: "mp-btn", href: "#order" }, "Order from home") : null,
        save, ...socials)));

  // ---- products + order
  const qty = {};
  const totalEl = el("b", {}, "0.00 AED");
  const priceOf = Object.fromEntries(data.products.map((p) => [p.id, Number(p.price_aed)]));
  const recalc = () => {
    const total = Object.entries(qty).reduce((s, [id, q]) => s + q * priceOf[id], 0);
    totalEl.textContent = `${total.toFixed(2)} AED`;
  };
  const productCard = (p) => {
    const input = el("input", { type: "number", min: 0, max: 100, value: 0, inputmode: "numeric",
                                "aria-label": `Quantity of ${p.name_en || p.name_ar}` });
    const set = (v) => { const n = Math.max(0, Math.min(100, v | 0)); input.value = n; qty[p.id] = n; recalc(); };
    input.addEventListener("input", () => set(Number(input.value)));
    const minus = el("button", { type: "button", class: "secondary", "aria-label": "One less" }, "−");
    const plus = el("button", { type: "button", "aria-label": "One more" }, "+");
    minus.addEventListener("click", () => set(Number(input.value) - 1));
    plus.addEventListener("click", () => set(Number(input.value) + 1));
    return el("article", { class: "mp-product" },
      p.image_url ? el("img", { src: p.image_url, alt: "" }) : null,
      el("div", {},
        el("h3", {}, p.name_en || p.name_ar),
        p.name_en && p.name_ar ? el("p", { class: "mp-ar", dir: "rtl", lang: "ar" }, p.name_ar) : null,
        p.description_en ? el("p", { class: "mp-sub" }, p.description_en) : null,
        el("p", { class: "mp-price" }, MP.price(p))),
      el("div", { class: "mp-qty" }, minus, input, plus));
  };

  let order = null;
  if (data.products.length) {
    const result = el("div");
    const orderForm = form([["customer_name", "Your name"], ["customer_phone", "Your phone (e.g. +971 50 123 4567)"],
                            ["channel", "How would you like it?", "select", ["whatsapp", "pickup", "in_person"]],
                            ["creator_code", "Creator code (optional)"]],
      "Place order", async (d) => {
        const items = Object.entries(qty).filter(([, q]) => q > 0).map(([product_id, q]) => ({ product_id, qty: q }));
        if (!items.length) throw new Error("Choose at least one product.");
        const r = await Rawi.post(`/api/v1/public/businesses/${encodeURIComponent(bizId)}/orders`, { ...d, items });
        result.replaceChildren(el("div", { class: "mp-done", role: "status" },
          el("b", {}, `Order ${r.reference} sent · ${r.total_aed} AED`),
          el("p", {}, `${b.name_en || b.name_ar} will confirm it with you.`),
          r.whatsapp_url ? el("a", { class: "mp-btn", href: r.whatsapp_url, target: "_blank", rel: "noopener noreferrer" },
            "Send it on WhatsApp") : null));
        if (!save.classList.contains("on")) await MP.toggleSave(b, save);
      });
    order = el("section", { class: "mp-section", id: "order" },
      el("h2", {}, "Order from home"),
      el("p", { class: "mp-sub" }, "Choose what you'd like. The order goes straight to the family, and you confirm the details with them on WhatsApp."),
      el("div", { class: "mp-products-grid" }, data.products.map(productCard)),
      el("p", { class: "mp-total" }, "Total ", totalEl),
      orderForm, result);
  }

  // ---- heritage stories (story-session notes the students chose to share)
  const heritage = data.stories.length ? el("section", { class: "mp-section", id: "stories" },
    el("h2", {}, "Stories from this family"),
    el("p", { class: "mp-sub" }, "What young creators learned when they sat down with the family, in their own words."),
    el("div", { class: "st-list" }, data.stories.map((s) => MP.storyCard(s, false))),
    el("p", {}, el("a", { href: "/stories" }, "More Stories of Al Dhafra →"))) : null;

  // ---- creators' posts
  const stories = el("section", { class: "mp-section" },
    el("h2", {}, "Their story, told by young people of Al Dhafra"),
    data.content_posts.length
      ? el("div", { class: "mp-posts" }, data.content_posts.map((p) =>
          el("a", { class: "mp-post-card", href: p.url, target: "_blank", rel: "noopener noreferrer" },
            el("small", {}, `${MP.label(p.platform)} · by ${p.creator_first_name}`),
            el("p", {}, p.caption_en || p.caption_ar || "Watch the story"))))
      : el("p", { class: "mp-sub" }, "No stories yet. Local students will be telling this family's story soon."));

  // ---- year-round visits with this producer (booked on the calendar page)
  const cal = await Rawi.get(`/api/v1/public/calendar?business_id=${encodeURIComponent(b.id)}&page_size=6`);
  const visits = cal.items.length ? el("section", { class: "mp-section", id: "visits" },
    el("h2", {}, "Visit them"),
    el("p", { class: "mp-sub" }, "Book a visit with your passport discount. Checking in adds a stamp."),
    el("ul", { class: "ca-mini" }, cal.items.map((e) => el("li", {},
      el("a", { href: `/calendar#event-${e.id}` },
        el("b", {}, new Date(e.starts_at).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })),
        el("span", {}, e.title_en || e.title_ar),
        el("small", {}, Number(e.your_price_aed) === 0 ? "Free" : `${e.your_price_aed} AED`,
          e.my_booking ? " · You're going" : e.seats_left === 0 ? " · Fully booked" : ""))))),
    el("p", {}, el("a", { href: "/calendar" }, "Everything on across Al Dhafra →"))) : null;

  document.getElementById("page").replaceChildren(...[banner, head, visits, heritage, order, stories].filter(Boolean));
  if (location.hash === "#stories") document.getElementById("stories")?.scrollIntoView();
})();
