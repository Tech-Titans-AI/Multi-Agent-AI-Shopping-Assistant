import asyncio
from pathlib import Path
import requests
from playwright.async_api import async_playwright, TimeoutError as PWTimeout

URL = "https://lassana.com/"
OUT_DIR = Path("lassana_banner_out")
OUT_DIR.mkdir(exist_ok=True)

BANNER_PNG = OUT_DIR / "lassana_banner_section.png"
RAW_IMAGE  = OUT_DIR / "lassana_banner_raw.jpg"   # will keep original format; name is for convenience

JS_FIND_BANNER = """
() => {
  // 1) pick the biggest visible IMG near the top of the page
  const imgs = Array.from(document.querySelectorAll('img')).filter(img => {
    const r = img.getBoundingClientRect();
    const area = r.width * r.height;
    const nearTop = r.top >= 0 && r.top < 1200; // top part of page
    return area > 600*200 && nearTop && r.width > 600 && r.height > 200;
  });
  if (imgs.length === 0) return {el: null, src: null};

  imgs.sort((a, b) => {
    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
    return (rb.width*rb.height) - (ra.width*ra.height); // largest first
  });
  const heroImg = imgs[0];

  // 2) climb ancestors to find a "banner section" wrapper
  let node = heroImg;
  let chosen = heroImg;
  const limit = 12;
  for (let i = 0; i < limit && node && node !== document.body; i++) {
    const r = node.getBoundingClientRect();
    const okSize = r.width > 800 && r.height > 250 && r.width < 2400 && r.height < 1400;
    const nearTop = r.top >= 0 && r.top < 1200;
    if (okSize && nearTop) chosen = node;
    node = node.parentElement;
  }

  // Prefer currentSrc (respects srcset)
  const src = heroImg.currentSrc || heroImg.src || null;
  return {el: chosen, src};
}
"""

async def run():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            await page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        except PWTimeout:
            await page.goto(URL, wait_until="commit", timeout=60000)

        await page.wait_for_timeout(1500)  # let images/layout settle

        # Find banner container + raw image URL
        found = await page.evaluate_handle(JS_FIND_BANNER)
        result = await found.json_value()  # { el: null, src: string } but 'el' becomes null; we need the handle separately
        # Re-run to get element handle from the same query
        el_handle = await page.evaluate_handle("("+JS_FIND_BANNER+")()").then(lambda h: h)

        # Extract the element handle again properly
        # The json_value can't carry element handles, so we locate it a second time to return the element only:
        banner_el = await page.evaluate_handle("("+JS_FIND_BANNER+")().el")
        if banner_el is None:
            print("Could not locate banner element.")
            await browser.close()
            return

        # Screenshot the whole banner section
        try:
            await banner_el.as_element().screenshot(path=str(BANNER_PNG))
            print(f"Saved banner section → {BANNER_PNG}")
        except Exception as e:
            print("Failed to screenshot banner section:", e)

        # Also download the raw underlying image file (best-quality source)
        # result from first evaluation has the src
        raw_src = result.get("src")
        if raw_src:
            try:
                r = requests.get(raw_src, timeout=30)
                r.raise_for_status()
                RAW_IMAGE.write_bytes(r.content)
                print(f"Saved raw banner image → {RAW_IMAGE} (from {raw_src})")
            except Exception as e:
                print("Failed to download raw image:", e)
        else:
            print("No direct raw image src found (might be CSS background).")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(run())
