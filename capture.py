"""Capturas do VStation para o README (estados reais, dados locais).

O catálogo de exemplo é embutido (offline) e os downloads usam fixtures locais
servidos pelo servidor daqui — nenhuma rede externa é necessária.
"""
import asyncio
import hashlib
import threading
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

# Servidor com suporte a Range + throttling do big.bin (de verify.py), para o
# frame "em andamento" não passar rápido demais.
import sys
sys.path.insert(0, str(Path(__file__).parent))
from verify import serve  # noqa: E402

ROOT = Path("/home/hatch/workspace/vstation")
OUT = ROOT / "capturas"
CHROME = "/home/hatch/workspace/mazora-run/chrome-headless-shell-linux64/chrome-headless-shell"
PORT = 8339  # porta do serve() de verify.py


async def main():
    serve()
    errors = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = await browser.new_context(viewport={"width": 1600, "height": 1000})
        page = await ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="networkidle")
        await page.wait_for_timeout(500)

        # Frame 1: catálogo com o exemplo
        await page.evaluate("window.scrollTo(0,0)")
        await page.screenshot(path=str(OUT / "gif-catalogo.png"), full_page=True)
        await page.screenshot(path=str(OUT / "print-catalogo.png"), full_page=True)

        # Frame 2: downloads — big.bin segmentado em andamento e depois concluído
        await page.click("nav button[data-tab='downloads']")
        await page.fill("#url-custom", f"http://127.0.0.1:{PORT}/fixtures/big.bin")
        await page.click("#btn-add-url")
        await page.wait_for_function(
            "() => { const d = window.VF.getState().downloads[0]; return d && d.status==='baixando' && d.received > 500000; }",
            timeout=30000)
        await page.evaluate("window.scrollTo(0,0)")
        await page.screenshot(path=str(OUT / "gif-download.png"), full_page=True)
        await page.wait_for_function(
            "() => window.VF.getState().downloads[0].status === 'concluido'", timeout=90000)
        await page.wait_for_timeout(300)
        await page.evaluate("window.scrollTo(0,0)")
        await page.screenshot(path=str(OUT / "gif-concluido.png"), full_page=True)
        await page.screenshot(path=str(OUT / "print-downloads.png"), full_page=True)

        # Frame 4: biblioteca com um item + ferramentas (ZIP explorado)
        await page.click("nav button[data-tab='catalogo']")
        await page.wait_for_timeout(300)
        await page.click("#lista-catalogo .item >> nth=0 >> button[data-act='bib']")
        await page.click("nav button[data-tab='ferramentas']")
        await page.set_input_files("#file-zip", str(ROOT / "fixtures" / "test.zip"))
        await page.wait_for_function("() => document.getElementById('zip-lista').textContent.includes('hello.txt')")
        await page.evaluate("window.scrollTo(0,0)")
        await page.screenshot(path=str(OUT / "gif-ferramentas.png"), full_page=True)

        # GIF com os 4 frames distintos
        names = ["gif-catalogo.png", "gif-download.png", "gif-concluido.png", "gif-ferramentas.png"]
        frames = []
        hashes = []
        for name in names:
            path = OUT / name
            img = Image.open(path).convert("RGB")
            img.thumbnail((800, 500))
            frames.append(img)
            hashes.append(hashlib.md5(path.read_bytes()).hexdigest())
        frames[0].save(OUT / "demo.gif", save_all=True, append_images=frames[1:],
                        duration=1400, loop=0, optimize=True)
        print("demo.gif", (OUT / "demo.gif").stat().st_size, "bytes; frames distintos:", len(set(hashes)))
        for name in names + ["print-catalogo.png", "print-downloads.png", "demo.gif"]:
            print(name, (OUT / name).stat().st_size, "bytes")
        print("erros de JS:", errors if errors else "0")


if __name__ == "__main__":
    asyncio.run(main())
