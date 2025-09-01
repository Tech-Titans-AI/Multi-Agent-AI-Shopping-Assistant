import asyncio, csv, re, sys
from pathlib import Path
from typing import List, Dict, Optional
from playwright.async_api import async_playwright, TimeoutError as PWTimeout

HOME_URL   = "https://onlinekade.lk/"
OUT_CSV    = "onlinekade_banners.csv"
DEBUG_HTML = "debug.html"
DEBUG_PNG  = "debug.png"

PCT_RE   = re.compile(r"(\d{1,3})\s*%\s*(?:off)?", re.I)
CLEAN_WS = re.compile(r"\s+")

def clean(s: Optional[str]) -> str:
    return CLEAN_WS.sub(" ", (s or "").strip())

def pct_from(text: str) -> Optional[int]:
    m = PCT_RE.search(text or "")
    return int(m.group(1)) if m else None

async def get_bg_url(page, el) -> Optional[str]:
    style = await el.get_attribute("style") or ""
    m = re.search(r"background(?:-image)?:[^;]*url\((['\"]?)(.*?)\1\)", style, flags=re.I)
    if m:
        url = m.group(2)
        if url.startswith("//"): url = "https:" + url
        return url
    js = """
    (el) => {
      const s = getComputedStyle(el);
      const bg = s.backgroundImage || s.background;
      if (!bg) return null;
      const m = bg.match(/url\\((['"]?)(.*?)\\1\\)/i);
      return m ? m[2] : null;
    }
    """
    try:
        url = await page.evaluate(js, el)
        if url and url.startswith("//"): url = "https:" + url
        return url
    except Exception:
        return None

async def extract_image(el, page) -> Optional[str]:
    img = await el.query_selector("img")
    if img:
        src = await img.get_attribute("src")
        if src and not src.startswith("data:"):
            return "https:" + src if src.startswith("//") else src
    return await get_bg_url(page, el)

async def element_text(el) -> str:
    try:
        return clean(await el.inner_text())
    except Exception:
        return ""

async def advance_sliders(page):
    """Try to expose all slides by clicking dots/arrows or sending ArrowRight."""
    # Owl Carousel
    for sel in [".owl-next", ".owl-prev"]:
        for _ in range(8):
            btn = await page.query_selector(sel)
            if not btn: break
            try:
                await btn.click(timeout=500); await page.wait_for_timeout(250)
            except Exception:
                break
    # Slick & Swiper dots
    for sel in ["ul.slick-dots li button", ".swiper-pagination-bullet"]:
        dots = await page.query_selector_all(sel)
        for i, d in enumerate(dots[:12]):
            try:
                await d.click(timeout=500); await page.wait_for_timeout(250)
            except Exception:
                pass
    # Generic next buttons
    for sel in [".slick-next", ".swiper-button-next"]:
        for _ in range(8):
            btn = await page.query_selector(sel)
            if not btn: break
            try:
                await btn.click(timeout=500); await page.wait_for_timeout(250)
            except Exception:
                break
    # Keyboard fallback
    try:
        for _ in range(10):
            await page.keyboard.press("ArrowRight"); await page.wait_for_timeout(200)
    except Exception:
        pass

async def find_banner_nodes(page):
    """
    Return candidate banner/slide elements for Onlinekade + common slider libs.
    """
    selectors = [
        # Onlinekade typical wrappers (try these first)
        ".owl-carousel .owl-item",          # Owl carousel slides
        ".owl-carousel .item",              # common alias
        ".home-slider, .main-slider",       # generic hero wrappers
        # Common libraries (fallbacks)
        ".slick-slide",
        ".swiper-slide",
        "section[class*='banner'], div[class*='banner']",
        "section[class*='hero'], div[class*='hero']",
    ]
    nodes = []
    seen = set()
    for sel in selectors:
        for n in await page.query_selector_all(sel):
            if n not in seen:
                seen.add(n); nodes.append(n)
    return nodes

async def extract_banner(el, page) -> Optional[Dict]:
    # Must have an image (img or bg)
    img_url = await extract_image(el, page)
    if not img_url:
        return None

    # Heuristic: skip tiny tiles
    box = await el.bounding_box()
    if box and (box["width"] < 600 or box["height"] < 250):
        # Could still be small promo; keep only if there is visible CTA
        has_cta = bool(await el.query_selector("a[href]"))
        if not has_cta:
            return None

    text = await element_text(el)
    lines = [ln for ln in re.split(r"[\r\n]+", text) if ln.strip()]
    title = max(lines, key=len) if lines else None
    subtitle = " ".join([ln for ln in lines if ln != title]) if lines and len(lines) > 1 else None

    # CTA (pick the most "button-like")
    cta_text = cta_href = None
    candidates = []
    for a in await el.query_selector_all("a[href]"):
        t = clean(await a.inner_text()); h = await a.get_attribute("href") or ""
        if not t and not h: continue
        score = 0
        if re.search(r"(shop|buy|order|view|explore|learn|see)", t, re.I): score += 3
        if 2 <= len(t) <= 24: score += 1
        candidates.append((score, t, h))
    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        _, cta_text, cta_href = candidates[0]

    return {
        "banner_title": title,
        "banner_subtitle": subtitle,
        "cta_text": cta_text,
        "cta_href": cta_href,
        "image_url": img_url,
        "discount_percent": pct_from(text or ""),
    }

async def scrape(url: str = HOME_URL) -> List[Dict]:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        ctx = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
        )
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except PWTimeout:
            await page.goto(url, wait_until="commit", timeout=60000)

        await page.wait_for_timeout(1200)     # let sliders hydrate
        await advance_sliders(page)

        rows, seen = [], set()
        for el in await find_banner_nodes(page):
            row = await extract_banner(el, page)
            if not row: continue
            key = row["image_url"] or (row["banner_title"], row["cta_href"])
            if key in seen: continue
            seen.add(key); rows.append(row)

        if not rows:
            Path(DEBUG_HTML).write_text(await page.content(), encoding="utf-8")
            await page.screenshot(path=DEBUG_PNG, full_page=True)

        await ctx.close(); await browser.close()
        return rows

def write_csv(rows: List[Dict], out_path: str):
    cols = ["banner_title","banner_subtitle","discount_percent","cta_text","cta_href","image_url"]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)

if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else HOME_URL
    rows = asyncio.run(scrape(url))
    write_csv(rows, OUT_CSV)
    print(f"Saved {len(rows)} banners to {OUT_CSV}")
    if not rows: print(f"No banners → see {DEBUG_HTML} and {DEBUG_PNG}")
