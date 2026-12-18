/*
 * ScrapePilot DOM analyzer.
 *
 * Injected into a loaded page. It:
 *   1. Finds groups of repeated sibling items (product cards, articles, rows, images...).
 *   2. Builds stable CSS selectors for the items and likely fields.
 *   3. Extracts rows with those selectors.
 *   4. Detects a likely "next page" link.
 *
 * Everything here is deterministic: no external services and no LLM calls.
 */
(() => {
  "use strict";
  if (window.__scrapepilot) return;

  const SKIP_TAGS = new Set([
    "script", "style", "noscript", "template", "svg", "path", "head", "meta", "link",
    "br", "hr", "iframe", "option", "optgroup", "select", "input", "textarea", "button",
    "canvas", "video", "audio", "source", "track", "embed", "object", "param", "map", "area",
  ]);

  const CHROME_SELECTOR = [
    "nav", "header", "footer", "aside",
    "[role='navigation']", "[role='banner']", "[role='contentinfo']", "[role='menu']",
    "[role='menubar']", "[role='tablist']", "[role='search']",
    "[class*='navbar']", "[class*='nav-menu']", "[class*='main-nav']", "[class*='site-nav']",
    "[class*='site-header']", "[class*='site-footer']", "[class*='breadcrumb']",
    "[class*='pagination']", "[class*='pager']", "[class*='social-links']",
    "[class*='share-buttons']", "[class*='cookie-banner']",
  ].join(", ");

  const UTILITY_EXACT_RE = /^(?:flex|grid|block|inline|inline-block|inline-flex|hidden|relative|absolute|fixed|sticky|static|container|row|col|clearfix|clear|pull-left|pull-right|visible|invisible|active|selected|disabled|open|show|shown|collapsed|sr-only|visually-hidden|wrapper|inner|outer|content|container-fluid)$/i;
  const UTILITY_PREFIX_RE = /^(?:p|px|py|pt|pb|pl|pr|ps|pe|m|mx|my|mt|mb|ml|mr|ms|me|w|h|min-w|min-h|max-w|max-h|gap|space|text|font|leading|tracking|rounded|border|bg|shadow|opacity|z|top|left|right|bottom|inset|flex|grid|items|justify|self|order|overflow|object|aspect|transition|duration|ease|transform|translate|scale|rotate|cursor|select|pointer|whitespace|break|line-clamp|truncate|uppercase|lowercase|capitalize|italic|underline|decoration|ring|divide|from|via|to|align|float|clear|d|g|gx|gy|fs|fw|lh|mw|mh|vw|vh|col|row|offset|order)-/i;
  const DYNAMIC_PREFIX_RE = /^(?:is-|has-|ng-|v-|css-|sc-|jsx-|emotion-|styled-|svelte-)/i;
  const STATE_SUFFIX_RE = /(?:^|[-_])(?:active|selected|current|hover|focus|focused|open|opened|closed|show|shown|hide|hidden|visible|disabled|enabled|first|last|odd|even|loading|loaded|lazy|lazyload|featured|highlighted|expanded|collapsed)$/i;
  const SEMANTIC_CLASS_RE = /(?:card|product|item|post|article|entry|quote|result|listing|job|property|movie|book|course|comment|review|offer|advert|tile|story|video|price|stream|repo|package|user|event|place|hotel|car|recipe)/i;
  const HASH_RE = /[a-f0-9]{10,}/i;

  const NOISE_TEXT_RE = /^(?:read more|learn more|more|view|view more|view details|details|shop now|add to cart|buy now|click here|about|\(about\)|next|previous|prev|back|home|login|sign in|sign up|subscribe|share|tweet|permalink|reply|comments?|المزيد|اقرأ المزيد|المزيد »|التفاصيل|أضف إلى السلة|اشتري الآن)$/i;
  const CURRENCY_RE = /(?:\$|€|£|¥|₹|USD|EUR|GBP|EGP|SAR|AED|CAD|AUD|ر\.?\s?س|د\.?\s?إ|ج\.?\s?م)\s*\d[\d.,]*|\d[\d.,]*\s*(?:\$|€|£|¥|₹|USD|EUR|GBP|EGP|SAR|AED|CAD|AUD|ر\.?\s?س|د\.?\s?إ|ج\.?\s?م)/i;
  const PRICE_CLASS_RE = /(?:^|[\s_-])price(?:$|[\s_-])|price[_-]?(?:color|value|tag|now|current|final|amount)|product-price|sale-price|current-price|special-price|offer-price|regular-price|old-price/i;

  // ---------- Basic helpers ----------

  function norm(value) {
    return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
  }

  function tagOf(el) {
    return (el && el.tagName ? el.tagName : "").toLowerCase();
  }

  function escapeClass(name) {
    return (window.CSS && CSS.escape) ? CSS.escape(name) : String(name).replace(/[^a-zA-Z0-9_-]/g, "\\$&");
  }

  function escapeAttrValue(value) {
    return (window.CSS && CSS.escape) ? CSS.escape(value) : String(value).replace(/["\\]/g, "\\$&");
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const style = window.getComputedStyle(el);
    if (!style) return false;
    if (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse") return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function isStableClass(name) {
    if (!name || name.length < 2 || name.length > 48) return false;
    if (!/^[A-Za-z_][A-Za-z0-9_-]*$/.test(name)) return false;
    if (DYNAMIC_PREFIX_RE.test(name)) return false;
    if (UTILITY_EXACT_RE.test(name)) return false;
    if (UTILITY_PREFIX_RE.test(name)) return false;
    if (STATE_SUFFIX_RE.test(name)) return false;
    if (HASH_RE.test(name)) return false;
    const hashPart = name.slice(name.lastIndexOf("__") + 2);
    if (name.includes("__") && /\d/.test(hashPart)) return false;
    if (HASH_RE.test(name.replace(/__/g, ""))) return false;
    return true;
  }

  function sortClasses(classes) {
    return classes
      .map((name, index) => ({ name, index, semantic: SEMANTIC_CLASS_RE.test(name) ? 0 : 1 }))
      .sort((a, b) => (a.semantic - b.semantic) || (a.index - b.index))
      .map((entry) => entry.name);
  }

  function stableClasses(el) {
    if (!el || !el.classList) return [];
    const seen = new Set();
    const result = [];
    for (const name of Array.from(el.classList)) {
      if (!seen.has(name) && isStableClass(name)) {
        seen.add(name);
        result.push(name);
      }
    }
    return sortClasses(result);
  }

  function signatureOf(el) {
    const classes = stableClasses(el).slice().sort();
    return tagOf(el) + (classes.length ? "." + classes.join(".") : "");
  }

  function classText(el) {
    const classes = (el && el.getAttribute && el.getAttribute("class")) ? el.getAttribute("class") : "";
    const itemprop = (el && el.getAttribute && el.getAttribute("itemprop")) ? el.getAttribute("itemprop") : "";
    return (classes + " " + itemprop).toLowerCase();
  }

  function textOf(el) {
    if (!el) return "";
    const inner = typeof el.innerText === "string" ? el.innerText : "";
    return norm(inner || el.textContent || "");
  }

  function resolveUrl(raw) {
    if (!raw) return "";
    const value = String(raw).trim();
    if (!value || value === "#" || /^javascript:/i.test(value)) return "";
    try {
      return new URL(value, document.baseURI).href;
    } catch (err) {
      return value;
    }
  }

  function imageUrlOf(el) {
    if (!el) return "";
    if (tagOf(el) !== "img" && tagOf(el) !== "source") {
      el = el.querySelector("img");
      if (!el) return "";
    }
    const attrs = [
      "data-src", "data-lazy-src", "data-original", "data-original-src", "data-url",
      "data-image", "data-img", "data-lazy", "data-echo", "data-src-large", "src",
    ];
    for (const attr of attrs) {
      const value = el.getAttribute(attr);
      if (value && !/^data:/i.test(value.trim())) {
        return resolveUrl(value);
      }
    }
    const srcset = el.getAttribute("data-srcset") || el.getAttribute("srcset");
    if (srcset) {
      const first = srcset.split(",")[0].trim().split(/\s+/)[0];
      if (first && !/^data:/i.test(first)) return resolveUrl(first);
    }
    if (el.currentSrc && !/^data:/i.test(el.currentSrc)) return el.currentSrc;
    const picture = el.closest ? el.closest("picture") : null;
    if (picture) {
      for (const source of picture.querySelectorAll("source[srcset], source[data-srcset]")) {
        const set = source.getAttribute("data-srcset") || source.getAttribute("srcset");
        if (set) {
          const first = set.split(",")[0].trim().split(/\s+/)[0];
          if (first && !/^data:/i.test(first)) return resolveUrl(first);
        }
      }
    }
    return "";
  }

  function textWithTitleFallback(el) {
    const text = textOf(el);
    // Listing pages often shorten a title with "..." and keep the full text in a title attribute.
    if (/\.\.\.$|…$/.test(text)) {
      const titled = el.getAttribute("title")
        ? el
        : el.querySelector("a[title], [title]");
      const full = titled ? norm(titled.getAttribute("title")) : "";
      if (full.length > text.length) return full;
    }
    return text;
  }

  function readValue(el, attr) {
    if (!el) return "";
    if (attr === "text") return textWithTitleFallback(el);
    if (attr === "image") return imageUrlOf(el);
    if (attr === "href" || attr === "src") {
      const raw = el.getAttribute(attr) || (attr === "href" ? el.href : el.src) || "";
      return resolveUrl(raw);
    }
    const raw = el.getAttribute(attr);
    return raw == null ? "" : norm(raw);
  }

  // ---------- Selector builders ----------

  function selectorMatchesExactly(selector, items) {
    let found;
    try {
      found = Array.from(document.querySelectorAll(selector));
    } catch (err) {
      return false;
    }
    if (found.length !== items.length) return false;
    const set = new Set(found);
    for (const item of items) {
      if (!set.has(item)) return false;
    }
    return true;
  }

  // Some sites put a few near-identical cards in the same list (for example sponsored
  // results next to organic results). They share all the classes of our group and only
  // differ by an extra marker class such as "AdHolder". A selector for our group then
  // matches too many elements; :not(.marker) narrows it back to exactly our items.
  function selectorWithExclusion(selector, items) {
    let found;
    try {
      found = Array.from(document.querySelectorAll(selector));
    } catch (err) {
      return null;
    }
    if (found.length <= items.length) return null;
    const memberSet = new Set(items);
    if (!items.every((item) => found.includes(item))) return null;
    const extras = found.filter((el) => !memberSet.has(el));
    if (!extras.length) return null;

    const memberClasses = new Set();
    for (const item of items) {
      for (const name of item.classList || []) memberClasses.add(name);
    }
    let common = null;
    for (const extra of extras) {
      const names = new Set(stableClasses(extra));
      if (common === null) common = names;
      else common = new Set(Array.from(common).filter((name) => names.has(name)));
      if (!common.size) return null;
    }
    const markers = Array.from(common || []).filter((name) => !memberClasses.has(name));
    for (const marker of markers.slice(0, 4)) {
      const narrowed = selector + ":not(." + escapeClass(marker) + ")";
      if (selectorMatchesExactly(narrowed, items)) return narrowed;
    }
    return null;
  }

  function nthOfTypePath(el) {
    const parts = [];
    let cur = el;
    let guard = 0;
    while (cur && cur.nodeType === 1 && guard < 40) {
      guard += 1;
      const tag = tagOf(cur);
      if (tag === "html") break;
      if (tag === "body") {
        parts.unshift("body");
        break;
      }
      let index = 1;
      let sib = cur.previousElementSibling;
      while (sib) {
        if (sib.tagName === cur.tagName) index += 1;
        sib = sib.previousElementSibling;
      }
      parts.unshift(tag + ":nth-of-type(" + index + ")");
      cur = cur.parentElement;
    }
    return parts.join(" > ");
  }

  function buildItemSelector(items) {
    const sample = items[0];
    const parent = sample.parentElement;
    if (!sample || !parent) return null;
    const tag = tagOf(sample);
    const candidates = [];

    // 1. Explicit attributes are the most stable hook (for example
    //    data-component-type="s-search-result" on Amazon result cards).
    for (const attr of ["data-testid", "data-test", "data-qa", "data-component-type", "itemprop", "data-component"]) {
      const value = sample.getAttribute(attr);
      if (value && items.every((item) => item.getAttribute(attr) === value)) {
        candidates.push("[" + attr + "=\"" + escapeAttrValue(value) + "\"]");
      }
    }

    // 2. Progressively longer class combinations, shortest first. A short selector survives
    //    sites that add or remove incidental classes (for example "gsx-ies-anchor") between visits.
    const shared = stableClasses(sample).filter((name) => items.every((item) => item.classList.contains(name)));
    if (shared.length) {
      for (let count = 1; count < shared.length; count += 1) {
        candidates.push(tag + "." + shared.slice(0, count).map(escapeClass).join("."));
      }
      candidates.push(tag + "." + shared.map(escapeClass).join("."));
    }

    const parentPath = nthOfTypePath(parent);
    if (parentPath) {
      const classForParent = shared.length ? shared[0] : "";
      if (classForParent) {
        candidates.push(parentPath + " > " + tag + "." + escapeClass(classForParent));
      }
      candidates.push(parentPath + " > " + tag);
    }

    // For each candidate in priority order, prefer an exact match; if it only overshoots
    // (for example by also matching sponsored cards), try narrowing it with :not(.marker).
    const seen = new Set();
    for (const selector of candidates) {
      if (seen.has(selector)) continue;
      seen.add(selector);
      if (selectorMatchesExactly(selector, items)) return selector;
      const narrowed = selectorWithExclusion(selector, items);
      if (narrowed) return narrowed;
    }
    return null;
  }

  /**
   * Build a selector for a descendant of item (or ':self' for the item itself).
   * Candidates are tried in order and the first one that resolves to the target
   * and also produces values for most items in the group is used.
   */
  const PRESENTATION_CLASS_RE = /(?:^|[-_])(?:line-clamp|clamp|size|spacing|col|columns|grid|order|offset|span|width|height|min|max|color|text|bg|rounded|border|shadow|opacity|gap|fs|fw|lh|px|py|pt|pb|pl|pr|mt|mb|ml|mr)(?:[-_][a-z0-9]+)+(?:$|[-_])/i;

  // Lower is more stable. Semantic names ("price", "title", ...) are good; layout/utility
  // names such as "a-text-normal" or "s-line-clamp-3" are more likely to change.
  function classStabilityCost(name) {
    let cost = 1;
    if (SEMANTIC_CLASS_RE.test(name)) cost -= 0.2;
    if (PRESENTATION_CLASS_RE.test(name)) cost += 0.5;
    if (/\d/.test(name)) cost += 0.25;
    return cost;
  }

  function fieldSelector(item, target, groupItems, attr) {
    if (target === item) return ":self";
    const candidates = [];
    const offered = new Set();

    function offer(selector, cost) {
      if (!selector || offered.has(selector)) return;
      offered.add(selector);
      candidates.push({ selector, cost });
    }

    for (const name of ["itemprop", "data-testid", "data-test", "data-qa"]) {
      const value = target.getAttribute(name);
      if (value) offer("[" + name + "=\"" + escapeAttrValue(value) + "\"]", 0.1);
    }

    const tag = tagOf(target);
    const classes = stableClasses(target);
    if (classes.length) {
      const byStability = classes
        .map((cls, index) => ({ cls, index, cost: classStabilityCost(cls) }))
        .sort((a, b) => (a.cost - b.cost) || (a.index - b.index));
      for (const entry of byStability) {
        offer(tag + "." + escapeClass(entry.cls), 1 + entry.cost);
      }
      for (let count = 2; count <= classes.length; count += 1) {
        const subset = classes.slice(0, count);
        const cost = subset.reduce((sum, cls) => sum + classStabilityCost(cls), 0) + 0.4 * count;
        offer(tag + "." + subset.map(escapeClass).join("."), cost);
      }
    }
    offer(tag, 2.5);

    const parts = [];
    let cur = target;
    let reachedItem = false;
    let guard = 0;
    while (cur && cur.nodeType === 1 && guard < 30) {
      guard += 1;
      if (cur === item) {
        reachedItem = true;
        break;
      }
      const t = tagOf(cur);
      let index = 1;
      let sib = cur.previousElementSibling;
      while (sib) {
        if (sib.tagName === cur.tagName) index += 1;
        sib = sib.previousElementSibling;
      }
      parts.unshift(t + ":nth-of-type(" + index + ")");
      cur = cur.parentElement;
    }
    if (reachedItem && parts.length) offer(":scope > " + parts.join(" > "), 12 + parts.length * 0.5);

    const matching = candidates.filter(({ selector }) => {
      try {
        return item.querySelector(selector) === target;
      } catch (err) {
        return false;
      }
    });
    if (!matching.length) return null;

    if (groupItems && groupItems.length > 1) {
      const tests = groupItems.slice(0, 40);
      const needed = Math.ceil(tests.length * 0.9);
      const scored = [];
      for (const candidate of matching) {
        let hits = 0;
        for (const it of tests) {
          try {
            const found = it === item ? target : it.querySelector(candidate.selector);
            if (found && readValue(found, attr) !== "") hits += 1;
          } catch (err) {
            // Count as a miss.
          }
        }
        scored.push({ ...candidate, hits });
      }
      // Prefer the simplest selector that still fills this field for (almost) every item.
      const reliable = scored.filter((entry) => entry.hits >= needed);
      if (reliable.length) {
        reliable.sort((a, b) => (a.cost - b.cost) || (b.hits - a.hits));
        return reliable[0].selector;
      }
      scored.sort((a, b) => (b.hits - a.hits) || (a.cost - b.cost));
      return scored[0].selector;
    }
    matching.sort((a, b) => a.cost - b.cost);
    return matching[0].selector;
  }

  // ---------- Field inference ----------

  function anchorScore(anchor, item) {
    const href = anchor.getAttribute("href") || "";
    if (!href || href === "#" || /^javascript:/i.test(href)) return -100;
    const text = textOf(anchor);
    const classes = classText(anchor);
    let score = 0;

    if (anchor.matches("h1,h2,h3,h4,h5,h6,[role='heading']")) score += 6;
    if (anchor.querySelector("h1,h2,h3,h4,h5,h6,[role='heading']")) score += 6;
    if (anchor.closest("[class*='title'],[class*='name'],[itemprop='name'],[itemprop='headline']")) score += 3;
    if (/(?:^|[\s_-])(?:title|name|heading|link)(?:$|[\s_-])/.test(classes)) score += 2;
    if (text.length >= 5) score += 2;
    else if (text.length > 0) score += 0.5;
    if (text.length > 180) score -= 3;
    if (NOISE_TEXT_RE.test(text)) score -= 6;
    if (text && text.length < 12) score -= 0.25;
    if (anchor !== item && anchor.closest("[class*='author'],[class*='byline'],[class*='meta'],[class*='tag']")) score -= 5;
    if (anchor.querySelector("img")) score += 1;
    return score;
  }

  function findBestAnchor(item) {
    const anchors = [];
    if (item.matches && item.matches("a[href]")) anchors.push(item);
    for (const anchor of item.querySelectorAll("a[href]")) {
      if (!anchors.includes(anchor)) anchors.push(anchor);
    }
    let best = null;
    let bestScore = 0;
    for (const anchor of anchors) {
      if (!isVisible(anchor)) continue;
      const score = anchorScore(anchor, item);
      if (score > bestScore) {
        bestScore = score;
        best = anchor;
      }
    }
    return best;
  }

  function headingLevel(el) {
    const match = /^h([1-6])$/.exec(tagOf(el));
    if (match) return Number(match[1]);
    return el.getAttribute("role") === "heading" ? 3 : 99;
  }

  function findTitle(item) {
    const headings = [];
    if (item.matches && item.matches("h1,h2,h3,h4,h5,h6,[role='heading']")) headings.push(item);
    for (const el of item.querySelectorAll("h1,h2,h3,h4,h5,h6,[role='heading']")) {
      if (!headings.includes(el)) headings.push(el);
    }
    const validHeadings = headings.filter((el) => {
      const len = textOf(el).length;
      return isVisible(el) && len >= 2 && len <= 300;
    });
    if (validHeadings.length) {
      let best = validHeadings[0];
      for (const el of validHeadings.slice(1)) {
        const diff = headingLevel(el) - headingLevel(best);
        if (diff < 0) best = el;
        else if (diff === 0 && textOf(el).length > textOf(best).length) best = el;
      }
      return best;
    }

    const elements = [item, ...Array.from(item.querySelectorAll("*"))];
    let best = null;
    let bestScore = -1;
    let bestLength = Infinity;
    for (const el of elements) {
      if (SKIP_TAGS.has(tagOf(el))) continue;
      const text = textOf(el);
      if (text.length < 2 || text.length > 300 || !isVisible(el)) continue;
      // Skip counters such as "1." or "#3" that sometimes live in a cell with a "title" class.
      if (/^[\d#.,)]+[.)]?$/.test(text)) continue;
      const classes = classText(el);
      let score = -1;
      if (/(?:^|[\s_-])(?:title|titleline|headline|heading)(?:$|[\s_-])/.test(classes)) score = 5;
      else if (/(?:^|[\s_-])name(?:$|[\s_-])/.test(classes)) score = 4;
      else if (/(?:^|[\s_-])(?:text|quote|content|subject|caption|question)(?:$|[\s_-])/.test(classes) && text.length >= 10) score = 3;
      if (score < 0) continue;
      if (text.length <= 180) score += 1;
      if (["h1", "h2", "h3", "h4", "h5", "h6"].includes(tagOf(el))) score += 2;
      if (/(?:^|[\s_-])(?:rank|number|num|index|position|count|meta|muted|small|tag|badge|label|category|author|byline|date|price|rating)(?:$|[\s_-])/.test(classes)) score -= 6;
      if (score > bestScore || (score === bestScore && text.length < bestLength)) {
        best = el;
        bestScore = score;
        bestLength = text.length;
      }
    }
    if (best) {
      // If the title container wraps a single dominant link (and some extra text like a
      // source domain), use the link: it is usually the cleanest title.
      const bestText = textOf(best);
      let longest = null;
      for (const anchor of best.querySelectorAll("a[href]")) {
        const text = textOf(anchor);
        if (text.length < 4 || NOISE_TEXT_RE.test(text)) continue;
        if (!longest || text.length > textOf(longest).length) longest = anchor;
      }
      if (longest) {
        const anchorText = textOf(longest);
        if (anchorText.length >= bestText.length * 0.55) return longest;
      }
      return best;
    }

    // Fallback: a meaningful anchor that is not an author/noise link.
    let fallback = null;
    let fallbackScore = -1;
    for (const anchor of item.querySelectorAll("a[href]")) {
      const text = textOf(anchor);
      if (!isVisible(anchor) || text.length < 4 || text.length > 160) continue;
      if (NOISE_TEXT_RE.test(text)) continue;
      if (anchor.closest("[class*='author'],[class*='byline'],[class*='meta'],[class*='tag']")) continue;
      let score = 1;
      if (anchor.querySelector("img")) score -= 2;
      if (score > fallbackScore) {
        fallback = anchor;
        fallbackScore = score;
      }
    }
    return fallback;
  }

  function findImage(item) {
    const images = [];
    if (tagOf(item) === "img") images.push(item);
    for (const img of item.querySelectorAll("img")) {
      if (!images.includes(img)) images.push(img);
    }
    let fallback = null;
    for (const img of images) {
      if (!imageUrlOf(img)) continue;
      if (!fallback) fallback = img;
      const style = window.getComputedStyle(img);
      if (style.display === "none" || style.visibility === "hidden") continue;
      if (isVisible(img)) return img;
    }
    return fallback;
  }

  // Gather price-related class context from the element and a few ancestors. This lets a
  // child such as <span class="a-offscreen">EGP 359.99</span> inherit "this is a price" from
  // its .a-price parent, and lets struck-through old prices (data-a-strike, .a-text-price,
  // "was"/"old" classes) be recognised and ranked below the current price.
  function priceContext(el, item) {
    let classes = classText(el);
    let struck = false;
    let inPrice = false;
    let cur = el;
    let depth = 0;
    while (cur && cur !== item && depth < 4) {
      const cls = classText(cur);
      if (depth === 0) {
        inPrice = PRICE_CLASS_RE.test(cls);
        if (/(?:^|[\s_-])(?:old|was|original|before|regular|compare|list|crossed|strike|strikethrough|del|text-price)(?:$|[\s_-])/.test(cls)) struck = true;
        if (cur.getAttribute && (cur.getAttribute("data-a-strike") === "true" || cur.hasAttribute("data-strike"))) struck = true;
      } else if (PRICE_CLASS_RE.test(cls)) {
        inPrice = true;
        classes += " " + cls;
        if (/(?:^|[\s_-])(?:old|was|original|before|regular|compare|list|crossed|strike|strikethrough|del|text-price)(?:$|[\s_-])/.test(cls)) struck = true;
        if (cur.getAttribute && (cur.getAttribute("data-a-strike") === "true" || cur.hasAttribute("data-strike"))) struck = true;
      }
      if (!struck) {
        const style = window.getComputedStyle(cur);
        if (style && /line-through/i.test(style.textDecorationLine || "")) struck = true;
      }
      cur = cur.parentElement;
      depth += 1;
    }
    return { classes: classes.trim(), struck, inPrice };
  }

  function findPrice(item) {
    const elements = [item, ...Array.from(item.querySelectorAll("*"))];
    const scored = [];
    for (const el of elements) {
      if (el === item) continue;
      if (SKIP_TAGS.has(tagOf(el))) continue;
      const text = textOf(el);
      if (!text || text.length > 60 || !isVisible(el)) continue;
      const ownClasses = classText(el);
      const ctx = priceContext(el, item);
      const classes = ctx.classes || ownClasses;
      const classMatch = ctx.inPrice || PRICE_CLASS_RE.test(ownClasses);
      const textMatch = CURRENCY_RE.test(text);
      if (!classMatch && !textMatch) continue;

      let score = 0;
      if (classMatch) score += 4;
      if (textMatch) score += 3;
      if (/(?:^|[\s_-])(?:current|sale|now|final|new|special|offer|discount)(?:$|[\s_-])/.test(classes)) score += 3;
      if (ctx.struck || /(?:^|[\s_-])(?:old|was|original|before|regular|compare|list|crossed|strike|strikethrough|del|text-price)(?:$|[\s_-])/.test(classes)) score -= 6;
      // Screen-reader-only duplicates (aria-hidden) often show the same price without spacing,
      // for example "EGP359 . 99"; prefer the complete value exposed to assistive tech.
      if (el.closest && el.closest("[aria-hidden='true']")) score -= 2;
      if (/^(?:span|strong|b|ins|em|small|data)$/.test(tagOf(el))) score += 1;
      // Prefer the most specific (deepest) element with this text, not a wrapper.
      const descendants = el.querySelectorAll("*");
      let childHasSameText = false;
      for (const child of descendants) {
        if (textOf(child) === text) {
          childHasSameText = true;
          break;
        }
      }
      if (childHasSameText) continue;
      scored.push({ el, score, length: text.length });
    }
    scored.sort((a, b) => (b.score - a.score) || (a.length - b.length));
    return scored.length ? scored[0].el : null;
  }

  function findDescription(item, excluded) {
    const elements = [item, ...Array.from(item.querySelectorAll("*"))];
    let best = null;
    let bestScore = 0;
    for (const el of elements) {
      if (el === item || excluded.has(el)) continue;
      const tag = tagOf(el);
      if (SKIP_TAGS.has(tag)) continue;
      const text = textOf(el);
      if (text.length < 15 || text.length > 800 || !isVisible(el)) continue;
      if (CURRENCY_RE.test(text) && text.length < 25) continue;
      const classes = classText(el);
      let score = 0;
      if (tag === "p") score += 2;
      if (/(?:^|[\s_-])(?:desc|description|summary|excerpt|snippet|subtitle|teaser|lead|abstract)(?:$|[\s_-])/.test(classes)) score += 4;
      else if (tag !== "p") continue;
      if (/(?:^|[\s_-])(?:price|rating|stars|meta|date|author|title|heading)(?:$|[\s_-])/.test(classes)) score -= 3;
      if (score <= 0) continue;
      // Avoid wrappers that simply repeat the title/a larger block.
      const hasMatchingChild = Array.from(el.querySelectorAll("p")).some((child) => textOf(child) === text);
      if (hasMatchingChild) continue;
      if (score > bestScore) {
        best = el;
        bestScore = score;
      }
    }
    return best;
  }

  function findAuthor(item, excluded) {
    for (const el of item.querySelectorAll("*")) {
      if (excluded.has(el) || SKIP_TAGS.has(tagOf(el))) continue;
      const classes = classText(el);
      if (!/(?:^|[\s_-])(?:author|byline|writer|seller|brand|vendor)(?:$|[\s_-])/.test(classes)) continue;
      const text = textOf(el);
      if (text.length >= 1 && text.length <= 80 && isVisible(el)) return el;
    }
    return null;
  }

  function findRating(item, excluded) {
    for (const el of item.querySelectorAll("*")) {
      if (excluded.has(el) || SKIP_TAGS.has(tagOf(el))) continue;
      const classes = classText(el);
      if (!/(?:^|[\s_-])(?:rating|ratings|stars|star-rating|score)(?:$|[\s_-])/.test(classes)) continue;
      const text = textOf(el);
      if (text.length >= 1 && text.length <= 20 && isVisible(el)) return el;
    }
    return null;
  }

  function findDate(item, excluded) {
    const times = Array.from(item.querySelectorAll("time"));
    if (item.matches && item.matches("time")) times.unshift(item);
    for (const el of times) {
      if (excluded.has(el)) continue;
      if (textOf(el) || el.getAttribute("datetime")) return { el, attr: textOf(el) ? "text" : "datetime" };
    }
    for (const el of item.querySelectorAll("*")) {
      if (excluded.has(el) || SKIP_TAGS.has(tagOf(el))) continue;
      const classes = classText(el);
      if (!/(?:^|[\s_-])(?:date|published|posted|created|timestamp)(?:$|[\s_-])/.test(classes)) continue;
      const text = textOf(el);
      if (text.length >= 2 && text.length <= 60 && isVisible(el)) return { el, attr: "text" };
    }
    return null;
  }

  function inferFields(item, groupItems) {
    const fields = [];
    const usedKeys = new Set();
    const usedTargets = new Set();

    function add(name, target, attr, type) {
      if (!target || fields.length >= 8) return false;
      const selector = fieldSelector(item, target, groupItems, attr);
      if (!selector) return false;
      const key = selector + "|" + attr;
      if (usedKeys.has(key)) return false;
      usedKeys.add(key);
      usedTargets.add(target);
      fields.push({ name, selector, attr, type });
      return true;
    }

    const anchor = findBestAnchor(item);
    add("link", anchor, "href", "url");

    const image = findImage(item);
    add("image_url", image, "image", "image");

    const title = findTitle(item);
    add("title", title, "text", "text");

    const price = findPrice(item);
    if (price && price !== title && price !== anchor) add("price", price, "text", "text");

    const description = findDescription(item, usedTargets);
    if (description) add("description", description, "text", "text");

    const author = findAuthor(item, usedTargets);
    if (author) add("author", author, "text", "text");

    const rating = findRating(item, usedTargets);
    if (rating) add("rating", rating, "text", "text");

    const date = findDate(item, usedTargets);
    if (date) add("date", date.el, date.attr, "text");

    return fields;
  }

  // ---------- Extraction ----------

  function extractFromItems(items, fields) {
    return items.map((item) => {
      const row = {};
      for (const field of fields) {
        let el = null;
        try {
          el = field.selector === ":self" ? item : item.querySelector(field.selector);
        } catch (err) {
          el = null;
        }
        row[field.name] = el ? readValue(el, field.attr) : "";
      }
      return row;
    });
  }

  function extract(itemSelector, fields) {
    let items;
    try {
      items = Array.from(document.querySelectorAll(itemSelector));
    } catch (err) {
      return [];
    }
    return extractFromItems(items, fields);
  }

  // ---------- Group discovery ----------

  function inChrome(el) {
    if (el.closest && el.closest("nav, header, footer, aside, [role='navigation'], [role='banner'], [role='contentinfo'], [role='complementary'], [role='menu'], [role='menubar'], [role='tablist'], [role='search']")) {
      return true;
    }
    // Not every site uses semantic tags. Check a few ancestors for layout-style class names.
    const layoutChromeRe = /(?:^|[\s_-])(?:navbar|nav-menu|main-nav|site-nav|top-nav|site-header|site-footer|page-footer|breadcrumb|breadcrumbs|pagination|pager|social-links|share-buttons|cookie-banner|sidebar|side-bar|main-menu|topbar)(?:$|[\s_-])/i;
    let cur = el;
    let guard = 0;
    while (cur && cur.nodeType === 1 && guard < 5) {
      const names = ((cur.getAttribute("class") || "") + " " + (cur.id || "")).trim();
      if (names && layoutChromeRe.test(names)) return true;
      cur = cur.parentElement;
      guard += 1;
    }
    return false;
  }

  function summarizeItems(items) {
    const sample = items.slice(0, 5);
    let totalText = 0;
    let textCount = 0;
    let hasLink = false;
    let hasImage = false;
    let hasHeading = false;
    let hasPrice = false;
    let hasTime = false;
    let linkOnly = true;

    for (const item of sample) {
      if (tagOf(item) !== "a") linkOnly = false;
      const text = textOf(item);
      if (text) {
        totalText += text.length;
        textCount += 1;
        if (CURRENCY_RE.test(text) || PRICE_CLASS_RE.test(classText(item))) hasPrice = true;
      }
      if (item.matches("a[href]") || item.querySelector("a[href]")) hasLink = true;
      if (tagOf(item) === "img" || item.querySelector("img")) hasImage = true;
      if (item.matches("h1,h2,h3,h4,h5,h6,[role='heading']") || item.querySelector("h1,h2,h3,h4,h5,h6,[role='heading']")) hasHeading = true;
      if (hasLink && hasImage && hasHeading) continue;
      if (tagOf(item) === "time" || item.querySelector("time")) hasTime = true;
    }

    const avgText = textCount ? totalText / textCount : 0;
    return { avgText, hasLink, hasImage, hasHeading, hasPrice, hasTime, linkOnly };
  }

  function preliminaryScore(items, stats) {
    const count = items.length;
    const tag = tagOf(items[0]);
    let score = 0;
    score += Math.min(count, 50) * 1.0 + Math.log2(count + 1) * 2.0;
    score += Math.min(stats.avgText, 150) / 15;
    if (stats.hasHeading) score += 6;
    if (stats.hasLink) score += 5;
    if (stats.hasImage) score += 4;
    if (stats.hasPrice) score += 4;
    if (stats.hasTime) score += 1;
    if (tag === "article") score += 3;
    else if (tag === "li" || tag === "tr" || tag === "figure") score += 1.5;
    else if (tag === "a") score -= 3;
    if (count > 80) score -= 10;
    if (stats.avgText < 25) score -= 6;
    if (stats.linkOnly && stats.avgText < 35) score -= 8;
    return score;
  }

  function dedupeKey(items) {
    const firstTexts = items.slice(0, 3).map((item) => textOf(item).slice(0, 80)).join("|");
    return items.length + "|" + firstTexts;
  }

  function analyze() {
    const preliminary = new Map();

    for (const parent of document.querySelectorAll("body *")) {
      if (SKIP_TAGS.has(tagOf(parent))) continue;
      if (!isVisible(parent)) continue;
      if (inChrome(parent)) continue;

      const children = Array.from(parent.children).filter(
        (child) => !SKIP_TAGS.has(tagOf(child)) && isVisible(child)
      );
      if (children.length < 3) continue;

      const buckets = new Map();
      for (const child of children) {
        let key = signatureOf(child);
        if (tagOf(child) === "tr") {
          // Table rows with different columns (for example header rows in a layout table)
          // should not be treated as one repeated group.
          const shape = Array.from(child.children).map((c) => tagOf(c)).join(",");
          key += "|" + shape;
        }
        if (!buckets.has(key)) buckets.set(key, []);
        buckets.get(key).push(child);
      }

      for (const items of buckets.values()) {
        if (items.length < 3) continue;
        const stats = summarizeItems(items);
        if (stats.avgText < 10) continue;
        if (!stats.hasLink && !stats.hasImage && stats.avgText < 30) continue;
        if (stats.linkOnly && stats.avgText < 20) continue;

        const score = preliminaryScore(items, stats);
        const key = dedupeKey(items);
        const existing = preliminary.get(key);
        if (!existing || score > existing.score) {
          preliminary.set(key, { items, score, stats });
        }
      }
    }

    const shortlist = Array.from(preliminary.values())
      .sort((a, b) => b.score - a.score)
      .slice(0, 28);

    const results = [];
    const seenSelectors = new Set();

    for (const candidate of shortlist) {
      const itemSelector = buildItemSelector(candidate.items);
      if (!itemSelector || seenSelectors.has(itemSelector)) continue;

      const fields = inferFields(candidate.items[0], candidate.items);
      if (!fields.length) continue;

      const rows = extractFromItems(candidate.items, fields);
      const sampleRows = rows.slice(0, 3);
      const firstRow = sampleRows[0] || {};
      let sampleTitle = "";
      for (const key of ["title", "link", "image_url", "text"]) {
        if (firstRow[key]) {
          sampleTitle = String(firstRow[key]);
          break;
        }
      }
      if (!sampleTitle) {
        sampleTitle = textOf(candidate.items[0]);
      }
      sampleTitle = norm(sampleTitle).slice(0, 90);

      let score = candidate.score + fields.length * 2.0;
      if (sampleRows.every((row) => Object.values(row).every((value) => !value))) score -= 10;

      seenSelectors.add(itemSelector);
      results.push({
        count: candidate.items.length,
        item_selector: itemSelector,
        fields,
        sample_rows: sampleRows,
        sample_title: sampleTitle,
        score: Math.round(score * 100) / 100,
      });
    }

    results.sort((a, b) => b.score - a.score);
    return {
      title: norm(document.title).slice(0, 200),
      url: location.href,
      groups: results.slice(0, 5).map((group, index) => ({ ...group, rank: index + 1 })),
    };
  }

  // ---------- Pagination detection ----------

  function isDisabledControl(el) {
    if (!el) return true;
    if (el.getAttribute("aria-disabled") === "true") return true;
    if (el.hasAttribute("disabled")) return true;
    if (el.closest(".disabled, [aria-disabled='true'], .is-disabled")) return true;
    let cur = el;
    for (let i = 0; i < 2 && cur; i += 1) {
      const cls = (cur.getAttribute("class") || "").toLowerCase();
      if (/(?:^|\s)(?:disabled|is-disabled|next-disabled|page-item-disabled)(?:\s|$)/.test(cls)) return true;
      cur = cur.parentElement;
    }
    const style = window.getComputedStyle(el);
    if (style && style.pointerEvents === "none") return true;
    return false;
  }

  function detectNext() {
    const here = (() => {
      try { return new URL(location.href); } catch (err) { return null; }
    })();
    if (!here) return null;

    const candidates = [];
    const seen = new Set();

    function consider(rawHref, score, text, reason) {
      let url;
      try {
        url = new URL(rawHref, document.baseURI);
      } catch (err) {
        return;
      }
      if (!/^https?:$/i.test(url.protocol)) return;
      if (url.origin !== here.origin) return;
      url.hash = "";
      const href = url.href;
      if (href === here.href.split("#")[0]) return;
      if (seen.has(href)) return;
      seen.add(href);
      candidates.push({ href, score, text: norm(text).slice(0, 80), reason });
    }

    for (const link of document.querySelectorAll("link[rel~='next' i][href]")) {
      consider(link.getAttribute("href"), 9, "rel=next", "link rel=next");
    }

    const exactNextRe = /^(?:next|next page|next »|next ›|next →|older|older posts|older entries|suivant|siguiente|weiter|التالي|التالية|الصفحة التالية|أقدم|الأقدم|›|»|→|>)$/i;

    for (const anchor of document.querySelectorAll("a[href]")) {
      if (!isVisible(anchor) || isDisabledControl(anchor)) continue;
      const raw = anchor.getAttribute("href") || "";
      if (!raw || raw === "#" || /^javascript:/i.test(raw)) continue;

      const text = textOf(anchor);
      const lower = text.toLowerCase();
      const aria = norm(anchor.getAttribute("aria-label") || "").toLowerCase();
      const title = norm(anchor.getAttribute("title") || "").toLowerCase();
      const rel = (anchor.getAttribute("rel") || "").toLowerCase().split(/\s+/);
      const cls = (anchor.getAttribute("class") || "").toLowerCase();
      const inPager = Boolean(anchor.closest("nav, [role='navigation'], [class*='pag' i], [id*='pag' i], [class*='pager' i]"));
      let score = 0;
      let reason = "";

      if (rel.includes("next")) {
        score = 10;
        reason = "rel=next";
      } else if (exactNextRe.test(text)) {
        score = /^[>›»→]$/.test(text) ? (inPager ? 6 : 0) : 8;
        reason = "link text";
      } else if (/^(?:next page|next|older posts?|older entries)$/i.test(aria) || /^next/i.test(title)) {
        score = 7;
        reason = "aria-label/title";
      } else if (/(?:^|[\s_-])(?:next|next-page|nextpage|pagination-next|page-next|nextlink)(?:$|[\s_-])/.test(cls) && inPager) {
        score = 6;
        reason = "next class";
      } else if (/^(?:more)$/i.test(text) && /more|next|load/.test(cls)) {
        score = 4;
        reason = "more link";
      }

      if (score <= 0) continue;
      if (inPager) score += 2;
      if (anchor.closest("main, article, [role='main']") && !inPager && reason === "link text") score -= 1;
      consider(raw, score, text || aria || title, reason);
    }

    candidates.sort((a, b) => b.score - a.score);
    return candidates.length ? candidates[0] : null;
  }

  window.__scrapepilot = { analyze, extract, detectNext };
})();
