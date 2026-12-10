"""Verificação headless do VStation: catálogo, Archive.org (mock), downloads
segmentados/pausa/retomada, checksum, ZIP, biblioteca, JSON e layout mobile.

Tudo com dados locais/mocados: o headless pode bloquear a rede externa, então a
API do Archive.org é interceptada com JSON de exemplo e os downloads usam
fixtures servidos pelo servidor local (com Range e throttling).
"""
import asyncio
import functools
import hashlib
import http.server
import json
import os
import re
import threading
import time
import zipfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path("/home/hatch/workspace/vstation")
FIX = ROOT / "fixtures"
CHROME = "/home/hatch/workspace/mazora-run/chrome-headless-shell-linux64/chrome-headless-shell"
PORT = 8339
URL = f"http://127.0.0.1:{PORT}/index.html"

SMALL = bytes((i * 7 + 3) % 251 for i in range(102400))          # 100 KB
BIG = bytes((i * 13 + 5) % 251 for i in range(3 * 1024 * 1024))  # 3 MB
SMALL_SHA1 = hashlib.sha1(SMALL).hexdigest()
BIG_SHA1 = hashlib.sha1(BIG).hexdigest()

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def make_fixtures():
    FIX.mkdir(exist_ok=True)
    (FIX / "small.bin").write_bytes(SMALL)
    (FIX / "big.bin").write_bytes(BIG)
    with zipfile.ZipFile(FIX / "test.zip", "w") as z:
        z.writestr("hello.txt", "Olá, VStation!\n", compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("data.bin", bytes(range(256)), compress_type=zipfile.ZIP_STORED)
    (FIX / "import.json").write_text(json.dumps({
        "app": "vstation", "version": "1.0.0",
        "library": [{"id": "imp-1", "title": "Jogo Importado (teste)", "console": "PC",
                     "type": "Jogo", "size": 12345, "sizeLabel": "12,3 KB", "year": 2024,
                     "sha1": None, "url": "https://example.com/jogo.zip", "desc": "Item de teste importado."}],
        "favorites": []}), encoding="utf-8")


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0].startswith("/fixtures/"):
            self.serve_fixture(head=False)
        else:
            super().do_GET()

    def do_HEAD(self):
        if self.path.split("?")[0].startswith("/fixtures/"):
            self.serve_fixture(head=True)
        else:
            super().do_HEAD()

    def serve_fixture(self, head):
        p = self.translate_path(self.path.split("?")[0])
        if not os.path.isfile(p):
            self.send_error(404)
            return
        size = os.path.getsize(p)
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m:
                start = int(m.group(1)) if m.group(1) else 0
                end = int(m.group(2)) if m.group(2) else size - 1
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head:
            return
        throttle = "big.bin" in p
        with open(p, "rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)
                if throttle:
                    time.sleep(0.03)

    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Handler, directory=str(ROOT))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


async def state(page):
    return await page.evaluate("() => window.VF.getState()")


async def mascot_px(page):
    return await page.evaluate("""() => {
      const c = document.getElementById('mascot');
      const d = c.getContext('2d').getImageData(0,0,16,16).data;
      let n=0; for(let i=3;i<d.length;i+=4) if(d[i]>0) n++;
      return n; }""")


async def wait_dl(page, idx, status, timeout=60000):
    await page.wait_for_function(
        """([i, s]) => { const d = window.VF.getState().downloads[i]; return d && d.status === s; }""",
        arg=[idx, status], timeout=timeout)
    return (await state(page))["downloads"][idx]


async def main():
    make_fixtures()
    serve()
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1600, "height": 1000})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))

        # --- Mock da API do Archive.org ---
        async def ia_search(route):
            await route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "response": {"numFound": 1, "docs": [
                    {"identifier": "ia-teste-1", "title": "Teste IA — Pong Livre",
                     "creator": "VStation Testes", "year": 2024, "mediatype": "software"}]}}))

        async def ia_meta(route):
            await route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "files": [{"name": "teste.bin", "size": len(SMALL), "sha1": SMALL_SHA1, "format": "Binary"},
                          {"name": "leia-me.txt", "size": 128, "sha1": None, "format": "Text"}]}))

        async def ia_download(route):
            req = route.request
            if req.method == "HEAD":
                await route.fulfill(status=200, headers={"content-length": str(len(SMALL)),
                    "accept-ranges": "bytes", "content-type": "application/octet-stream"}, body=b"")
                return
            rng = req.headers.get("range")
            if rng:
                m = re.match(r"bytes=(\d*)-(\d*)", rng)
                s = int(m.group(1)) if m.group(1) else 0
                e = int(m.group(2)) if m.group(2) else len(SMALL) - 1
                await route.fulfill(status=206, headers={"content-length": str(e - s + 1),
                    "accept-ranges": "bytes", "content-range": f"bytes {s}-{e}/{len(SMALL)}",
                    "content-type": "application/octet-stream"}, body=SMALL[s:e + 1])
            else:
                await route.fulfill(status=200, headers={"content-length": str(len(SMALL)),
                    "accept-ranges": "bytes", "content-type": "application/octet-stream"}, body=SMALL)

        await page.route("**/archive.org/advancedsearch.php*", ia_search)
        await page.route("**/archive.org/metadata/ia-teste-1*", ia_meta)
        await page.route("**/archive.org/download/**", ia_download)

        await page.goto(URL, wait_until="networkidle")

        # 1-2. Catálogo de exemplo + mascote
        st = await state(page)
        check("catálogo de exemplo com 8 itens", len(st["catalogo"]) == 8, f"{len(st['catalogo'])} itens")
        check("mascote Lia com 166 px opacos", await mascot_px(page) == 166, f"{await mascot_px(page)} px")

        # 2b-2c. Marca VStation: título e logo oficial no cabeçalho
        check("título da página é VStation", "VStation" in await page.title(), await page.title())
        logo = await page.evaluate("""() => { const i = document.getElementById('logo'); return i ? {nw: i.naturalWidth, w: Math.round(i.getBoundingClientRect().width), h: Math.round(i.getBoundingClientRect().height)} : null; }""")
        check("logo oficial aparece no cabeçalho", logo is not None and logo["nw"] > 100 and logo["w"] > 100, str(logo))

        # 3-5. Busca e filtros
        await page.fill("#q", "doom")
        await page.wait_for_function("() => document.querySelectorAll('#lista-catalogo .item').length === 1")
        check("busca 'doom' filtra para 1 item", True)
        await page.fill("#q", "")
        await page.select_option("#f-console", "Web")
        await page.wait_for_function("() => document.querySelectorAll('#lista-catalogo .item').length === 1")
        check("filtro por console 'Web' mostra 1 item", True)
        await page.select_option("#f-console", "")
        await page.select_option("#f-tipo", "Demo")
        await page.wait_for_function("() => document.querySelectorAll('#lista-catalogo .item').length === 1")
        check("filtro por tipo 'Demo' mostra 1 item", True)
        await page.select_option("#f-tipo", "")

        # 6-7. Favorito e biblioteca
        await page.click("#lista-catalogo .item >> nth=0 >> button[data-act='fav']")
        await page.click("#lista-catalogo .item >> nth=0 >> button[data-act='bib']")
        st = await state(page)
        check("favoritar + adicionar à biblioteca", len(st["favoritos"]) == 1 and len(st["biblioteca"]) == 1,
              f"favs={len(st['favoritos'])} bib={len(st['biblioteca'])}")
        await page.reload(wait_until="networkidle")
        st = await state(page)
        check("favorito e biblioteca sobrevivem a reload", len(st["favoritos"]) == 1 and len(st["biblioteca"]) == 1)

        # 8. Busca no Archive.org (mock)
        await page.fill("#q", "pong")
        await page.click("#btn-ia")
        await page.wait_for_function("() => window.VF.getState().catalogo.length === 9")
        check("busca no Archive.org (mock) adiciona 1 item ao catálogo", True)

        # 9. Listar arquivos do item IA (mock)
        cards = await page.query_selector_all("#lista-catalogo .item")
        ia_card = None
        for c in cards:
            if "ia-teste-1" in (await c.get_attribute("data-id") or ""):
                ia_card = c
        assert ia_card is not None
        btn_arq = await ia_card.query_selector("button[data-act='arquivos']")
        await btn_arq.click()
        await page.wait_for_function("() => document.querySelector('#lista-catalogo').textContent.includes('teste.bin')")
        check("metadata do Archive.org (mock) lista 2 arquivos", True)

        # 10. Download do arquivo IA: conclui e SHA-1 confere com os metadados
        # (re-busca o card: renderCatalogo() recriou o DOM ao listar os arquivos)
        cards = await page.query_selector_all("#lista-catalogo .item")
        for c in cards:
            if "ia-teste-1" in (await c.get_attribute("data-id") or ""):
                ia_card = c
        btn_dl = await ia_card.query_selector("button[data-act='baixar-arquivo']")
        await btn_dl.click()
        d = await wait_dl(page, 0, "concluido")
        check("download de arquivo IA conclui", d["status"] == "concluido")
        check("SHA-1 do download confere com os metadados", d["sha1"] == SMALL_SHA1, d["sha1"] or "sem sha1")

        # 11. Download segmentado (4 partes) de fixture local
        await page.click("nav button[data-tab='downloads']")
        await page.fill("#url-custom", f"http://127.0.0.1:{PORT}/fixtures/big.bin")
        await page.click("#btn-add-url")
        d = await wait_dl(page, 0, "concluido", timeout=90000)
        check("download segmentado (4 partes) conclui", d["status"] == "concluido" and len(d["parts"]) == 4,
              f"partes={len(d['parts'])}")
        check("SHA-1 do download segmentado confere", d["sha1"] == BIG_SHA1, (d["sha1"] or "")[:12])

        # 12. Pausa e retomada
        await page.fill("#url-custom", f"http://127.0.0.1:{PORT}/fixtures/big.bin")
        await page.click("#btn-add-url")
        await page.wait_for_function(
            "() => { const d = window.VF.getState().downloads[0]; return d && d.status==='baixando' && d.received > 100000 && d.received < d.total; }",
            timeout=30000)
        await page.click("#lista-downloads .item >> nth=0 >> button[data-dact='pausar']")
        await page.wait_for_function("() => window.VF.getState().downloads[0].status === 'pausado'")
        d1 = (await state(page))["downloads"][0]
        await page.wait_for_timeout(600)
        d2 = (await state(page))["downloads"][0]
        check("pausar interrompe o progresso", d1["status"] == "pausado" and d1["received"] > 0 and d1["received"] < d1["total"] and d2["received"] == d1["received"],
              f"received={d1['received']}/{d1['total']}")
        await page.click("#lista-downloads .item >> nth=0 >> button[data-dact='retomar']")
        d = await wait_dl(page, 0, "concluido", timeout=90000)
        check("retomar conclui com SHA-1 correto", d["sha1"] == BIG_SHA1, (d["sha1"] or "")[:12])

        # 13. Cancelar (big.bin, lento o bastante para o clique alcançar)
        await page.fill("#url-custom", f"http://127.0.0.1:{PORT}/fixtures/big.bin")
        await page.click("#btn-add-url")
        await page.wait_for_function(
            "() => { const d = window.VF.getState().downloads[0]; return d && d.status==='baixando' && d.received > 100000; }",
            timeout=30000)
        await page.click("#lista-downloads .item >> nth=0 >> button[data-dact='cancelar']")
        await page.wait_for_function("() => window.VF.getState().downloads[0].status === 'cancelado'")
        check("cancelar marca o download como cancelado", True)

        # 14-15. Ferramenta de checksum
        await page.click("nav button[data-tab='ferramentas']")
        await page.set_input_files("#file-hash", str(FIX / "small.bin"))
        await page.fill("#hash-esperado", SMALL_SHA1)
        await page.click("#btn-hash")
        await page.wait_for_function("() => document.getElementById('hash-resultado').textContent.includes('confere')")
        check("checksum SHA-1 de arquivo conhecido confere", True, SMALL_SHA1[:12])
        await page.fill("#hash-esperado", "00" * 20)
        await page.click("#btn-hash")
        await page.wait_for_function("() => document.getElementById('hash-resultado').textContent.includes('diverge')")
        check("checksum divergente é avisado", True)

        # 16-17. ZIP: listar e extrair
        await page.set_input_files("#file-zip", str(FIX / "test.zip"))
        await page.wait_for_function("() => document.getElementById('zip-lista').textContent.includes('hello.txt')")
        st = await state(page)
        check("ZIP lista 2 entradas (hello.txt e data.bin)", st["zip"] and len(st["zip"]["entries"]) == 2,
              str(st["zip"]["entries"]) if st["zip"] else "sem zip")
        async with page.expect_download() as dl_info:
            await page.click("#zip-lista button[data-zip='0']")
        dl = await dl_info.value
        path = await dl.path()
        content = Path(path).read_bytes()
        check("extrair hello.txt do ZIP devolve o conteúdo certo", content == b"Ol\xc3\xa1, VStation!\n", repr(content[:20]))

        # 18-19. Exportar e importar JSON da biblioteca
        async with page.expect_download() as dl_info:
            await page.click("nav button[data-tab='biblioteca']")
            await page.click("#btn-export-lib")
        dl = await dl_info.value
        exp = json.loads(Path(await dl.path()).read_text(encoding="utf-8"))
        check("export JSON da biblioteca é válido (app vstation)", exp.get("app") == "vstation" and len(exp.get("library", [])) >= 1,
              f"itens={len(exp.get('library', []))}")
        await page.set_input_files("#file-import-lib", str(FIX / "import.json"))
        await page.wait_for_function("() => document.getElementById('lista-biblioteca').textContent.includes('Jogo Importado')")
        check("import JSON válido substitui a biblioteca", True)

        # 20-21. Layout mobile sem overflow
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.click("nav button[data-tab='catalogo']")
        await page.wait_for_timeout(300)
        w = await page.evaluate("() => document.documentElement.scrollWidth")
        check("sem overflow horizontal em 390 px (catálogo)", w <= 390, f"scrollWidth={w}")
        await page.click("nav button[data-tab='downloads']")
        await page.wait_for_timeout(300)
        w = await page.evaluate("() => document.documentElement.scrollWidth")
        check("sem overflow horizontal em 390 px (downloads)", w <= 390, f"scrollWidth={w}")
        await page.set_viewport_size({"width": 1600, "height": 1000})

        await browser.close()

    print()
    print(f"{sum(1 for _, ok, _ in CHECKS if ok)}/{len(CHECKS)} checks OK — erros de JS: {len(errors)}")
    if errors:
        for e in errors:
            print("  JS ERROR:", e)
    print("TUDO OK — zero erros de JS" if all(ok for _, ok, _ in CHECKS) and not errors else "FALHOU — ver checks acima")


if __name__ == "__main__":
    asyncio.run(main())
