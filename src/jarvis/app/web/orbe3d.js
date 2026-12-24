/* El orbe 3D de Jarvis: una esfera de miles de partículas de luz con profundidad.
   Respira en reposo, se ondula con tu voz, gira cuando piensa y late cuando habla.
   WebGL puro (sin librerías). Si la laptop no tiene WebGL, app.js usa el orbe 2D (orbe.js). */
(function () {
  "use strict";

  const ESTADOS = {
    //            color A            color B            amp   vel   giro  brillo tam
    iniciando: [[0.47, 0.59, 0.75], [0.35, 0.42, 0.62], 0.05, 0.25, 0.15, 0.55, 1.0],
    dormido: [[0.30, 0.40, 0.55], [0.25, 0.28, 0.45], 0.035, 0.12, 0.07, 0.38, 0.85],
    escuchando: [[0.20, 0.86, 1.00], [0.24, 0.92, 0.78], 0.07, 0.55, 0.22, 0.95, 1.05],
    pensando: [[0.54, 0.44, 1.00], [0.22, 0.86, 1.00], 0.11, 1.25, 1.10, 1.0, 1.0],
    hablando: [[0.24, 0.90, 0.74], [0.22, 0.86, 1.00], 0.06, 0.85, 0.30, 1.0, 1.1],
    mudo: [[1.00, 0.36, 0.45], [0.55, 0.25, 0.40], 0.025, 0.2, 0.08, 0.55, 0.9],
  };

  const RUIDO = `
    vec3 mod289(vec3 x){return x-floor(x*(1.0/289.0))*289.0;}
    vec4 mod289(vec4 x){return x-floor(x*(1.0/289.0))*289.0;}
    vec4 permute(vec4 x){return mod289(((x*34.0)+1.0)*x);}
    vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
    float snoise(vec3 v){
      const vec2 C=vec2(1.0/6.0,1.0/3.0); const vec4 D=vec4(0.0,0.5,1.0,2.0);
      vec3 i=floor(v+dot(v,C.yyy)); vec3 x0=v-i+dot(i,C.xxx);
      vec3 g=step(x0.yzx,x0.xyz); vec3 l=1.0-g; vec3 i1=min(g.xyz,l.zxy); vec3 i2=max(g.xyz,l.zxy);
      vec3 x1=x0-i1+C.xxx; vec3 x2=x0-i2+C.yyy; vec3 x3=x0-D.yyy;
      i=mod289(i);
      vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));
      float n_=0.142857142857; vec3 ns=n_*D.wyz-D.xzx;
      vec4 j=p-49.0*floor(p*ns.z*ns.z); vec4 x_=floor(j*ns.z); vec4 y_=floor(j-7.0*x_);
      vec4 x=x_*ns.x+ns.yyyy; vec4 y=y_*ns.x+ns.yyyy; vec4 h=1.0-abs(x)-abs(y);
      vec4 b0=vec4(x.xy,y.xy); vec4 b1=vec4(x.zw,y.zw);
      vec4 s0=floor(b0)*2.0+1.0; vec4 s1=floor(b1)*2.0+1.0; vec4 sh=-step(h,vec4(0.0));
      vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy; vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
      vec3 p0=vec3(a0.xy,h.x); vec3 p1=vec3(a0.zw,h.y); vec3 p2=vec3(a1.xy,h.z); vec3 p3=vec3(a1.zw,h.w);
      vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
      p0*=norm.x; p1*=norm.y; p2*=norm.z; p3*=norm.w;
      vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0); m=m*m;
      return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
    }`;

  const VERTICES = `
    precision highp float;
    attribute vec3 aPos; attribute vec2 aDato;  // aDato.x: semilla, aDato.y: 0 esfera, 1 anillo
    uniform float uT, uAmp, uVel, uGiro, uEnergia, uBarrido, uTam, uEscala, uAspecto, uBrillo, uRespira;
    uniform vec3 uA, uB;
    varying vec3 vColor; varying float vAlfa;
    ${RUIDO}
    mat3 rotY(float a){float c=cos(a),s=sin(a);return mat3(c,0.,-s,0.,1.,0.,s,0.,c);}
    mat3 rotX(float a){float c=cos(a),s=sin(a);return mat3(1.,0.,0.,0.,c,s,0.,-s,c);}
    mat3 rotZ(float a){float c=cos(a),s=sin(a);return mat3(c,s,0.,-s,c,0.,0.,0.,1.);}
    void main(){
      vec3 p = aPos; float anillo = aDato.y;
      float n = snoise(p*1.7 + vec3(0.0, uT*uVel, uT*uVel*0.6));
      float onda = snoise(p*3.4 + vec3(uT*2.1)) * uEnergia;
      if (anillo < 0.5) {
        float r = 1.0 + uAmp*n + 0.22*onda + uRespira;
        p *= r;
        p = rotX(0.38) * rotY(uGiro) * p;
      } else {
        float lado = step(1.5, anillo);
        p *= 1.0 + 0.03*sin(uT*1.3 + aDato.x*40.0) + uEnergia*0.06;
        p = rotX(0.38 + lado*0.9) * rotZ(0.25 - lado*0.6) * rotY(uGiro*(1.6 - lado*2.4) + aDato.x*0.0) * p;
      }
      float cam = 3.4; float z = cam - p.z; float k = uEscala / z;
      gl_Position = vec4(p.x*k/uAspecto, p.y*k, 0.0, 1.0);
      float frente = clamp((p.z + 1.3)/2.6, 0.0, 1.0);
      float barrido = exp(-pow((p.y - uBarrido)*5.0, 2.0)) * step(-1.4, uBarrido);
      float chispa = 0.75 + 0.25*sin(uT*3.0 + aDato.x*60.0);
      gl_PointSize = uTam * (1.2 + 2.4*frente) * (anillo > 0.5 ? 0.8 : 1.0) * (1.0 + barrido*1.4);
      vColor = mix(uB, uA, clamp(0.5 + 0.5*n + frente*0.35, 0.0, 1.0)) + barrido*vec3(0.55);
      vAlfa = (0.18 + 0.82*frente) * uBrillo * chispa * (anillo > 0.5 ? 0.55 : 1.0) + barrido*0.8;
    }`;

  const FRAGMENTOS = `
    precision mediump float;
    varying vec3 vColor; varying float vAlfa;
    uniform float uClaro;
    void main(){
      vec2 c = gl_PointCoord - 0.5; float d = length(c);
      float a = smoothstep(0.5, 0.0, d); a *= a;
      vec3 col = mix(vColor, vColor*0.55, uClaro);
      gl_FragColor = vec4(col * a * vAlfa, a * vAlfa);
    }`;

  function compilar(gl, tipo, fuente) {
    const s = gl.createShader(tipo);
    gl.shaderSource(s, fuente);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || "shader");
    return s;
  }

  class Orbe3D {
    constructor(canvas, opciones = {}) {
      const gl = canvas.getContext("webgl", { alpha: true, antialias: false, premultipliedAlpha: true, powerPreference: "low-power" });
      if (!gl) throw new Error("sin WebGL");
      this.canvas = canvas;
      this.gl = gl;
      this.cantidad = opciones.particulas || 7000;
      this.claro = 0;
      this.estado = "iniciando";
      const e = ESTADOS.iniciando;
      this.actual = { a: e[0].slice(), b: e[1].slice(), amp: e[2], vel: e[3], giroVel: e[4], brillo: e[5], tam: e[6] };
      this.nivelMic = 0; this.nivelVoz = 0; this.energia = 0;
      this.giro = 0; this.t = Math.random() * 50; this.barridoT = -1;
      this.ultimo = performance.now();
      this._prog();
      this._datos();
      this._redimensionar = this._redimensionar.bind(this);
      this._cuadro = this._cuadro.bind(this);
      new ResizeObserver(this._redimensionar).observe(canvas);
      this._redimensionar();
      canvas.addEventListener("webglcontextlost", (ev) => { ev.preventDefault(); this.perdido = true; });
      document.addEventListener("visibilitychange", () => { if (!document.hidden) this._pedir(); });
      this._pedir();
    }

    _prog() {
      const gl = this.gl;
      const p = gl.createProgram();
      gl.attachShader(p, compilar(gl, gl.VERTEX_SHADER, VERTICES));
      gl.attachShader(p, compilar(gl, gl.FRAGMENT_SHADER, FRAGMENTOS));
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || "programa");
      this.p = p;
      this.u = {};
      for (const n of ["uT", "uAmp", "uVel", "uGiro", "uEnergia", "uBarrido", "uTam", "uEscala", "uAspecto", "uBrillo", "uA", "uB", "uClaro", "uRespira"]) {
        this.u[n] = gl.getUniformLocation(p, n);
      }
    }

    _datos() {
      const gl = this.gl;
      const n = this.cantidad;
      const anillos = Math.round(n * 0.12);
      const total = n + anillos * 2;
      const pos = new Float32Array(total * 3);
      const dato = new Float32Array(total * 2);
      const oro = Math.PI * (3 - Math.sqrt(5));
      for (let i = 0; i < n; i++) {  // esfera de Fibonacci: puntos parejos, sin polos amontonados
        const y = 1 - (i / (n - 1)) * 2;
        const r = Math.sqrt(1 - y * y);
        const a = i * oro;
        pos.set([Math.cos(a) * r, y, Math.sin(a) * r], i * 3);
        dato.set([Math.random(), 0], i * 2);
      }
      for (let k = 0; k < 2; k++) {
        for (let i = 0; i < anillos; i++) {
          const a = (i / anillos) * Math.PI * 2;
          const radio = 1.42 + k * 0.16 + (Math.random() - 0.5) * 0.03;
          const idx = n + k * anillos + i;
          pos.set([Math.cos(a) * radio, (Math.random() - 0.5) * 0.02, Math.sin(a) * radio], idx * 3);
          dato.set([Math.random(), 1 + k], idx * 2);
        }
      }
      this.total = total;
      const crear = (arr, nombre, tam) => {
        const b = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, b);
        gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW);
        const loc = gl.getAttribLocation(this.p, nombre);
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, tam, gl.FLOAT, false, 0, 0);
      };
      gl.useProgram(this.p);
      crear(pos, "aPos", 3);
      crear(dato, "aDato", 2);
    }

    ponerEstado(estado) {
      if (estado === this.estado) return;
      if (this.estado === "dormido" && (estado === "escuchando" || estado === "pensando")) this.barrido();
      this.estado = estado;
    }

    ponerTema(tema) { this.claro = tema === "dia" ? 1 : 0; }

    /** Un barrido de luz de abajo hacia arriba (al despertar). */
    barrido() { this.barridoT = 0; }

    nivel(mic, voz) {
      if (typeof mic === "number") this.nivelMic = Math.max(this.nivelMic * 0.6, mic);
      if (typeof voz === "number") this.nivelVoz = Math.max(this.nivelVoz * 0.6, voz);
    }

    _redimensionar() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      const r = this.canvas.getBoundingClientRect();
      this.canvas.width = Math.max(1, Math.round(r.width * dpr));
      this.canvas.height = Math.max(1, Math.round(r.height * dpr));
      this.dpr = dpr;
      this.aspecto = r.width / Math.max(1, r.height);
      this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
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
      if (!this.perdido) this._dibujar();
      if (this.estado === "dormido" && !document.hasFocus()) setTimeout(() => this._pedir(), 66);
      else this._pedir();
    }

    _actualizar(dt) {
      const e = ESTADOS[this.estado] || ESTADOS.escuchando;
      const k = 1 - Math.pow(0.03, dt);
      const c = this.actual;
      for (let i = 0; i < 3; i++) { c.a[i] += (e[0][i] - c.a[i]) * k; c.b[i] += (e[1][i] - c.b[i]) * k; }
      c.amp += (e[2] - c.amp) * k; c.vel += (e[3] - c.vel) * k; c.giroVel += (e[4] - c.giroVel) * k;
      c.brillo += (e[5] - c.brillo) * k; c.tam += (e[6] - c.tam) * k;
      const nivel = this.estado === "hablando" ? this.nivelVoz : this.estado === "escuchando" ? this.nivelMic : 0;
      this.energia += (Math.min(1, nivel * 1.6) - this.energia) * (1 - Math.pow(0.0005, dt));
      this.nivelMic *= Math.pow(0.05, dt); this.nivelVoz *= Math.pow(0.05, dt);
      this.giro += dt * c.giroVel;
      if (this.barridoT >= 0) { this.barridoT += dt * 1.4; if (this.barridoT > 1) this.barridoT = -1; }
      this.canvas.style.setProperty("--energia", this.energia.toFixed(3));
    }

    _dibujar() {
      const gl = this.gl, u = this.u, c = this.actual;
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      if (this.claro) gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      else gl.blendFunc(gl.ONE, gl.ONE);
      gl.useProgram(this.p);
      const respira = this.estado === "dormido" ? Math.sin(this.t * 0.9) * 0.025 : Math.sin(this.t * 1.6) * 0.008;
      gl.uniform1f(u.uT, this.t);
      gl.uniform1f(u.uAmp, c.amp + this.energia * 0.08);
      gl.uniform1f(u.uVel, c.vel);
      gl.uniform1f(u.uGiro, this.giro);
      gl.uniform1f(u.uEnergia, this.energia);
      gl.uniform1f(u.uBarrido, this.barridoT < 0 ? -9 : -1.5 + this.barridoT * 3.0);
      gl.uniform1f(u.uTam, c.tam * this.dpr * (this.canvas.height > 700 ? 1.25 : 1));
      gl.uniform1f(u.uEscala, 1.45);
      gl.uniform1f(u.uAspecto, this.aspecto);
      gl.uniform1f(u.uBrillo, c.brillo * (this.claro ? 1.2 : 1));
      gl.uniform1f(u.uClaro, this.claro);
      gl.uniform1f(u.uRespira, respira);
      gl.uniform3fv(u.uA, c.a);
      gl.uniform3fv(u.uB, c.b);
      gl.drawArrays(gl.POINTS, 0, this.total);
    }
  }

  /** El mejor orbe que aguante la laptop: 3D si hay WebGL y los efectos no están en bajo. */
  window.crearOrbe = function (canvas, efectos) {
    if (efectos !== "bajo") {
      try {
        const o = new Orbe3D(canvas, { particulas: efectos === "medio" ? 3200 : 7000 });
        o.tipo = "3d";
        return o;
      } catch (err) {
        console.warn("Orbe 3D no disponible:", err);
        // Un canvas que ya pidió WebGL no puede dibujar en 2D: se cambia por uno nuevo.
        const nuevo = canvas.cloneNode(false);
        canvas.replaceWith(nuevo);
        canvas = nuevo;
      }
    }
    const o = new window.Orbe(canvas);
    o.tipo = "2d";
    o.barrido = o.barrido || function () {};
    o.ponerTema = o.ponerTema || function () {};
    return o;
  };
})();
