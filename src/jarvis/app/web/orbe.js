/* La esfera de Jarvis: un núcleo de luz con capas que respiran y reaccionan a tu voz y a la suya.
   Canvas 2D puro, liviano para gráficos integrados. Se pausa cuando la ventana no se ve. */
(function () {
  "use strict";

  const COLORES = {
    iniciando: [120, 150, 190],
    dormido: [78, 98, 130],
    escuchando: [56, 220, 255],
    pensando: [138, 112, 255],
    hablando: [62, 230, 190],
    mudo: [255, 93, 115],
  };

  class Orbe {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.estado = "iniciando";
      this.color = COLORES.iniciando.slice();
      this.objetivo = COLORES.iniciando.slice();
      this.nivelMic = 0;
      this.nivelVoz = 0;
      this.energia = 0;
      this.t = Math.random() * 100;
      this.ultimo = performance.now();
      this.giro = 0;
      this._redimensionar = this._redimensionar.bind(this);
      this._cuadro = this._cuadro.bind(this);
      new ResizeObserver(this._redimensionar).observe(canvas);
      this._redimensionar();
      document.addEventListener("visibilitychange", () => { if (!document.hidden) this._pedir(); });
      this._pedir();
    }

    ponerEstado(estado) {
      this.estado = estado;
      this.objetivo = (COLORES[estado] || COLORES.escuchando).slice();
    }

    nivel(mic, voz) {
      if (typeof mic === "number") this.nivelMic = Math.max(this.nivelMic * 0.6, mic);
      if (typeof voz === "number") this.nivelVoz = Math.max(this.nivelVoz * 0.6, voz);
    }

    _redimensionar() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const r = this.canvas.getBoundingClientRect();
      this.canvas.width = Math.max(1, Math.round(r.width * dpr));
      this.canvas.height = Math.max(1, Math.round(r.height * dpr));
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.ancho = r.width;
      this.alto = r.height;
    }

    _pedir() {
      if (!this._pendiente && !document.hidden) {
        this._pendiente = true;
        requestAnimationFrame(this._cuadro);
      }
    }

    _cuadro(ahora) {
      this._pendiente = false;
      const dt = Math.min(0.05, (ahora - this.ultimo) / 1000);
      this.ultimo = ahora;
      this.t += dt;
      this._actualizar(dt);
      this._dibujar();
      // Dormido y sin foco: menos cuadros para no gastar batería.
      if (this.estado === "dormido" && !document.hasFocus()) {
        setTimeout(() => this._pedir(), 66);
      } else {
        this._pedir();
      }
    }

    _actualizar(dt) {
      const k = 1 - Math.pow(0.02, dt);
      for (let i = 0; i < 3; i++) this.color[i] += (this.objetivo[i] - this.color[i]) * k;
      let meta;
      switch (this.estado) {
        case "escuchando": meta = 0.12 + this.nivelMic * 0.9; break;
        case "hablando": meta = 0.18 + this.nivelVoz * 0.95; break;
        case "pensando": meta = 0.35 + 0.15 * Math.sin(this.t * 6); break;
        case "mudo": meta = 0.04; break;
        default: meta = 0.05 + 0.04 * Math.sin(this.t * 1.3);
      }
      this.energia += (meta - this.energia) * (1 - Math.pow(0.0008, dt));
      this.nivelMic *= Math.pow(0.15, dt);
      this.nivelVoz *= Math.pow(0.15, dt);
      this.giro += dt * (this.estado === "pensando" ? 2.6 : 0.35 + this.energia * 0.8);
    }

    _rgba(a, aclarar = 0) {
      const c = this.color.map((v) => Math.round(v + (255 - v) * aclarar));
      return `rgba(${c[0]},${c[1]},${c[2]},${a})`;
    }

    _dibujar() {
      const { ctx, ancho: w, alto: h } = this;
      const cx = w / 2, cy = h / 2;
      const R = Math.min(w, h) * 0.27;
      const e = this.energia;
      const t = this.t;
      ctx.clearRect(0, 0, w, h);
      ctx.globalCompositeOperation = "lighter";

      // Halo exterior
      const halo = ctx.createRadialGradient(cx, cy, R * 0.4, cx, cy, R * (1.75 + e * 0.5));
      halo.addColorStop(0, this._rgba(0.32 + e * 0.25));
      halo.addColorStop(0.45, this._rgba(0.1 + e * 0.08));
      halo.addColorStop(1, this._rgba(0));
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, cy, R * 2.4, 0, Math.PI * 2);
      ctx.fill();

      // Capas que respiran
      const capas = 4;
      for (let c = 0; c < capas; c++) {
        const fase = c * 1.7;
        const amp = (0.025 + e * 0.16) * (1 - c * 0.12);
        const base = R * (0.86 + c * 0.05);
        ctx.beginPath();
        const pasos = 96;
        for (let i = 0; i <= pasos; i++) {
          const a = (i / pasos) * Math.PI * 2;
          const ruido =
            Math.sin(a * 3 + t * (1.1 + c * 0.3) + fase) * 0.5 +
            Math.sin(a * 5 - t * (1.7 + c * 0.2) + fase * 2) * 0.3 +
            Math.sin(a * 2 + t * 0.7 - fase) * 0.2;
          const r = base * (1 + amp * ruido);
          const x = cx + Math.cos(a + this.giro * (c % 2 ? -0.2 : 0.2)) * r;
          const y = cy + Math.sin(a + this.giro * (c % 2 ? -0.2 : 0.2)) * r;
          if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.closePath();
        const g = ctx.createRadialGradient(cx, cy - R * 0.2, R * 0.1, cx, cy, base * 1.15);
        g.addColorStop(0, this._rgba(0.0));
        g.addColorStop(0.6, this._rgba(0.07 + e * 0.05));
        g.addColorStop(1, this._rgba(0.22 + e * 0.12, c * 0.08));
        ctx.fillStyle = g;
        ctx.fill();
        ctx.strokeStyle = this._rgba(0.18 + e * 0.25, 0.25);
        ctx.lineWidth = 1;
        ctx.stroke();
      }

      // Núcleo
      const nucleo = ctx.createRadialGradient(cx - R * 0.18, cy - R * 0.22, 0, cx, cy, R * 0.95);
      nucleo.addColorStop(0, `rgba(255,255,255,${0.55 + e * 0.35})`);
      nucleo.addColorStop(0.18, this._rgba(0.55 + e * 0.3, 0.45));
      nucleo.addColorStop(0.55, this._rgba(0.16 + e * 0.1));
      nucleo.addColorStop(1, this._rgba(0));
      ctx.fillStyle = nucleo;
      ctx.beginPath();
      ctx.arc(cx, cy, R * (0.95 + e * 0.08), 0, Math.PI * 2);
      ctx.fill();

      ctx.globalCompositeOperation = "source-over";

      // Anillos de interfaz (marcas que giran despacio)
      ctx.save();
      ctx.translate(cx, cy);
      this._anillo(R * 1.42, this.giro * 0.5, 48, 0.035, this._rgba(0.35 + e * 0.3, 0.3), 1.2);
      this._anillo(R * 1.58, -this.giro * 0.3, 3, 0.55, this._rgba(0.18 + e * 0.2, 0.2), 1);
      if (this.estado === "pensando") {
        // Cometa que da vueltas mientras piensa
        const a = this.giro * 1.4;
        const grad = ctx.createConicGradient ? ctx.createConicGradient(a - 1.6, 0, 0) : null;
        if (grad) {
          grad.addColorStop(0, this._rgba(0));
          grad.addColorStop(0.25, this._rgba(0.9, 0.4));
          grad.addColorStop(0.26, this._rgba(0));
          ctx.strokeStyle = grad;
        } else {
          ctx.strokeStyle = this._rgba(0.6, 0.4);
        }
        ctx.lineWidth = 2.2;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.arc(0, 0, R * 1.25, a - 1.6, a);
        ctx.stroke();
      }
      if (this.estado === "escuchando" || this.estado === "hablando") {
        // Barras de audio alrededor
        const nivel = this.estado === "hablando" ? this.nivelVoz : this.nivelMic;
        const n = 72;
        ctx.strokeStyle = this._rgba(0.45, 0.35);
        ctx.lineWidth = 2;
        ctx.lineCap = "round";
        for (let i = 0; i < n; i++) {
          const a = (i / n) * Math.PI * 2 - Math.PI / 2;
          const onda = 0.5 + 0.5 * Math.sin(i * 0.9 + t * 7) * Math.sin(i * 0.37 - t * 3);
          const largo = 3 + nivel * R * 0.32 * onda;
          const r0 = R * 1.22;
          ctx.beginPath();
          ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0);
          ctx.lineTo(Math.cos(a) * (r0 + largo), Math.sin(a) * (r0 + largo));
          ctx.stroke();
        }
      }
      ctx.restore();
    }

    _anillo(radio, giro, marcas, largo, color, grosor) {
      const ctx = this.ctx;
      ctx.strokeStyle = color;
      ctx.lineWidth = grosor;
      const paso = (Math.PI * 2) / marcas;
      for (let i = 0; i < marcas; i++) {
        const a = giro + i * paso;
        ctx.beginPath();
        ctx.arc(0, 0, radio, a, a + paso * largo * (marcas > 10 ? 6 : 1));
        ctx.stroke();
      }
    }
  }

  window.Orbe = Orbe;
})();
