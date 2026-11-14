// Ordenar cualquier tabla al pulsar su cabecera (panel y laboratorio).
// 1.er clic: números y fechas de mayor a menor, texto de la A a la Z. 2.º clic: al revés.
// El orden elegido se recuerda aunque la tabla se vuelva a pintar (el panel refresca cada 30 s).
(function () {
  const MESES = {ene: 0, feb: 1, mar: 2, abr: 3, may: 4, jun: 5, jul: 6, ago: 7, sep: 8, sept: 8, oct: 9, nov: 10, dic: 11};
  const estado = {};   // clave de la tabla -> {col, dir}

  const st = document.createElement("style");
  st.textContent = "th.orden{cursor:pointer;user-select:none}th.orden:hover{text-decoration:underline}th.orden .fl{font-size:.85em;margin-left:3px}";
  document.head.appendChild(st);

  // Devuelve {t: "n"|"f"|"s"|"v", v} con el valor para comparar.
  function valor(td) {
    if (!td) return {t: "v"};
    if (td.dataset.v !== undefined) return {t: "n", v: parseFloat(td.dataset.v)};
    const s = td.textContent.replace(/\s+/g, " ").trim();
    if (!s || s === "—" || s === "-") return {t: "v"};
    const f = s.match(/^(\d{1,2}) ([a-zñ]+)\.?(?: (\d{2,4}))?(?:,? (\d{1,2}):(\d{2}))?$/i);
    if (f && MESES[f[2].toLowerCase()] !== undefined) {
      let a = f[3] ? +f[3] : new Date().getFullYear(); if (a < 100) a += 2000;
      return {t: "f", v: Date.UTC(a, MESES[f[2].toLowerCase()], +f[1], +(f[4] || 0), +(f[5] || 0))};
    }
    // Número al principio de la celda («+2,94 $», «75.756,1», «+2,94 +0,29R», «59 %»): se ordena por él.
    const n = s.replace(/−/g, "-").match(/^([+-]?)\s*(\d[\d.]*(?:,\d+)?|,\d+)(?![\d/:])/);
    if (n) return {t: "n", v: parseFloat(n[1] + n[2].replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", "."))};
    return {t: "s", v: s.toLowerCase()};
  }

  function clave(tabla) {
    const c = tabla.closest("[id]");
    const cab = [...tabla.tHead.rows[0].cells].map(th => th.dataset.t || th.textContent).join("|");
    return (c ? c.id : "") + "::" + cab;
  }

  function prepararCabecera(tabla) {
    [...tabla.tHead.rows[0].cells].forEach(th => {
      if (th.classList.contains("orden")) return;
      th.dataset.t = th.dataset.t || th.textContent.trim();
      th.classList.add("orden"); if (!th.title) th.title = "Ordenar"; th.setAttribute("aria-sort", "none");
    });
  }

  function ordenar(tabla) {
    const e = estado[clave(tabla)], ths = [...tabla.tHead.rows[0].cells];
    ths.forEach((th, i) => {
      th.querySelector(".fl")?.remove();
      const act = e && e.col === i;
      th.setAttribute("aria-sort", act ? (e.dir > 0 ? "ascending" : "descending") : "none");
      if (act) (th.querySelector(".tit") || th).insertAdjacentHTML("beforeend", `<span class="fl">${e.dir > 0 ? "▲" : "▼"}</span>`);
    });
    if (!e) return;
    const cuerpo = tabla.tBodies[0]; if (!cuerpo) return;
    const filas = [...cuerpo.rows].map(tr => ({tr, x: valor(tr.cells[e.col])}));
    filas.sort((a, b) => {
      if (a.x.t === "v" || b.x.t === "v") return (a.x.t === "v") - (b.x.t === "v");   // vacías siempre al final
      if (a.x.t !== "s" && b.x.t !== "s") return (a.x.v - b.x.v) * e.dir;
      return String(a.x.v).localeCompare(String(b.x.v), "es", {numeric: true}) * e.dir;
    });
    filas.forEach(f => cuerpo.appendChild(f.tr));
  }

  function tipoColumna(tabla, i) {
    const tipos = [...(tabla.tBodies[0]?.rows || [])].map(tr => valor(tr.cells[i]).t).filter(t => t !== "v");
    return tipos.length && tipos.filter(t => t === "s").length <= tipos.length / 2 ? "num" : "txt";
  }

  function revisar(raiz) {
    (raiz.querySelectorAll ? raiz : document).querySelectorAll("table").forEach(tabla => {
      if (!tabla.tHead || !tabla.tHead.rows.length || tabla.dataset.ordenable) return;
      tabla.dataset.ordenable = "1";
      prepararCabecera(tabla);
      ordenar(tabla);
    });
  }

  document.addEventListener("click", ev => {
    const th = ev.target.closest("th.orden"); if (!th) return;
    const tabla = th.closest("table"), i = th.cellIndex, k = clave(tabla), e = estado[k];
    estado[k] = e && e.col === i ? {col: i, dir: -e.dir} : {col: i, dir: tipoColumna(tabla, i) === "num" ? -1 : 1};
    ordenar(tabla);
  });

  new MutationObserver(() => revisar(document)).observe(document.documentElement, {childList: true, subtree: true});
  revisar(document);
})();
