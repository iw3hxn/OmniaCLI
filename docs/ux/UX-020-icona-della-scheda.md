# UX-020 — L'icona della scheda segue il logo (Opzioni › Whitelabel)

Stato: contratto di design, implementato su `carlo_favicon_2026`. Origine: Carlo, 15/12/2026: «sai cosa si può migliorare? la favicon metterla come il logo, o comunque parametrizzabile». Si appoggia alla sezione Whitelabel del README e a UX-017 (colore); nessun TS o AD collegato.

## 0. Gate

Sì. Lo schermo è banale, ma è il marchio che ogni utente vede in ogni scheda e su ogni pagina, comprese quelle senza accesso.

## 1. Persona e lavoro primario

L'admin della macchina, su desktop, imposta il marchio una volta sola. Lo vedono tutti, clienti del portale compresi, nella scheda del browser e nei preferiti. Lavoro primario: chi apre il pannello riconosce dalla scheda il marchio del pannello, non la «O».

## 2. Decisione

L'icona segue il logo, senza un caricamento separato: il logo è già il parametro (un solo file, una sola rete di controllo, `brand.logo_kind`). Un upload separato servirebbe solo per un logo largo, illeggibile a 16 px; la pagina dice già «meglio quadrato». Rimandato finché non arriva un caso reale.

## 3. Logo per logo

1. **Nessun logo** (anche dopo «Togli il logo»): `<link rel="icon" href="/favicon.ico" …>` e `apple-touch-icon` `/icon-180.png`, byte per byte come prima.
2. **PNG**: icon e apple-touch-icon puntano a `brand.logo` (`/brand/logo?v=…`), con la stessa regola del prefisso della testata di `base.html`.
3. **SVG**: icon punta all'SVG (`type="image/svg+xml"`); nessun apple-touch-icon (iOS vuole un PNG), mai la «O».
4. **Cache**: `?v=<mtime>-<size>` cambia a ogni logo nuovo; /brand/logo resta con `max-age=300` e la sua CSP. La pagina delle Opzioni aggiorna l'icona subito dopo «Usa questo logo» e rimette `/favicon.ico` dopo «Togli il logo».
5. **Pagine senza accesso** (login, invito, link del secondo passo): stessa regola.
6. **Macchina collegata**: l'icona è quella della testata. Attraverso il link, il logo della macchina sotto il prefisso del link; una pagina disegnata qui, il logo di questo pannello.

## 4. Testo

Suggerimento del logo: EN «A PNG or an SVG of at most 256 kB, square looks best; it is also the icon of the browser tab», IT «Un PNG o un SVG di al massimo 256 kB, meglio quadrato; è anche l'icona della scheda del browser».

## 5. HIDE

Nessun campo «Favicon» separato, nessuna anteprima a 16 px, nessun interruttore, nessuna generazione di .ico o PNG multi-dimensione, nessun manifest PWA, nessun cambio a /favicon.ico, /icon-180.png o `_PUBLIC_FILES`.

## 6. Criteri di accettazione

1. Senza logo, l'HTML di login, invito e di una pagina del pannello è identico a quello di prima (FAIL per un byte).
2. Con un PNG: icon e apple-touch-icon portano `/brand/logo?v=…` su tutte e quattro le famiglie di template; la scheda mostra il logo in Chromium e Firefox.
3. Con un SVG: la scheda mostra l'SVG in Chromium e Firefox, nessun apple-touch-icon verso `/icon-180.png`; il risultato su Safari annotato come misurato.
4. Dopo un cambio di logo una navigazione normale mostra l'icona nuova; dopo «Togli il logo» torna la «O».
5. Attraverso un link la scheda mostra il logo della macchina; una pagina disegnata qui quello del pannello.

FAIL anche se compare un campo Favicon separato o se scheda e testata mostrano due marchi diversi.
