![VStation](assets/logo.gif)

# 🎮 VStation — Hub de biblioteca de jogos e gerenciador de downloads

![CI](https://github.com/allyxzs/vstation/actions/workflows/ci.yml/badge.svg) ![HTML](https://img.shields.io/badge/HTML-5-orange) ![CSS](https://img.shields.io/badge/CSS-3-blue) ![JS](https://img.shields.io/badge/JS-puro-yellow) ![zero dependências](https://img.shields.io/badge/dependências-zero-brightgreen) ![pt-BR](https://img.shields.io/badge/idioma-pt--BR-green) ![arquivo único](https://img.shields.io/badge/arquivo_único-index.html-blueviolet) ![versão](https://img.shields.io/badge/versão-1.0.0-blue) ![MIT](https://img.shields.io/badge/licença-MIT-green)

Monte sua biblioteca de jogos direto no navegador — catálogo do Internet Archive, downloads segmentados com pausa e retomada, verificação de checksum e extração de .zip — sem instalar nada, sem servidor.

> **Só fontes legais.** O VStation usa apenas coleções **públicas, homebrew e de domínio público do Internet Archive**. Ele **não** baixa jogos comerciais, **não** acessa o NoPayStation e **não** descriptografa nada. Inspirado na ideia do NexPS (hub + gerenciador de downloads), sem a parte de pirataria.

![Demonstração](assets/demo.gif)

## ✨ O que ele faz

- **Catálogo** — 8 itens de exemplo embutidos (Freedoom, SuperTux, Battle for Wesnoth, OpenTTD, Pong homebrew, 2048, Colobot e 0 A.D.), que funcionam até offline; busca por nome, filtros por console e por tipo.
- **Busca no Archive.org** — usa a API pública do Internet Archive (`advancedsearch.php` + `metadata/<id>`): busca coleções públicas, adiciona os resultados ao catálogo e lista os arquivos de cada item (nome, tamanho e SHA-1 quando disponível) para baixar.
- **Biblioteca** — salve itens com “＋ Biblioteca”, favorite com ★, busque e filtre por console; tudo com autosave no navegador e exportar/importar JSON com validação.
- **Gerenciador de downloads** — barra de progresso real (streaming), velocidade e tempo estimado; downloads **segmentados em 4 partes em paralelo** quando o servidor aceita `Range` (a mesma ideia do curl multi do NexPS); **pausar e retomar** sem baixar nada duas vezes (retoma do byte exato com `Range`); cancelar; ou cole uma URL direta de arquivo.
- **Verificação de checksum** — SHA-1/SHA-256 do arquivo baixado (WebCrypto) comparado com o informado nos metadados do Archive.org quando disponível, com aviso quando diverge.
- **Explorar .zip** — lista os arquivos dentro de um `.zip` (entradas stored e deflate) e extrai entradas no navegador, sem servidor.
- **Logo oficial** no cabeçalho (banner com a palavra “vstation” sobre o gradiente preto → vermelho, arte enviada pela Allyson), junto com o **mascote Lia**, com o mesmo mapa 16×16 dos outros Forges.

## 🚀 Como usar

1. Abra o site (ou o `index.html` direto no navegador — não precisa de servidor)
2. O catálogo de exemplo já abre pronto — clique em **⬇ Baixar** num item ou em **🌐 Buscar no Archive.org** para trazer resultados reais
3. Acompanhe tudo na aba **Downloads**: pausa, retoma, cancela e, ao concluir, confere o SHA-1 e salva o arquivo
4. Guarde o que gostou na **Biblioteca** e exporte o JSON para guardar

![Catálogo com o exemplo](assets/print-catalogo.png)
![Download concluído, com SHA-1](assets/print-downloads.png)

## 🛠️ Como funciona

- **Arquivo único** (`index.html`), HTML + CSS + JS puro, **zero dependências**
- O catálogo é uma lista de itens: `id`, `title`, `console`, `type`, `year`, `size`, `sha1`, `url`, `source` e `desc`; os resultados do Archive.org entram com `source: "ia"`
- O download descobre tamanho e suporte a `Range` com um `HEAD`; se o arquivo tem mais de 256 KB e o servidor aceita `Range`, baixa em 4 partes em paralelo, cada uma com seu leitor de stream; a pausa aborta as partes e a retomada recomeça cada parte do byte exato onde parou
- O checksum é calculado com `crypto.subtle.digest` sobre o Blob baixado; o status só vira “concluído” depois do checksum, para não haver corrida
- O leitor de ZIP lê o diretório central (`End of Central Directory`), lista as entradas e extrai com `DecompressionStream("deflate-raw")` (método deflate) ou direto (método stored)
- Biblioteca, favoritos e autosave vivem em `localStorage` (`vstation_library_v1` e `vstation_favs_v1`); o JSON exportado tem o formato próprio `{app:"vstation", version, library, favorites}`
- Nada é enviado para servidor nenhum — as únicas requisições de rede são as que você pede: a API pública do archive.org e os downloads que você inicia

## ✅ Verificação

Testado com Playwright + headless Chromium, **26/26 verificações, zero erros de JS** — com dados locais e API do Archive.org mockada (o headless pode bloquear a rede externa, então os testes de rede usam fixtures locais e rotas interceptadas):

- título VStation e logo oficial visível no cabeçalho; catálogo de exemplo com 8 itens; mascote Lia com 166 pixels opacos;
- busca “doom” filtra para 1 item; filtros por console e por tipo;
- favoritar e adicionar à biblioteca, com persistência após reload;
- busca no Archive.org (mock) adiciona 1 item; metadata (mock) lista 2 arquivos;
- download de arquivo do Archive.org (mock) conclui com SHA-1 igual ao dos metadados;
- download segmentado em 4 partes de um fixture local de 3 MB conclui com SHA-1 correto;
- pausar interrompe o progresso (524.288/3.145.728 bytes, sem avançar enquanto pausado) e retomar conclui com SHA-1 correto; cancelar marca o download como cancelado;
- checksum SHA-1 de arquivo conhecido confere, e checksum divergente é avisado;
- ZIP de teste lista 2 entradas e a extração de `hello.txt` devolve o conteúdo exato;
- export JSON válido (`app: "vstation"`); import JSON válido substitui a biblioteca;
- layout sem overflow horizontal em 390 px de largura (catálogo e downloads).

Prints e GIF acima são capturas reais do app rodando (o print de downloads mostra um download de fixture local, `127.0.0.1`, usado nos testes).

## ⚠️ Limites honestos

- O VStation **só lista e baixa o que é público** — ele não contorna proteção nenhuma e não descriptografa arquivos; se um item do Archive.org for removido ou tiver acesso restrito, o download falha com o erro do servidor.
- A busca no Archive.org depende da **rede e da API pública** (`archive.org`); sem internet, só o catálogo de exemplo funciona.
- A pausa/retomada e os downloads segmentados dependem de o servidor aceitar **`Range`** — sem isso, o download é único e a retomada recomeça do zero.
- Os arquivos baixados ficam na **pasta de downloads do navegador**; a biblioteca guarda só os metadados (nome, console, tamanho, checksum), não os arquivos.
- O checksum só pode ser comparado quando os metadados trazem um SHA-1; sem ele, o app mostra o SHA-1 calculado sem comparação.
- O explorador de ZIP suporta entradas **stored e deflate**; outros métodos de compressão são avisados como não suportados.
- Os itens de exemplo trazem URLs do Archive.org que podem mudar — se um link quebrar, a busca no Archive.org traz o item atualizado.

## 💜 Feito com

VStation é parte da família Forge — feito para o fluxo de pixel art e música do Lia Adventure, junto com o [BeatForge](https://allyxzs.github.io/beatforge/) (beat maker), o [PixelForge](https://allyxzs.github.io/pixelforge/) (editor de pixel art), o [PaletteForge](https://allyxzs.github.io/paletteforge/) (extrator de paletas), o [TileForge](https://allyxzs.github.io/tileforge/) (mapas em tiles), o [SfxForge](https://allyxzs.github.io/sfxforge/) (efeitos sonoros), o [StoryForge](https://allyxzs.github.io/storyforge/) (diálogos e histórias), o [AnimForge](https://allyxzs.github.io/animforge/) (animações de sprites), o [QuestForge](https://allyxzs.github.io/questforge/) (quests) e o [ItemForge](https://allyxzs.github.io/itemforge/) (itens).

Feito com ♥ e JavaScript puro — seus dados nunca saem do seu navegador.
