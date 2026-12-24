/* La ventana de Jarvis: se conecta al motor por WebSocket y muestra todo en vivo. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const parametros = new URLSearchParams(location.search);
  const clave = parametros.get("t") || sessionStorage.getItem("jarvis-clave") || "";
  if (clave) sessionStorage.setItem("jarvis-clave", clave);

  // Ventana sin marco (pywebview): controles propios y modo mini. En Edge se usa el marco de Windows.
  const marcoPropio = parametros.get("marco") === "propio";
  let ventanaCfg = { tema: localStorage.getItem("jarvis-tema") || "noche", efectos: "alto", vidrio: true };
  let orbe = window.crearOrbe($("orbe"), localStorage.getItem("jarvis-efectos") || "alto");
  const estadoUI = { estado: "iniciando", mudo: false, nombre: "Jarvis", parcial: null, ultimoJarvis: null };

  // ---------------------------------------------------------------- tema y efectos
  const TEMAS = ["noche", "dia", "trading"];
  function temaReal(t) {
    if (t !== "auto") return t;
    const h = new Date().getHours();
    return h >= 7 && h < 18 ? "dia" : "noche";
  }
  function aplicarTema(t) {
    const real = temaReal(t);
    document.body.dataset.tema = real;
    orbe.ponerTema(real);
    $("cinta").hidden = real !== "trading";
    if (real === "trading") cargarCinta();
  }
  function aplicarVentana(v) {
    if (!v) return;
    const guardado = localStorage.getItem("jarvis-tema-ajustes");
    // El tema de Ajustes manda; el botón de la barra lo cambia solo hasta que cambies Ajustes.
    if (guardado !== v.tema) { localStorage.setItem("jarvis-tema-ajustes", v.tema); localStorage.setItem("jarvis-tema", v.tema); }
    ventanaCfg = { ...v, tema: localStorage.getItem("jarvis-tema") || v.tema };
    document.body.dataset.efectos = v.efectos;
    if (localStorage.getItem("jarvis-efectos") !== v.efectos) {
      localStorage.setItem("jarvis-efectos", v.efectos);
      const estado = orbe.estado;
      orbe = window.crearOrbe($("orbe"), v.efectos);
      orbe.ponerEstado(estado || "escuchando");
    }
    document.body.dataset.orbe = orbe.tipo;
    aplicarTema(ventanaCfg.tema);
  }
  document.body.dataset.orbe = orbe.tipo;
  aplicarTema(ventanaCfg.tema);
  setInterval(() => { if (ventanaCfg.tema === "auto") aplicarTema("auto"); }, 5 * 60e3);
  if (marcoPropio) document.body.classList.add("sin-marco");

  // ---------------------------------------------------------------- cinta de trading
  let cintaHasta = 0;
  async function cargarCinta() {
    if (Date.now() < cintaHasta) return;
    cintaHasta = Date.now() + 60e3;
    try {
      const d = await api("/api/mercado");
      if (!d.MNQ && !d.MES) cintaHasta = Date.now() + 10e3;  // sin datos: reintenta pronto
      for (const [sim, id] of [["MNQ", "cintaMNQ"], ["MES", "cintaMES"]]) {
        const m = d[sim];
        if (!m) continue;
        const caja = $(id);
        caja.querySelector("span").textContent = Number(m.precio).toLocaleString("es-PE", { maximumFractionDigits: 2 });
        caja.querySelector("i").textContent = `${m.cambio_pct >= 0 ? "▲" : "▼"} ${Math.abs(m.cambio_pct).toFixed(2)}%`;
        caja.classList.toggle("sube", m.cambio_pct >= 0);
        caja.classList.toggle("baja", m.cambio_pct < 0);
      }
    } catch { /* sin internet: la cinta queda con guiones */ }
  }
  function relojNY() {
    const ahora = new Date();
    const partes = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour12: false,
      weekday: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(ahora).map((p) => [p.type, p.value]));
    const seg = (+partes.hour % 24) * 3600 + (+partes.minute) * 60 + (+partes.second);
    const habil = !["Sat", "Sun"].includes(partes.weekday);
    const abre = 9.5 * 3600, cierra = 16 * 3600;
    let texto;
    if (habil && seg >= abre && seg < cierra) texto = `cierra en ${hms(cierra - seg)}`;
    else if (habil && seg < abre) texto = `abre en ${hms(abre - seg)}`;
    else texto = "cerrado";
    $("cintaNY").querySelector("span").textContent = texto;
  }
  const hms = (s) => `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  setInterval(() => { if (document.body.dataset.tema === "trading") { relojNY(); cargarCinta(); } }, 1000);

  const TEXTOS = {
    iniciando: ["Iniciando", "Preparando a Jarvis…"],
    dormido: ["En espera", "Di “{n}” para despertarlo"],
    escuchando: ["Escuchando", "Habla con naturalidad"],
    pensando: ["Pensando", "Un momento…"],
    hablando: ["Hablando", "Di “Hey Jarvis” para interrumpirlo"],
    mudo: ["Micrófono apagado", "Escríbele, o vuelve a prender el micrófono"],
    caido: ["Sin motor", "Jarvis se detuvo. Revisa los avisos."],
  };

  // ---------------------------------------------------------------- API
  async function api(ruta, opciones = {}) {
    const r = await fetch(ruta, {
      ...opciones,
      headers: { "Content-Type": "application/json", "X-Jarvis": clave, ...(opciones.headers || {}) },
    });
    const texto = await r.text();
    let datos = {};
    try { datos = texto ? JSON.parse(texto) : {}; } catch { datos = {}; }
    if (!r.ok) throw new Error(datos.error || datos.texto || (texto && texto.length < 200 ? texto : `Error ${r.status}`));
    return datos;
  }

  function aviso(texto, tipo = "") {
    const el = document.createElement("div");
    el.className = `toast ${tipo}`;
    el.textContent = texto;
    $("avisos").appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .4s"; }, 3800);
    setTimeout(() => el.remove(), 4300);
  }

  // ---------------------------------------------------------------- estado
  function pintarEstado() {
    const modo = estadoUI.mudo && estadoUI.estado !== "hablando" ? "mudo" : estadoUI.estado;
    const [titulo, ayuda] = TEXTOS[modo] || TEXTOS.escuchando;
    $("estadoTitulo").textContent = titulo;
    $("estadoAyuda").textContent = ayuda.replace("{n}", estadoUI.nombre);
    document.body.dataset.estado = estadoUI.estado;
    document.body.classList.toggle("mudo", estadoUI.mudo);
    const anterior = document.body.dataset.ultimo;
    orbe.ponerEstado(modo === "caido" ? "dormido" : modo);
    if (anterior === "dormido" && (modo === "escuchando" || modo === "pensando")) despertarVisual();
    document.body.dataset.ultimo = modo;
    $("bMic").setAttribute("aria-pressed", String(estadoUI.mudo));
    $("bMic").title = estadoUI.mudo ? "Prender el micrófono" : "Apagar el micrófono";
  }

  function pastilla(id, texto) {
    const el = $(id).querySelector("span");
    el.textContent = texto || "—";
    $(id).title = texto || "";
  }

  // ---------------------------------------------------------------- conversación
  const mensajes = $("mensajes");
  const pegadoAbajo = () => mensajes.scrollHeight - mensajes.scrollTop - mensajes.clientHeight < 80;
  function bajar(forzar) { if (forzar || pegadoAbajo()) requestAnimationFrame(() => { mensajes.scrollTop = mensajes.scrollHeight; }); }

  function hora(t) {
    const d = t ? new Date(t * 1000) : new Date();
    return d.toLocaleTimeString("es-PE", { hour: "numeric", minute: "2-digit" });
  }

  function mensaje(quien, texto, t) {
    $("vacio").hidden = true;
    const abajo = pegadoAbajo();
    const el = document.createElement("div");
    el.className = `msg msg-${quien}`;
    const burbuja = document.createElement("div");
    burbuja.className = "burbuja";
    burbuja.textContent = texto;
    const meta = document.createElement("div");
    meta.className = "meta";
    const quienEl = document.createElement("span");
    quienEl.textContent = (quien === "tu" ? "Tú" : estadoUI.nombre) + " · " + hora(t);
    meta.appendChild(quienEl);
    el.append(burbuja, meta);
    mensajes.appendChild(el);
    bajar(abajo);
    return el;
  }

  function mensajeTu(e) {
    const ultimo = mensajes.lastElementChild;
    let el;
    // Pedazos de una misma frase (pausas cortas) van en la misma burbuja.
    if (ultimo && ultimo.classList.contains("msg-tu") && e.t && ultimo.dataset.t && e.t - Number(ultimo.dataset.t) < 4) {
      el = ultimo;
      el.querySelector(".burbuja").textContent += " " + e.texto;
    } else {
      el = mensaje("tu", e.texto, e.t);
    }
    if (e.t) el.dataset.t = String(e.t);
    if (e.audio) {
      const boton = document.createElement("button");
      boton.className = "etiqueta escuchar";
      boton.title = "Escuchar lo que oí";
      boton.textContent = "▶ oír";
      boton.addEventListener("click", () => {
        const a = new Audio(`/api/audio/${e.audio.id}?t=${encodeURIComponent(clave)}`);
        a.play().catch(() => aviso("Ese audio ya no está guardado.", "mal"));
      });
      el.querySelector(".meta").prepend(boton);
      if (e.audio.voz_db < -42) etiqueta(el, "🎙 muy bajo", "alerta");
      else if (e.audio.saturado > 0.01) etiqueta(el, "🎙 saturado", "alerta");
    }
  }

  function mostrarAlarma(e) {
    $("alarmaTexto").textContent = e.texto || "Alarma";
    $("alarmaPosponer").hidden = e.clase === "temporizador";
    $("alarma").hidden = false;
  }

  function nota(texto, tipo) {
    $("vacio").hidden = true;
    const el = document.createElement("div");
    el.className = `nota ${tipo}`;
    el.textContent = texto;
    mensajes.appendChild(el);
    bajar();
  }

  function etiqueta(el, texto, clase = "") {
    if (!el) return;
    const meta = el.querySelector(".meta");
    const e = document.createElement("span");
    e.className = `etiqueta ${clase}`;
    e.textContent = texto;
    meta.appendChild(e);
  }

  // ---------------------------------------------------------------- subtítulos y despertar
  let subtituloHasta = 0;
  function subtitulo(quien, texto, ms = 5000) {
    const caja = $("subtitulo");
    $("subQuien").textContent = quien;
    // Solo lo último que dijo, para que se lea como subtítulo de película.
    const corto = texto.length > 170 ? "…" + texto.slice(-170).replace(/^\S*\s/, "") : texto;
    $("subTexto").textContent = corto;
    caja.classList.toggle("de-jarvis", quien !== "Tú");
    caja.classList.add("visible");
    subtituloHasta = Date.now() + ms;
  }
  setInterval(() => { if (subtituloHasta && Date.now() > subtituloHasta) { $("subtitulo").classList.remove("visible"); subtituloHasta = 0; } }, 400);

  function despertarVisual() {
    if (orbe.barrido) orbe.barrido();
    const estela = $("estela");
    estela.classList.remove("activa");
    void estela.offsetWidth;  // reinicia la animación
    estela.classList.add("activa");
  }

  function tarjeta(datos) {
    const t = window.crearTarjeta && window.crearTarjeta(datos);
    if (!t) return;
    $("vacio").hidden = true;
    const envoltura = document.createElement("div");
    envoltura.className = "msg jarvis con-tarjeta";
    envoltura.appendChild(t);
    mensajes.appendChild(envoltura);
    bajar(true);
  }

  function respuestaParcial(texto) {
    subtitulo(estadoUI.nombre, texto, 8000);
    if (!estadoUI.parcial) {
      estadoUI.parcial = mensaje("jarvis", "");
      estadoUI.parcial.classList.add("escribiendo");
    }
    estadoUI.parcial.querySelector(".burbuja").textContent = texto;
    bajar();
  }

  function respuestaFinal(texto, t) {
    if (texto) subtitulo(estadoUI.nombre, texto, 4500);
    if (estadoUI.parcial) {
      estadoUI.parcial.classList.remove("escribiendo");
      estadoUI.parcial.querySelector(".burbuja").textContent = texto;
      estadoUI.ultimoJarvis = estadoUI.parcial;
      estadoUI.parcial = null;
    } else {
      estadoUI.ultimoJarvis = mensaje("jarvis", texto, t);
    }
  }

  // ---------------------------------------------------------------- tiempos
  const COLOR_ETAPA = { "oído": "#3ee6a8", turno: "#5f6d82", cerebro: "#7c6cff", voz: "#38dcff" };
  function tiempos(etapas) {
    const total = etapas.total || 0;
    const caja = $("tiempo");
    caja.hidden = false;
    caja.classList.remove("rapido", "medio", "lento");
    caja.classList.add(total < 1.6 ? "rapido" : total < 3 ? "medio" : "lento");
    $("tiempoTotal").textContent = total.toFixed(1);
    const barra = $("tiempoBarra");
    const leyenda = $("tiempoLeyenda");
    barra.replaceChildren();
    leyenda.replaceChildren();
    const suma = Object.entries(etapas).filter(([k]) => k !== "total").reduce((s, [, v]) => s + v, 0) || 1;
    for (const [k, v] of Object.entries(etapas)) {
      if (k === "total") continue;
      const seg = document.createElement("span");
      seg.style.width = `${(v / suma) * 100}%`;
      seg.style.background = COLOR_ETAPA[k] || "#9aa8bc";
      barra.appendChild(seg);
      const l = document.createElement("span");
      const punto = document.createElement("i");
      punto.style.background = COLOR_ETAPA[k] || "#9aa8bc";
      l.append(punto, `${k} ${v.toFixed(1)}`);
      leyenda.appendChild(l);
    }
    etiqueta(estadoUI.ultimoJarvis, `⏱ ${total.toFixed(1)} s`);
  }

  // ---------------------------------------------------------------- eventos del motor
  function evento(e, enVivo = true) {
    switch (e.tipo) {
      case "estado": estadoUI.estado = e.estado; pintarEstado(); break;
      case "tu": mensajeTu(e); if (enVivo) subtitulo("Tú", e.texto, 6000); break;
      case "tarjeta": tarjeta(e.tarjeta); break;
      case "jarvis_parcial": if (enVivo) respuestaParcial(e.texto); break;
      case "jarvis": respuestaFinal(e.texto, e.t); break;
      case "atajo": etiqueta(estadoUI.ultimoJarvis || mensajes.lastElementChild, `⚡ ${e.ms} ms`, "rayo"); break;
      case "tiempos": tiempos(e.etapas); break;
      case "aviso": nota(e.texto, "aviso"); break;
      case "alarma": if (enVivo) mostrarAlarma(e); break;
      case "alarma_fin": $("alarma").hidden = true; break;
      case "error": nota(e.texto, "error"); break;
      case "info": break; // se guarda en el registro, no hace falta en la conversación
      case "cerebro": pastilla("pCerebro", e.motor ? `${nombreMotor(e.motor)} · ${e.modelo}` : "Sin cerebro"); break;
      case "oido": pastilla("pOido", e.texto); break;
      case "voz": pastilla("pVoz", e.texto); break;
      case "microfono": estadoUI.mudo = !!e.silenciado; pintarEstado(); break;
      case "nivel": orbe.nivel(e.mic, e.voz); break;
      case "motor":
        if (e.estado === "caido") { estadoUI.estado = "caido"; pintarEstado(); }
        if (e.estado === "arrancando") { estadoUI.estado = "iniciando"; pintarEstado(); }
        break;
      case "casi": if (enVivo && estadoUI.estado === "dormido") $("estadoAyuda").textContent = "¿Me llamaste? Dilo un poco más claro"; break;
      case "actualizacion": if (enVivo) aviso(e.texto, e.ok === false ? "mal" : ""); break;
      case "listo": break;
      case "memoria": if (enVivo) memoriaCambio(e); break;
      case "casa": if (enVivo && $("cajonCasa").classList.contains("abierto")) cargarCasa(false); break;
    }
  }

  function nombreMotor(m) {
    return { groq: "Groq", gemini: "Gemini", ollama: "Ollama", anthropic: "Claude", openai: "OpenAI", openrouter: "OpenRouter" }[m] || m;
  }

  function foto(f) {
    aplicarVentana(f.ventana);
    estadoUI.nombre = f.nombre || "Jarvis";
    $("marcaNombre").textContent = estadoUI.nombre.toUpperCase();
    const llamar = document.querySelector("#vacio strong");
    if (llamar) llamar.textContent = `“${estadoUI.nombre}”`;
    document.title = estadoUI.nombre;
    mensajes.querySelectorAll(".msg, .nota").forEach((n) => n.remove());
    $("vacio").hidden = false;
    estadoUI.parcial = null;
    estadoUI.ultimoJarvis = null;
    for (const e of f.historial || []) evento(e, false);
    for (const e of Object.values(f.ultimo || {})) evento(e, false);
    pintarEstado();
    bajar(true);
  }

  // ---------------------------------------------------------------- conexión
  let socket = null;
  let espera = 500;
  function conectar() {
    socket = new WebSocket(`ws://${location.host}/ws?t=${encodeURIComponent(clave)}`);
    socket.onopen = () => { espera = 500; $("desconectado").hidden = true; };
    socket.onmessage = (m) => {
      let e;
      try { e = JSON.parse(m.data); } catch { return; }
      if (e.tipo === "foto") foto(e); else evento(e);
    };
    socket.onclose = () => {
      $("desconectado").hidden = false;
      setTimeout(conectar, espera);
      espera = Math.min(espera * 1.6, 5000);
    };
  }
  function enviar(tipo, valor) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ tipo, valor }));
      return true;
    }
    aviso("Jarvis no está conectado todavía.", "mal");
    return false;
  }

  // ---------------------------------------------------------------- controles
  $("redactar").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const texto = $("entrada").value.trim();
    if (!texto) return;
    if (enviar("texto", texto)) $("entrada").value = "";
  });
  document.querySelectorAll(".sugerencias button").forEach((b) =>
    b.addEventListener("click", () => enviar("texto", b.dataset.texto)));
  $("bHablar").addEventListener("click", () => enviar("despertar"));
  $("bCallar").addEventListener("click", () => enviar("callar"));

  // ---------------------------------------------------------------- ventana sin marco y modo mini
  const puente = () => (window.pywebview && window.pywebview.api) || null;
  function mostrarBotonesVentana() {
    if (marcoPropio && puente()) $("ventanaBotones").hidden = false;
  }
  window.addEventListener("pywebviewready", mostrarBotonesVentana);
  mostrarBotonesVentana();
  function modoMini(activar) {
    document.body.classList.toggle("mini", activar);
    // En mini todo el orbe sirve para arrastrar la ventana.
    $("orbeCaja").classList.toggle("pywebview-drag-region", activar);
    $("bSalirMini").hidden = !activar;
    const p = puente();
    if (p) p.mini(activar);
  }
  $("bMini").addEventListener("click", () => modoMini(true));
  $("bSalirMini").addEventListener("click", () => modoMini(false));
  $("orbeCaja").addEventListener("dblclick", () => { if (document.body.classList.contains("mini")) modoMini(false); });
  $("bMinimizar").addEventListener("click", () => { const p = puente(); if (p) p.minimizar(); });
  $("bMaximizar").addEventListener("click", async () => {
    const p = puente();
    if (p) document.body.classList.toggle("maximizada", await p.maximizar());
  });
  $("bCerrarVentana").addEventListener("click", () => { const p = puente(); if (p) p.cerrar(); });
  $("barraArrastre") && $("barraArrastre").addEventListener("dblclick", () => $("bMaximizar").click());
  $("bTema").addEventListener("click", () => {
    const actual = document.body.dataset.tema;
    const siguiente = TEMAS[(TEMAS.indexOf(actual) + 1) % TEMAS.length];
    localStorage.setItem("jarvis-tema", siguiente);
    aplicarTema(siguiente);
    aviso(`Tema ${({ noche: "noche", dia: "día", trading: "trading" })[siguiente]}`, "ok");
  });
  $("alarmaApagar").addEventListener("click", () => { enviar("alarma", "apagar"); $("alarma").hidden = true; });
  $("alarmaPosponer").addEventListener("click", () => { enviar("alarma", "posponer"); $("alarma").hidden = true; });
  $("bDormir").addEventListener("click", () => enviar("dormir"));
  $("bMic").addEventListener("click", () => enviar("silenciar", !estadoUI.mudo));
  $("bLimpiar").addEventListener("click", () => {
    mensajes.querySelectorAll(".msg, .nota").forEach((n) => n.remove());
    $("vacio").hidden = false;
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { cerrarAjustes(); cerrarMemoria(); cerrarCasa(); }
    if (ev.ctrlKey && ev.key.toLowerCase() === "k") { ev.preventDefault(); $("entrada").focus(); }
  });

  // ---------------------------------------------------------------- ajustes
  const GRUPOS = [
    ["Tú", ["nombre", "usuario.nombre", "usuario.tratamiento", "usuario.ciudad"]],
    ["Cerebro", ["cerebro.motor", "cerebro.modelo"]],
    ["Oído", ["audio.microfono", "oido.motor", "oido.modelo_nube", "oido.pistas"]],
    ["Voz", ["voz.motor", "voz.edge_voz", "voz.edge_velocidad"]],
    ["Escucha", ["activacion.umbral", "activacion.por_transcripcion", "activacion.segundos_conversacion", "activacion.interrupcion", "activacion.sonidos"]],
    ["Laptop", ["manos", "ojos", "navegador"]],
    ["Tu minero", ["minero_repo"]],
  ];
  // Listas que se leen del sistema (micrófonos, navegadores): si tardan, los ajustes abren igual.
  const conTiempo = (promesa, ms, defecto) =>
    Promise.race([promesa.catch(() => defecto), new Promise((ok) => setTimeout(() => ok(defecto), ms))]);
  let ajustes = null;
  const cambios = {};
  const llavesNuevas = {};

  async function abrirAjustes() {
    cerrarMemoria(); cerrarCasa();
    $("velo").hidden = false;
    $("cajon").classList.add("abierto");
    $("cajon").setAttribute("aria-hidden", "false");
    try {
      const [a, e, m, n] = await Promise.all([api("/api/ajustes"), api("/api/estado"),
        conTiempo(api("/api/microfonos"), 2500, { microfonos: [] }),
        conTiempo(api("/api/navegadores"), 2500, { navegadores: [] })]);
      ajustes = a;
      const mic = ajustes.campos["audio.microfono"];
      if (mic) mic.opciones = mic.opciones.concat(m.microfonos.map((x) => [x.id, x.nombre]));
      const nav = ajustes.campos["navegador"];
      if (nav) nav.opciones = nav.opciones.concat(n.navegadores.map((x) => [x.nombre, x.nombre + (x.predeterminado ? " (el de Windows)" : "")]));
      pintarAjustes(e);
    } catch (err) {
      $("ajustesCuerpo").textContent = "No pude cargar los ajustes: " + err.message;
    }
  }
  function algunCajon() {
    return ["cajon", "cajonMemoria", "cajonCasa"].some((id) => $(id).classList.contains("abierto"));
  }
  function cerrarAjustes() {
    $("cajon").classList.remove("abierto");
    if (!algunCajon()) $("velo").hidden = true;
    $("cajon").classList.remove("abierto");
    $("cajon").setAttribute("aria-hidden", "true");
  }

  function crear(etiquetaHtml, clase, texto) {
    const el = document.createElement(etiquetaHtml);
    if (clase) el.className = clase;
    if (texto !== undefined) el.textContent = texto;
    return el;
  }

  function campo(nombre, def, valor) {
    const caja = crear("div", "campo");
    const fila = crear("div", "campo-fila");
    const titulo = crear("label", "titulo", def.etiqueta);
    const id = "c-" + nombre.replace(/\W/g, "-");
    titulo.htmlFor = id;
    fila.appendChild(titulo);
    let control;
    const marcar = (v) => { cambios[nombre] = v; $("bGuardar").disabled = false; };
    if (def.tipo === "interruptor") {
      const sw = crear("span", "interruptor");
      control = crear("input");
      control.type = "checkbox";
      control.checked = !!valor;
      control.addEventListener("change", () => marcar(control.checked));
      sw.append(control, crear("span"));
      fila.appendChild(sw);
      caja.appendChild(fila);
    } else if (def.tipo === "deslizador") {
      const mostrar = crear("span", "valor");
      control = crear("input");
      control.type = "range";
      control.min = def.min; control.max = def.max; control.step = def.paso;
      control.value = valor;
      const texto = () => { mostrar.textContent = `${Number(control.value)}${def.unidad ? " " + def.unidad : ""}`; };
      texto();
      control.addEventListener("input", () => { texto(); marcar(Number(control.value)); });
      fila.appendChild(mostrar);
      caja.append(fila, control);
    } else if (def.tipo === "opciones") {
      control = crear("select");
      const opciones = def.opciones.slice();
      if (valor != null && !opciones.some(([v]) => v === valor)) opciones.unshift([valor, String(valor)]);
      for (const [v, t] of opciones) {
        const o = crear("option", "", t);
        o.value = JSON.stringify(v);
        if (v === valor) o.selected = true;
        control.appendChild(o);
      }
      control.addEventListener("change", () => marcar(JSON.parse(control.value)));
      caja.append(fila, control);
    } else {
      control = crear("input");
      control.type = "text";
      control.value = valor ?? "";
      if (def.sugerencias) {
        const lista = crear("datalist");
        lista.id = id + "-lista";
        for (const s of def.sugerencias) { const o = crear("option"); o.value = s; lista.appendChild(o); }
        control.setAttribute("list", lista.id);
        caja.appendChild(lista);
      }
      control.addEventListener("input", () => marcar(control.value));
      caja.append(fila, control);
    }
    control.id = id;
    if (def.ayuda) caja.appendChild(crear("div", "ayuda", def.ayuda));
    return caja;
  }

  function pintarAjustes(estado) {
    const cuerpo = $("ajustesCuerpo");
    cuerpo.replaceChildren();
    Object.keys(cambios).forEach((k) => delete cambios[k]);
    Object.keys(llavesNuevas).forEach((k) => delete llavesNuevas[k]);
    $("bGuardar").disabled = true;

    for (const [titulo, campos] of GRUPOS) {
      const grupo = crear("section", "grupo");
      grupo.appendChild(crear("h3", "", titulo));
      const tarjeta = crear("div", "tarjeta");
      for (const n of campos) if (ajustes.campos[n]) tarjeta.appendChild(campo(n, ajustes.campos[n], ajustes.valores[n]));
      grupo.appendChild(tarjeta);
      cuerpo.appendChild(grupo);
    }

    // Llaves: nunca se muestran; solo si están guardadas.
    const g = crear("section", "grupo");
    g.appendChild(crear("h3", "", "Llaves de la nube"));
    const t = crear("div", "tarjeta");
    for (const [nombre, info] of Object.entries(ajustes.llaves)) {
      const caja = crear("div", "campo");
      const fila = crear("div", "campo-fila");
      fila.append(crear("label", "titulo", info.nombre), crear("span", "ayuda", info.guardada ? "Guardada ✓" : "Sin llave"));
      const input = crear("input", info.guardada ? "guardada" : "");
      input.type = "password";
      input.placeholder = info.guardada ? "Escribe una nueva solo si quieres cambiarla" : "Pega aquí tu llave";
      input.autocomplete = "off";
      input.spellcheck = false;
      input.addEventListener("input", () => { llavesNuevas[nombre] = input.value; $("bGuardar").disabled = false; });
      caja.append(fila, input);
      t.appendChild(caja);
    }
    const nota = crear("div", "campo");
    nota.appendChild(crear("div", "ayuda", "Se guardan solo en el archivo .env de tu laptop. Groq es gratis: console.groq.com/keys"));
    t.appendChild(nota);
    g.appendChild(t);
    cuerpo.appendChild(g);

    // Sistema
    const s = crear("section", "grupo");
    s.appendChild(crear("h3", "", "Sistema"));
    const ts = crear("div", "tarjeta");
    if (estado.windows) {
      const caja = crear("div", "campo");
      const fila = crear("div", "campo-fila");
      const sw = crear("span", "interruptor");
      const input = crear("input");
      input.type = "checkbox";
      input.checked = !!estado.autoarranque;
      input.addEventListener("change", async () => {
        try {
          const r = await api("/api/autoarranque", { method: "POST", body: JSON.stringify({ activo: input.checked }) });
          aviso(r.activo ? "Jarvis arrancará solo al prender la laptop." : "Ya no arrancará solo.", "ok");
        } catch (err) { input.checked = !input.checked; aviso(err.message, "mal"); }
      });
      sw.append(input, crear("span"));
      fila.append(crear("span", "titulo", "Arrancar con Windows"), sw);
      caja.append(fila, crear("div", "ayuda", "Queda junto al reloj, listo para “Jarvis”."));
      ts.appendChild(caja);
    }
    const act = crear("div", "campo");
    const filaAct = crear("div", "campo-fila");
    const botonAct = crear("button", "boton-secundario", "Buscar actualización");
    filaAct.append(crear("span", "titulo", `Versión ${estado.version}`), botonAct);
    const detalle = crear("div", "ayuda", "");
    act.append(filaAct, detalle);
    botonAct.addEventListener("click", async () => {
      if (botonAct.dataset.listo) {
        botonAct.disabled = true;
        await api("/api/actualizar", { method: "POST", body: "{}" }).catch((e) => aviso(e.message, "mal"));
        return;
      }
      botonAct.disabled = true;
      detalle.textContent = "Revisando…";
      try {
        const n = await api("/api/actualizacion");
        if (n.disponible) {
          detalle.textContent = `Hay ${n.cantidad} ${n.cantidad === 1 ? "mejora" : "mejoras"} nuevas:`;
          const lista = crear("ul", "novedades");
          for (const c of n.cambios) lista.appendChild(crear("li", "", c));
          act.appendChild(lista);
          botonAct.textContent = "Actualizar ahora";
          botonAct.dataset.listo = "1";
        } else {
          detalle.textContent = n.motivo || "Ya tienes la última versión.";
        }
      } catch (err) { detalle.textContent = err.message; }
      botonAct.disabled = false;
    });
    ts.appendChild(act);
    const reg = crear("div", "campo");
    const filaReg = crear("div", "campo-fila");
    const botonReg = crear("button", "boton-secundario", "Abrir");
    botonReg.addEventListener("click", () => api("/api/registros", { method: "POST", body: "{}" }).catch(() => {}));
    filaReg.append(crear("span", "titulo", "Registro de lo que pasa por dentro"), botonReg);
    reg.appendChild(filaReg);
    ts.appendChild(reg);
    // Diagnóstico de los últimos turnos (qué oyó, qué hizo, errores, tiempos), para pegarlo donde quieras.
    const diag = crear("div", "campo");
    const filaDiag = crear("div", "campo-fila");
    const botonDiag = crear("button", "boton-secundario", "Copiar");
    const notaDiag = crear("div", "ayuda", "Junta qué oyó, qué hizo, los errores y los tiempos de tus últimos pedidos. No incluye tus llaves ni se envía solo.");
    botonDiag.addEventListener("click", async () => {
      try {
        const r = await api("/api/diagnostico");
        try { await navigator.clipboard.writeText(r.texto); notaDiag.textContent = "Copiado. Pégalo en el chat donde me lo quieras mostrar."; }
        catch { const area = crear("textarea", "diagnostico"); area.value = r.texto; area.rows = 8; diag.appendChild(area); area.select(); notaDiag.textContent = "Selecciona y copia el texto de abajo."; }
      } catch (err) { notaDiag.textContent = err.message; }
    });
    filaDiag.append(crear("span", "titulo", "Diagnóstico de tus últimos pedidos"), botonDiag);
    diag.append(filaDiag, notaDiag);
    ts.appendChild(diag);
    s.appendChild(ts);
    cuerpo.appendChild(s);
  }

  $("bAjustes").addEventListener("click", abrirAjustes);
  $("bCerrarAjustes").addEventListener("click", cerrarAjustes);
  $("velo").addEventListener("click", () => { cerrarAjustes(); cerrarMemoria(); cerrarCasa(); });
  $("bGuardar").addEventListener("click", async () => {
    $("bGuardar").disabled = true;
    try {
      const r = await api("/api/ajustes", {
        method: "POST",
        body: JSON.stringify({ cambios, llaves: llavesNuevas, reiniciar: true }),
      });
      aviso(r.reinicia ? "Guardado. Jarvis se reinicia con los cambios…" : "Guardado.", "ok");
      cerrarAjustes();
    } catch (err) {
      aviso("No se guardó: " + err.message, "mal");
      $("bGuardar").disabled = false;
    }
  });

  // ---------------------------------------------------------------- memoria
  const memoria = { tipos: {}, recuerdos: [], historial: [], nuevos: new Set(), pestana: "recuerdos" };

  function memoriaCambio(e) {
    const abierto = $("cajonMemoria").classList.contains("abierto");
    if (abierto) cargarMemoria();
    else {
      if (e.accion === "recordar" && e.texto) nota(`🧠 Recordaré: ${e.texto}`, "memoria");
      if (e.accion === "olvidar" && e.texto) nota(`🧠 Olvidé: ${e.texto}`, "memoria");
      contarMemoria();
    }
    const c = $("cuentaMemoria");
    c.classList.remove("pulso"); void c.offsetWidth; c.classList.add("pulso");
  }

  async function contarMemoria() {
    try {
      const m = await api("/api/memoria");
      memoria.recuerdos = m.recuerdos;
      pintarCuenta();
    } catch { /* memoria apagada */ }
  }
  function pintarCuenta() {
    const c = $("cuentaMemoria");
    c.textContent = String(memoria.recuerdos.length);
    c.hidden = memoria.recuerdos.length === 0;
  }

  async function cargarMemoria() {
    try {
      const m = await api("/api/memoria");
      memoria.tipos = m.tipos;
      memoria.recuerdos = m.recuerdos;
      memoria.historial = m.historial;
      pintarMemoria();
    } catch (err) {
      $("listaRecuerdos").replaceChildren(crear("div", "vacio-memoria", "La memoria está apagada en este momento."));
    }
  }

  function abrirMemoria() {
    cerrarAjustes(); cerrarCasa();
    $("velo").hidden = false;
    $("cajonMemoria").classList.add("abierto");
    $("cajonMemoria").setAttribute("aria-hidden", "false");
    cargarMemoria();
  }
  function cerrarMemoria() {
    $("cajonMemoria").classList.remove("abierto");
    $("cajonMemoria").setAttribute("aria-hidden", "true");
    if (!algunCajon()) $("velo").hidden = true;
    memoria.nuevos.clear();
  }

  function cuandoFue(t) {
    const d = new Date(t * 1000);
    const hoy = new Date();
    const dias = Math.round((new Date(hoy.toDateString()) - new Date(d.toDateString())) / 86400000);
    const hora = d.toLocaleTimeString("es-PE", { hour: "numeric", minute: "2-digit" });
    if (dias === 0) return `hoy, ${hora}`;
    if (dias === 1) return `ayer, ${hora}`;
    return d.toLocaleDateString("es-PE", { day: "numeric", month: "short" }) + `, ${hora}`;
  }

  function pintarMemoria() {
    pintarCuenta();
    const select = $("nuevoTipo");
    if (!select.options.length) {
      for (const [v, t] of Object.entries(memoria.tipos)) { const o = crear("option", "", t); o.value = v; select.appendChild(o); }
    }
    // Recuerdos agrupados
    const filtro = $("buscarRecuerdo").value.trim().toLowerCase();
    const lista = $("listaRecuerdos");
    lista.replaceChildren();
    const visibles = memoria.recuerdos.filter((r) => !filtro || r.texto.toLowerCase().includes(filtro));
    if (!memoria.recuerdos.length) {
      const v = crear("div", "vacio-memoria");
      v.append("Todavía no recuerdo nada de ti.", crear("br"), "Cuéntame algo o dime ");
      v.appendChild(crear("strong", "", "“recuerda que…”"));
      lista.appendChild(v);
    } else if (!visibles.length) {
      lista.appendChild(crear("div", "vacio-memoria", "Nada coincide con tu búsqueda."));
    }
    for (const [tipo, titulo] of Object.entries(memoria.tipos)) {
      const delTipo = visibles.filter((r) => r.tipo === tipo);
      if (!delTipo.length) continue;
      const grupo = crear("section", "grupo");
      grupo.appendChild(crear("h3", "", `${titulo} · ${delTipo.length}`));
      const tarjeta = crear("div", "tarjeta");
      for (const r of delTipo) tarjeta.appendChild(filaRecuerdo(r));
      grupo.appendChild(tarjeta);
      lista.appendChild(grupo);
    }
    // Historial por día
    const hist = $("listaHistorial");
    hist.replaceChildren();
    if (!memoria.historial.length) hist.appendChild(crear("div", "vacio-memoria", "No hay conversaciones de los últimos 7 días."));
    let diaActual = "";
    for (const h of memoria.historial) {
      const fecha = cuandoFue(h.t).split(",")[0];
      if (fecha !== diaActual) { diaActual = fecha; hist.appendChild(crear("div", "dia", fecha)); }
      const linea = crear("div", `linea-historial ${h.rol}`);
      linea.append(crear("span", "hora", new Date(h.t * 1000).toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" })),
        crear("span", "texto", h.texto));
      hist.appendChild(linea);
    }
    const esHistorial = memoria.pestana === "historial";
    $("bBorrarMemoria").textContent = esHistorial ? "Borrar historial" : "Olvidar todo";
    $("bBorrarMemoria").classList.remove("seguro");
    $("bBorrarMemoria").hidden = esHistorial ? !memoria.historial.length : !memoria.recuerdos.length;
  }

  function filaRecuerdo(r) {
    const fila = crear("div", "recuerdo" + (memoria.nuevos.has(r.id) ? " nuevo" : ""));
    const texto = crear("div", "texto", r.texto);
    texto.title = "Clic para editar";
    texto.addEventListener("click", () => {
      if (texto.isContentEditable) return;
      texto.contentEditable = "true";
      texto.focus();
      document.getSelection().selectAllChildren(texto);
      document.getSelection().collapseToEnd();
    });
    const guardar = async () => {
      if (!texto.isContentEditable) return;
      texto.contentEditable = "false";
      const nuevo = texto.textContent.trim();
      if (!nuevo || nuevo === r.texto) { texto.textContent = r.texto; return; }
      try {
        await api(`/api/memoria/${r.id}`, { method: "PUT", body: JSON.stringify({ texto: nuevo }) });
        aviso("Recuerdo actualizado.", "ok");
      } catch (err) { texto.textContent = r.texto; aviso(err.message, "mal"); }
    };
    texto.addEventListener("blur", guardar);
    texto.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); texto.blur(); }
      if (ev.key === "Escape") { ev.stopPropagation(); texto.textContent = r.texto; texto.contentEditable = "false"; }
    });
    const quitar = crear("button", "quitar", "✕");
    quitar.title = "Olvidar esto";
    quitar.addEventListener("click", async () => {
      try { await api(`/api/memoria/${r.id}`, { method: "DELETE" }); } catch (err) { aviso(err.message, "mal"); }
    });
    fila.append(texto, quitar, crear("div", "cuando", cuandoFue(r.actualizado)));
    return fila;
  }

  $("bMemoria").addEventListener("click", abrirMemoria);
  $("bCerrarMemoria").addEventListener("click", cerrarMemoria);
  $("buscarRecuerdo").addEventListener("input", pintarMemoria);
  document.querySelectorAll(".pestana").forEach((p) => p.addEventListener("click", () => {
    memoria.pestana = p.dataset.pestana;
    document.querySelectorAll(".pestana").forEach((x) => x.classList.toggle("activa", x === p));
    document.querySelectorAll("#memoriaCuerpo [data-panel]").forEach((x) => { x.hidden = x.dataset.panel !== memoria.pestana; });
    pintarMemoria();
  }));
  $("nuevoRecuerdo").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const texto = $("nuevoTexto").value.trim();
    if (!texto) return;
    try {
      const r = await api("/api/memoria", { method: "POST", body: JSON.stringify({ texto, tipo: $("nuevoTipo").value }) });
      memoria.nuevos.add(r.id);
      $("nuevoTexto").value = "";
    } catch (err) { aviso(err.message, "mal"); }
  });
  $("bBorrarMemoria").addEventListener("click", async () => {
    const b = $("bBorrarMemoria");
    if (!b.classList.contains("seguro")) {
      b.classList.add("seguro");
      b.textContent = "¿Seguro? Toca otra vez";
      setTimeout(() => pintarMemoria(), 4000);
      return;
    }
    const que = memoria.pestana === "historial" ? "historial" : "recuerdos";
    try {
      await api(`/api/memoria/borrar/${que}`, { method: "POST", body: JSON.stringify({ confirmar: true }) });
      aviso(que === "historial" ? "Historial borrado." : "Olvidé todo.", "ok");
      cargarMemoria();
    } catch (err) { aviso(err.message, "mal"); }
  });

  // ---------------------------------------------------------------- casa
  const casa = { datos: null };
  const ICONO_FOCO = '<svg viewBox="0 0 24 24"><path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2V16h5v-.1c0-.8.4-1.5 1-2A6 6 0 0 0 12 3Z"/></svg>';
  const ICONO_TELE = '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/></svg>';

  function abrirCasa() {
    cerrarAjustes(); cerrarMemoria();
    $("velo").hidden = false;
    $("cajonCasa").classList.add("abierto");
    $("cajonCasa").setAttribute("aria-hidden", "false");
    cargarCasa(true);
  }
  function cerrarCasa() {
    $("cajonCasa").classList.remove("abierto");
    $("cajonCasa").setAttribute("aria-hidden", "true");
    if (!algunCajon()) $("velo").hidden = true;
  }
  async function cargarCasa(primeraVez) {
    try {
      let d = await api("/api/casa");
      if (primeraVez && !d.focos.length && !d.tele) {
        $("casaCuerpo").replaceChildren(crear("p", "cargando", "Buscando tus focos y tu tele en el wifi…"));
        d = await api("/api/casa/buscar", { method: "POST", body: "{}" });
      }
      casa.datos = d;
      pintarCasa();
    } catch (err) {
      $("casaCuerpo").replaceChildren(crear("div", "vacio-memoria", err.message));
    }
  }
  async function ordenCasa(ruta, cuerpo) {
    try {
      const r = await api(ruta, { method: "POST", body: JSON.stringify(cuerpo) });
      casa.datos = r;
      pintarCasa();
      return r;
    } catch (err) { aviso(err.message, "mal"); return null; }
  }

  function colorCss(f) {
    if (f.color) return `rgb(${f.color.join(",")})`;
    if (f.temperatura && f.temperatura > 4500) return "#dfeeff";
    return "#ffd27a";
  }

  function pintarCasa() {
    const d = casa.datos;
    const cuerpo = $("casaCuerpo");
    cuerpo.replaceChildren();
    const prendidos = d.focos.filter((f) => f.encendido).length;
    $("casaSub").textContent = d.focos.length
      ? `${d.focos.length} ${d.focos.length === 1 ? "foco" : "focos"}${prendidos ? `, ${prendidos} prendidos` : ""}${d.tele ? " y tu tele" : ""}${d.firetv ? " y el Fire TV" : ""}`
      : "Tus focos y tu tele, en tu wifi.";

    if (!d.focos.length && !d.tele) {
      const v = crear("div", "vacio-memoria");
      v.append("No encontré focos WiZ ni la tele.", crear("br"),
        "Revisa que la laptop esté en el mismo wifi. Si Windows preguntó por el firewall, permite a Jarvis en redes privadas.");
      cuerpo.appendChild(v);
      cuerpo.appendChild(pintarFocoPorIp());
      return;
    }

    if (d.focos.length) {
      const todas = crear("div", "todas");
      const on = crear("button", "boton-secundario", "Prender todas");
      on.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: "prender" }));
      const off = crear("button", "boton-secundario", "Apagar todas");
      off.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: "apagar" }));
      todas.append(on, off);
      cuerpo.appendChild(todas);
    }

    for (const cuarto of d.cuartos) {
      const focos = d.focos.filter((f) => f.cuarto === cuarto);
      const encendidos = focos.filter((f) => f.encendido);
      const caja = crear("section", "cuarto");
      const cabeza = crear("div", "cuarto-cabeza");
      const bombilla = crear("button", "bombilla" + (encendidos.length ? " prendida" : ""));
      bombilla.style.border = "0";
      bombilla.innerHTML = ICONO_FOCO;
      if (encendidos.length) bombilla.style.setProperty("--luz", colorCss(encendidos[0]));
      bombilla.title = encendidos.length ? "Apagar" : "Prender";
      bombilla.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: encendidos.length ? "apagar" : "prender", donde: cuarto }));
      const nombre = crear("div", "nombre", cuarto);
      nombre.title = "Clic para renombrar el cuarto";
      editable(nombre, cuarto, async (nuevo) => {
        for (const f of focos) await api(`/api/casa/foco/${f.mac}`, { method: "PUT", body: JSON.stringify({ cuarto: nuevo }) });
        cargarCasa(false);
      });
      cabeza.append(bombilla, nombre, crear("span", "cuantos", `${encendidos.length}/${focos.length}`));
      caja.appendChild(cabeza);

      const fila = crear("div", "fila-brillo");
      const rango = crear("input");
      rango.type = "range"; rango.min = 10; rango.max = 100; rango.step = 5;
      rango.value = (encendidos[0] || focos[0]).brillo || 50;
      const valor = crear("span", "valor", `${rango.value}%`);
      rango.addEventListener("input", () => { valor.textContent = `${rango.value}%`; });
      rango.addEventListener("change", () => ordenCasa("/api/casa/luces", { accion: "prender", donde: cuarto, brillo: Number(rango.value) }));
      fila.append(rango, valor);
      caja.appendChild(fila);

      const muestras = crear("div", "muestras");
      for (const [nombreTemp, clase] of [["blanco calido", "calido"], ["blanco frio", "frio"]]) {
        const b = crear("button", `muestra ${clase}`);
        b.title = nombreTemp;
        b.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: "prender", donde: cuarto, color: nombreTemp }));
        muestras.appendChild(b);
      }
      if (focos.some((f) => f.tiene_color)) {
        for (const [nombreColor, rgb] of Object.entries(d.colores)) {
          const b = crear("button", "muestra");
          b.style.background = `rgb(${rgb.join(",")})`;
          b.title = nombreColor;
          b.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: "prender", donde: cuarto, color: nombreColor }));
          muestras.appendChild(b);
        }
      }
      caja.appendChild(muestras);

      const escenas = crear("div", "escenas");
      for (const e of d.escenas) {
        const b = crear("button", "escena", e === "concentracion" ? "concentración" : e === "luz de dia" ? "luz de día" : e === "romantico" ? "romántico" : e);
        b.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: "prender", donde: cuarto, escena: e }));
        escenas.appendChild(b);
      }
      caja.appendChild(escenas);

      if (focos.length > 1 || d.cuartos.length > 1) {
        const lista = crear("div", "focos-lista");
        for (const f of focos) {
          const ff = crear("div", "foco-fila");
          const punto = crear("span", "punto" + (f.encendido ? " on" : ""));
          if (f.encendido) punto.style.setProperty("--luz", colorCss(f));
          const n = crear("span", "n", f.nombre);
          n.title = "Clic para renombrar";
          editable(n, f.nombre, async (nuevo) => {
            await api(`/api/casa/foco/${f.mac}`, { method: "PUT", body: JSON.stringify({ nombre: nuevo }) });
            cargarCasa(false);
          });
          const mover = crear("select");
          mover.title = "Mover a otro cuarto";
          for (const c of [...d.cuartos, "+ Cuarto nuevo"]) { const o = crear("option", "", c); o.value = c; if (c === cuarto) o.selected = true; mover.appendChild(o); }
          mover.addEventListener("change", async () => {
            let destino = mover.value;
            if (destino === "+ Cuarto nuevo") destino = (prompt("Nombre del cuarto") || "").trim();
            if (!destino) { mover.value = cuarto; return; }
            await api(`/api/casa/foco/${f.mac}`, { method: "PUT", body: JSON.stringify({ cuarto: destino }) });
            cargarCasa(false);
          });
          const alternar = crear("button", "boton-texto", f.encendido ? "Apagar" : "Prender");
          alternar.addEventListener("click", () => ordenCasa("/api/casa/luces", { accion: f.encendido ? "apagar" : "prender", donde: f.mac }));
          ff.append(punto, n, mover, alternar);
          lista.appendChild(ff);
        }
        caja.appendChild(lista);
      }
      cuerpo.appendChild(caja);
    }

    if (d.tele) cuerpo.appendChild(pintarTele(d.tele));
    if (d.firetv) cuerpo.appendChild(pintarFire(d.firetv));
    cuerpo.appendChild(pintarFocoPorIp());
  }

  // Plan B para un foco que no aparece al buscar: su IP está en la app WiZ.
  function pintarFocoPorIp() {
    const caja = crear("section", "foco-ip");
    caja.appendChild(crear("p", "ayuda-casa", "¿Falta un foco? En la app WiZ toca el foco, entra a Ajustes > Información del dispositivo, copia su IP y agrégalo aquí."));
    const fila = crear("div", "enlazar");
    const ip = crear("input");
    ip.placeholder = "192.168.1.25"; ip.inputMode = "decimal"; ip.autocomplete = "off"; ip.spellcheck = false;
    const boton = crear("button", "boton-secundario", "Agregar foco");
    const agregar = async () => {
      const valor = ip.value.trim();
      if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(valor)) { aviso("Escribe la IP como en la app WiZ, por ejemplo 192.168.1.25", "mal"); ip.focus(); return; }
      boton.disabled = true; boton.textContent = "Probando…";
      const r = await ordenCasa("/api/casa/foco_ip", { ip: valor });
      boton.disabled = false; boton.textContent = "Agregar foco";
      if (r) aviso(r.texto, "ok");
    };
    boton.addEventListener("click", agregar);
    ip.addEventListener("keydown", (e) => { if (e.key === "Enter") agregar(); });
    fila.append(ip, boton);
    caja.appendChild(fila);
    return caja;
  }

  function pintarFire(f) {
    const caja = crear("section", "tele");
    const cabeza = crear("div", "tele-cabeza");
    const icono = crear("div", "bombilla" + (f.conectado ? " prendida" : ""));
    icono.innerHTML = ICONO_TELE;
    icono.style.setProperty("--luz", "#ff9a3c");
    const n = crear("div", "n");
    n.append(crear("b", "", f.nombre || "Fire TV"), crear("span", "", "Fire TV" + (f.modelo ? ` · ${f.modelo}` : "")));
    cabeza.append(icono, n);
    caja.appendChild(cabeza);
    const orden = (accion, extra = {}) => ordenCasa("/api/casa/firetv", { accion, ...extra });
    if (!f.conectado) {
      caja.appendChild(crear("p", "ayuda-casa", f.pasos));
      const fila = crear("div", "enlazar");
      const boton = crear("button", "boton-principal", "Conectar");
      boton.addEventListener("click", async () => {
        boton.disabled = true;
        boton.textContent = "Mira la tele y acepta…";
        const r = await ordenCasa("/api/casa/firetv/conectar", {});
        boton.disabled = false;
        boton.textContent = "Conectar";
        if (r) aviso(r.texto, "ok");
      });
      fila.append(boton);
      caja.appendChild(fila);
      return caja;
    }
    const control = crear("div", "control-tele");
    const botones = [["encender", "Prender", () => orden("prender")], ["", "Apagar", () => orden("apagar")],
      ["", "Vol −", () => orden("bajar", { cantidad: 2 })], ["", "Vol +", () => orden("subir", { cantidad: 2 })],
      ["", "Inicio", () => orden("inicio")], ["", "Atrás", () => orden("atras")], ["", "Pausa", () => orden("pausa")]];
    for (const [clase, texto, accion] of botones) {
      const b = crear("button", clase, texto);
      b.addEventListener("click", accion);
      control.appendChild(b);
    }
    caja.appendChild(control);
    const apps = crear("div", "apps-tele");
    for (const app of f.apps) {
      const b = crear("button", "", app);
      b.addEventListener("click", () => orden("abrir", { app }));
      apps.appendChild(b);
    }
    caja.appendChild(apps);
    return caja;
  }

  let teleEsperaCodigo = false;  // la tele ya muestra el código: la casilla sigue visible aunque el panel se repinte
  function pintarTele(t) {
    const caja = crear("section", "tele");
    const cabeza = crear("div", "tele-cabeza");
    const icono = crear("div", "bombilla" + (t.encendida ? " prendida" : ""));
    icono.innerHTML = ICONO_TELE;
    icono.style.setProperty("--luz", "#9d8cff");
    const n = crear("div", "n");
    n.append(crear("b", "", t.nombre || "Tele"),
      crear("span", "", { googletv: "Google TV", vidaa: "VIDAA", desconocido: "Sistema desconocido" }[t.sistema] + (t.modelo ? ` · ${t.modelo}` : "")));
    cabeza.append(icono, n);
    caja.appendChild(cabeza);

    const tele = (accion, extra = {}) => ordenCasa("/api/casa/tele", { accion, ...extra });
    if (t.sistema === "googletv" && !t.emparejada) {
      caja.appendChild(crear("p", "ayuda-casa", "Enlázala una sola vez: toca Enlazar y escribe el código que aparece en la tele."));
      const fila = crear("div", "enlazar");
      const codigo = crear("input");
      codigo.maxLength = 6; codigo.placeholder = "CÓDIGO"; codigo.hidden = !teleEsperaCodigo;
      codigo.autocomplete = "off"; codigo.spellcheck = false;
      const boton = crear("button", "boton-principal", teleEsperaCodigo ? "Confirmar" : "Enlazar");
      const confirmar = async () => {
        const valor = codigo.value.replace(/\s/g, "").toUpperCase();
        if (valor.length !== 6) { aviso("Escribe las 6 letras y números que muestra la tele", "mal"); codigo.focus(); return; }
        const r = await ordenCasa("/api/casa/tele/enlazar", { codigo: valor });
        if (r) { teleEsperaCodigo = false; aviso(r.texto, "ok"); pintarCasa(); }
      };
      boton.addEventListener("click", async () => {
        if (!teleEsperaCodigo) {
          const r = await ordenCasa("/api/casa/tele/enlazar", {});
          if (r) { teleEsperaCodigo = true; aviso(r.texto, "ok"); pintarCasa(); }
          return;
        }
        await confirmar();
      });
      codigo.addEventListener("keydown", (e) => { if (e.key === "Enter") confirmar(); });
      fila.append(codigo, boton);
      caja.appendChild(fila);
      if (teleEsperaCodigo) {
        const otra = crear("button", "boton-texto", "Pedir otro código");
        otra.addEventListener("click", () => { teleEsperaCodigo = false; boton.textContent = "Enlazar"; boton.click(); });
        caja.appendChild(otra);
        setTimeout(() => codigo.focus(), 50);
      }
      return caja;
    }
    const control = crear("div", "control-tele");
    const botones = [["encender", t.encendida ? "Apagar" : "Prender", () => tele(t.encendida ? "apagar" : "prender")]];
    if (t.sistema === "googletv") {
      botones.push(["", "Vol −", () => tele("bajar", { cantidad: 2 })], ["", "Vol +", () => tele("subir", { cantidad: 2 })],
        ["", "Silencio", () => tele("silenciar")], ["", "Inicio", () => tele("inicio")], ["", "Atrás", () => tele("atras")],
        ["", "Pausa", () => tele("pausa")]);
    }
    for (const [clase, texto, accion] of botones) {
      const b = crear("button", clase, texto);
      b.addEventListener("click", accion);
      control.appendChild(b);
    }
    caja.appendChild(control);
    const apps = crear("div", "apps-tele");
    for (const app of t.apps) {
      const b = crear("button", "", app);
      b.addEventListener("click", () => tele("abrir", { app }));
      apps.appendChild(b);
    }
    caja.appendChild(apps);
    if (t.sistema === "vidaa") caja.appendChild(crear("p", "ayuda-casa", "Con VIDAA puedo prenderla y abrir apps. Hisense no deja controlar el volumen desde otros equipos."));
    return caja;
  }

  function editable(el, original, guardar) {
    el.addEventListener("click", () => {
      if (el.isContentEditable) return;
      el.contentEditable = "true";
      el.focus();
      document.getSelection().selectAllChildren(el);
    });
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); el.blur(); }
      if (ev.key === "Escape") { ev.stopPropagation(); el.textContent = original; el.contentEditable = "false"; }
    });
    el.addEventListener("blur", async () => {
      if (!el.isContentEditable) return;
      el.contentEditable = "false";
      const nuevo = el.textContent.trim();
      if (!nuevo || nuevo === original) { el.textContent = original; return; }
      try { await guardar(nuevo); } catch (err) { el.textContent = original; aviso(err.message, "mal"); }
    });
  }

  $("bCasa").addEventListener("click", abrirCasa);
  $("bCerrarCasa").addEventListener("click", cerrarCasa);
  $("bBuscarCasa").addEventListener("click", async () => {
    $("bBuscarCasa").disabled = true;
    $("bBuscarCasa").textContent = "Buscando…";
    const r = await ordenCasa("/api/casa/buscar", {});
    if (r) aviso(`Encontré ${r.focos.length} ${r.focos.length === 1 ? "foco" : "focos"}${r.tele ? " y la tele" : ""}.`, "ok");
    $("bBuscarCasa").disabled = false;
    $("bBuscarCasa").textContent = "Buscar equipos";
  });

  pintarEstado();
  conectar();
  contarMemoria();
  window.__jarvis = { get orbe() { return orbe; }, estadoUI, evento, listo: true };
})();
