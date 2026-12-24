/* Tarjetas visuales en la conversación: gráfico del mercado, cuenta regresiva a la apertura,
   clima animado, alarmas y pendientes, temporizador y el minero. */
(function () {
  "use strict";

  const SVG = "http://www.w3.org/2000/svg";
  const el = (tag, clase, texto) => {
    const e = document.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  };
  const svg = (tag, attrs = {}) => {
    const e = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    return e;
  };
  const numero = (n, dec = 2) => Number(n).toLocaleString("es-PE", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  const relojes = new Set();
  setInterval(() => { for (const f of relojes) f(); }, 1000);

  function marco(tipo, titulo, sub) {
    const t = el("article", `tarjeta-v t-${tipo}`);
    const cab = el("header", "tv-cabeza");
    cab.append(el("span", "tv-titulo", titulo));
    if (sub) cab.append(el("span", "tv-sub", sub));
    t.append(cab);
    return t;
  }

  // ---------------------------------------------------------------- mercado
  function precio(d) {
    const sube = d.cambio_pct >= 0;
    const t = marco("precio", d.simbolo, d.nombre + (d.hora ? ` · ${d.hora}` : ""));
    t.classList.add(sube ? "sube" : "baja");
    const fila = el("div", "tv-fila");
    const dec = d.precio < 10 ? 4 : 2;
    fila.append(el("span", "tv-cifra", numero(d.precio, dec)),
      el("span", "tv-pildora", `${sube ? "▲" : "▼"} ${Math.abs(d.cambio_pct).toFixed(2)}%`));
    t.append(fila);
    const serie = d.serie && d.serie.length > 1 ? d.serie : [d.previo, d.precio];
    const W = 320, H = 96, min = Math.min(...serie, d.previo), max = Math.max(...serie, d.previo);
    const y = (v) => H - 6 - ((v - min) / ((max - min) || 1)) * (H - 12);
    const x = (i) => (i / (serie.length - 1)) * W;
    const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "tv-grafico", preserveAspectRatio: "none" });
    const id = "g" + Math.random().toString(36).slice(2);
    const defs = svg("defs");
    const grad = svg("linearGradient", { id, x1: 0, y1: 0, x2: 0, y2: 1 });
    grad.append(svg("stop", { offset: "0%", class: "tv-grad-a" }), svg("stop", { offset: "100%", class: "tv-grad-b" }));
    defs.append(grad);
    g.append(defs);
    g.append(svg("line", { x1: 0, x2: W, y1: y(d.previo), y2: y(d.previo), class: "tv-previo" }));
    let linea = `M0 ${y(serie[0])}`;
    serie.forEach((v, i) => { if (i) linea += ` L${x(i).toFixed(1)} ${y(v).toFixed(1)}`; });
    g.append(svg("path", { d: `${linea} L${W} ${H} L0 ${H} Z`, fill: `url(#${id})`, class: "tv-area" }));
    const trazo = svg("path", { d: linea, class: "tv-linea" });
    g.append(trazo);
    g.append(svg("circle", { cx: W, cy: y(serie[serie.length - 1]), r: 3.5, class: "tv-punto" }));
    t.append(g);
    const pie = el("div", "tv-pie");
    pie.append(el("span", "", `Máx ${numero(d.max, dec)}`), el("span", "", `Mín ${numero(d.min, dec)}`),
      el("span", "", `Cierre anterior ${numero(d.previo, dec)}`));
    t.append(pie);
    requestAnimationFrame(() => {
      const largo = trazo.getTotalLength ? trazo.getTotalLength() : 600;
      trazo.style.strokeDasharray = largo;
      trazo.style.strokeDashoffset = largo;
      requestAnimationFrame(() => trazo.classList.add("dibujar"));
    });
    return t;
  }

  function duracion(ms) {
    if (ms < 0) ms = 0;
    const s = Math.floor(ms / 1000), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
    const dos = (n) => String(n).padStart(2, "0");
    return h >= 24 ? `${Math.floor(h / 24)}d ${dos(h % 24)}:${dos(m)}` : `${dos(h)}:${dos(m)}:${dos(ss)}`;
  }

  function apertura(d) {
    const t = marco("apertura", d.etiqueta || "Nueva York", d.abierto ? "El mercado está abierto" : d.hora_local ? `Abre a las ${d.hora_local} hora local` : "");
    const objetivo = new Date(d.objetivo).getTime();
    const cifra = el("div", "tv-reloj", "--:--:--");
    const barra = el("div", "tv-progreso");
    const relleno = el("i");
    barra.append(relleno);
    const total = d.abierto ? 6.5 * 3600e3 : Math.max(1, objetivo - Date.now());
    const tick = () => {
      const falta = objetivo - Date.now();
      cifra.textContent = duracion(falta);
      relleno.style.width = `${Math.min(100, Math.max(0, 100 - (falta / total) * 100)).toFixed(1)}%`;
      if (falta <= 0) { relojes.delete(tick); cifra.textContent = d.abierto ? "Cerrado" : "¡Abrió!"; t.classList.add("llego"); }
    };
    tick();
    relojes.add(tick);
    t.append(cifra, barra);
    return t;
  }

  // ---------------------------------------------------------------- clima
  function claseClima(c) {
    if (c === 0 || c === 1) return "sol";
    if (c === 2) return "sol-nube";
    if (c === 3 || c === 45 || c === 48) return "nube";
    if (c >= 95) return "tormenta";
    if (c >= 71 && c <= 77) return "nieve";
    return "lluvia";
  }

  function clima(d) {
    const tipo = claseClima(d.codigo);
    const t = marco("clima", d.ciudad, d.estado);
    t.classList.add(`clima-${tipo}`);
    const cuerpo = el("div", "tv-fila");
    const icono = el("div", `icono-clima ${tipo}`);
    icono.append(el("i", "sol-disco"), el("i", "nube-a"), el("i", "nube-b"));
    const gotas = el("span", "gotas");
    for (let i = 0; i < 6; i++) gotas.append(el("i"));
    icono.append(gotas, el("i", "rayo"));
    const datos = el("div", "tv-clima-datos");
    datos.append(el("span", "tv-cifra", `${d.temp}°`), el("span", "tv-sub", `Sensación ${d.sensacion}°`));
    cuerpo.append(icono, datos);
    t.append(cuerpo);
    const pie = el("div", "tv-pie");
    pie.append(el("span", "", `Mín ${d.min}°`), el("span", "", `Máx ${d.max}°`));
    if (d.lluvia !== null && d.lluvia !== undefined) pie.append(el("span", "", `Lluvia ${d.lluvia}%`));
    t.append(pie);
    return t;
  }

  // ---------------------------------------------------------------- agenda
  function agenda(d) {
    const t = marco("agenda", "Tu agenda", `${d.alarmas.length} alarmas · ${d.pendientes.length} pendientes`);
    if (d.alarmas.length) {
      const lista = el("ul", "tv-lista");
      for (const a of d.alarmas) {
        const li = el("li", `tv-alarma t-${a.tipo}`);
        li.append(el("span", "tv-hora", a.hora), el("span", "", (a.tipo === "temporizador" ? "Temporizador" : a.cuando) + (a.texto ? ` · ${a.texto}` : "")));
        if (a.repite) li.append(el("span", "tv-chip", a.repite));
        lista.append(li);
      }
      t.append(lista);
    }
    if (d.pendientes.length) {
      const lista = el("ul", "tv-lista tv-pendientes");
      for (const p of d.pendientes) {
        const li = el("li");
        li.append(el("i", "tv-check"), el("span", "", p.texto));
        if (p.cuando) li.append(el("span", "tv-chip", p.cuando));
        lista.append(li);
      }
      t.append(lista);
    }
    if (!d.alarmas.length && !d.pendientes.length) t.append(el("p", "tv-vacio", "Nada pendiente. Día libre."));
    return t;
  }

  function temporizador(d) {
    const t = marco("temporizador", "Temporizador", d.texto || "");
    const fin = new Date(d.fin).getTime();
    const total = d.total * 1000;
    const R = 46, L = 2 * Math.PI * R;
    const g = svg("svg", { viewBox: "0 0 120 120", class: "tv-anillo" });
    g.append(svg("circle", { cx: 60, cy: 60, r: R, class: "fondo-anillo" }));
    const arco = svg("circle", { cx: 60, cy: 60, r: R, class: "arco", "stroke-dasharray": L, "stroke-dashoffset": 0 });
    g.append(arco);
    const texto = svg("text", { x: 60, y: 66, "text-anchor": "middle", class: "anillo-texto" });
    g.append(texto);
    const tick = () => {
      const falta = fin - Date.now();
      const s = Math.max(0, Math.ceil(falta / 1000));
      texto.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      arco.setAttribute("stroke-dashoffset", String(L * (1 - Math.max(0, falta) / total)));
      if (falta <= 0) { relojes.delete(tick); t.classList.add("llego"); }
    };
    tick();
    relojes.add(tick);
    t.append(g);
    return t;
  }

  // ---------------------------------------------------------------- minero
  function minero(d) {
    const t = marco("minero", "Tu minero", d.corrida ? `Última corrida ${d.corrida}` : "Estrategias");
    const chips = el("div", "tv-chips");
    for (const [estado, n] of Object.entries(d.estados || {})) chips.append(el("span", "tv-chip", `${n} ${estado}`));
    chips.append(el("span", "tv-chip", `${d.biblioteca} en biblioteca`));
    t.append(chips);
    if (d.nuevas && d.nuevas.length) {
      t.append(el("p", "tv-etiqueta", "Nuevas aprobadas"));
      const lista = el("ul", "tv-lista");
      for (const n of d.nuevas) { const li = el("li", "tv-nueva"); li.append(el("i", "tv-estrella"), el("span", "", n.titulo)); lista.append(li); }
      t.append(lista);
    }
    if (d.alertas && d.alertas.length) {
      t.append(el("p", "tv-etiqueta", "En alerta"));
      const lista = el("ul", "tv-lista");
      for (const a of d.alertas) {
        const li = el("li", "tv-alerta");
        li.append(el("i", "tv-alerta-punto"), el("span", "", a.titulo));
        if (typeof a.acumulado === "number") li.append(el("span", a.acumulado < 0 ? "tv-neg" : "tv-pos", `${a.acumulado < 0 ? "−" : "+"}$${numero(Math.abs(a.acumulado), 0)}`));
        lista.append(li);
      }
      t.append(lista);
    }
    const c = d.cartera || {};
    if (c.pf) {
      const pie = el("div", "tv-pie");
      pie.append(el("span", "", `PF ${c.pf}`), el("span", "", `Sharpe ${c.sharpe}`), el("span", "", `DD $${numero(Math.abs(c.dd || 0), 0)}`));
      t.append(pie);
    }
    return t;
  }

  const DIBUJOS = { precio, apertura, clima, agenda, temporizador, minero };

  /** Devuelve el elemento de la tarjeta, o null si el tipo no tiene dibujo. */
  window.crearTarjeta = function (datos) {
    const f = DIBUJOS[datos && datos.tipo];
    if (!f) return null;
    try {
      const t = f(datos);
      t.classList.add("entra");
      return t;
    } catch (err) {
      console.warn("Tarjeta:", err);
      return null;
    }
  };
})();
