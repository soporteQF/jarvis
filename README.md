# Jarvis

Tu asistente de voz personal, hecho a medida para tu laptop con Windows. Le dices **"Hey Jarvis"**, le hablas como a una persona y responde con voz natural en español de Perú. Abre apps, maneja el volumen y la música, busca en internet, te dice cuánto falta para la apertura de Nueva York y conversa de lo que quieras.

Corre **gratis y en tu PC** por defecto. El "cerebro" (la IA) se cambia con dos líneas de configuración: local con Ollama, o en la nube con Groq, Gemini o Claude.

## Qué hace ya (fase 1)

| Le dices | Qué pasa |
|---|---|
| "Hey Jarvis" · "Oye Jarvis" | Suena un pitido y te escucha. También puedes decirlo de corrido: "Jarvis, abre Spotify". Después de responder sigue escuchando unos segundos, así conversas sin repetir "Hey Jarvis". |
| "Abre Spotify" · "Ábreme Visual Studio Code" · "Entra a YouTube" | Encuentra la app aunque no digas el nombre exacto (lee tu menú Inicio) o abre el sitio. |
| "Cierra Chrome" | La cierra como si tocaras la X (te deja guardar). |
| "Sube el volumen" · "Volumen al 30" · "Silencia" | Volumen exacto de Windows. |
| "Pausa" · "Siguiente canción" · "Pon lofi en YouTube" | Teclas multimedia; en YouTube busca y pone el video. |
| "¿Qué hora es en Nueva York?" · "¿Cuánto falta para la apertura?" | Hora de cualquier ciudad y cuenta regresiva a la sesión de Nueva York (9:30 a 16:00 ET), con fines de semana. |
| "¿Va a llover hoy?" · "¿Qué clima hace en Lima?" | Clima de hoy (Open-Meteo, sin llave). |
| "Busca precio del oro en Google" | Abre la búsqueda en el navegador. |
| "Bloquea la computadora" · "Apaga la computadora" | Bloquea al instante. Apagar y reiniciar **siempre preguntan "¿seguro?"** y dejan 30 segundos para cancelar. |
| "Gracias, Jarvis" · "Eso es todo" | Vuelve a dormir hasta el próximo "Hey Jarvis". |
| "Hey Jarvis" mientras habla · "Para" | Se calla y te escucha. |
| "Abre el Bloc de notas y escribe la lista del súper" · "En Spotify busca Bad Bunny" · "Guarda esto" | Maneja cualquier app: mira qué hay en la ventana, hace clic, escribe y usa atajos de teclado. |
| "Abre el proyecto Atlas" | Lo abre en VS Code (busca tus repositorios en tu PC). |
| "Dile a Claude Code que arregle el login de Atlas" | Abre Claude Code en ese proyecto con la tarea. Usa tu plan de Claude, así que **solo cuando lo pides y con tu "sí"**. |
| "Escríbele a Claude que revise mi minero" | Abre Claude en el navegador y deja el mensaje escrito, sin enviarlo. |
| Cualquier otra cosa: "¿Quién ganó anoche?", "Explícame el VWAP", "Dame una idea para un reel" | Lo piensa la IA. Puede buscar en internet y usar todas las habilidades de arriba por su cuenta. |

Los **atajos** resuelven lo común en milisegundos sin despertar a la IA; solo lo demás va al cerebro. Jarvis nunca dice "listo" si algo falló: responde según lo que de verdad pasó. Lo riesgoso (apagar, comandos de PowerShell, Claude Code) siempre espera tu "sí".

**Velocidad:** después de cada respuesta verás en la ventana una línea como `⏱ oído 0.3 s · turno 0.2 s · cerebro 0.5 s · voz 0.6 s · total 1.6 s`, que dice dónde se va el tiempo. La voz empieza a sonar apenas llegan los primeros trozos de audio, y las frases que más usa ("Listo.", "Un momento.") quedan guardadas para salir al instante. Con tu llave de Groq, el oído también va a la nube (Whisper grande), que es más rápido y entiende mejor que el de tu CPU. Cuando busca en internet o mira una ventana, dice "un momento" para que no haya silencio.

## La ventana


Jarvis abre su propia ventana, sin consola negra:

- **La esfera** en el centro cambia de color y se mueve con tu voz cuando escucha, gira cuando piensa y late con su voz cuando habla.
- **La conversación** en vivo, con lo que entendió, lo que responde (se va escribiendo mientras habla) y cuánto tardó cada respuesta.
- **Escríbele** abajo cuando no quieras hablar. Botones para despertarlo, callarlo, dormirlo y apagar el micrófono.
- **Ajustes** (el engranaje): cerebro, voz peruana o de otro país, velocidad, sensibilidad de "Jarvis", tus llaves de Groq o Gemini (se guardan solo en tu `.env`), arrancar con Windows y actualizar.
- **Memoria** (el cerebro arriba): lo que Jarvis recuerda de ti, por temas. Edítalo con un clic, bórralo o enséñale algo nuevo. También ves el historial de los últimos días.
- **Junto al reloj:** al cerrar la ventana sigue activo en el icono de la barra de tareas. Clic para abrirlo; clic derecho para hablar, apagar el micrófono o salir.

## Memoria

Jarvis recuerda lo que le cuentas que vale la pena: tus gustos, tus proyectos, las personas de tu vida, tus pendientes. Lo usa con naturalidad cuando viene al caso.

- **"Recuerda que mi reunión con el banco es el viernes"**: lo guarda.
- **"Olvida eso"**: borra lo último que guardó. **"Olvida lo del café"**: borra ese tema.
- **"¿Qué te pedí ayer?"**: busca en el historial.

Todo queda en tu laptop, en `datos/memoria.db`; nada se sube a ningún lado salvo lo que el cerebro necesita para responder. Nunca guarda contraseñas, llaves ni tarjetas. El historial se borra solo a los 60 días. Para apagarla: `memoria: false` en `config/jarvis.yaml`.

## Archivos y carpetas

Jarvis va directo al disco, sin leer la pantalla: "abre Descargas", "abre la carpeta Atlas", "abre el último archivo que descargué hoy", "¿qué bajé hoy?", "busca el contrato de alquiler", "muéstrame dónde está el último PDF". Encuentra Descargas, Documentos y Escritorio aunque OneDrive los haya movido. Entiende pedidos de varios pasos en una frase ("entra al explorador, abre Descargas y abre el último archivo") y los hace en orden. Abrir un archivo o carpeta no pide confirmación; un programa o instalador descargado (.exe, .msi…) sí, porque abrirlo lo ejecuta.

## Manejar la laptop

- **Directo, sin mirar la pantalla:** apps, carpetas y archivos en cualquier carpeta o disco (abrir, buscar, crear, mover, copiar, renombrar; borrar va a la papelera y pide tu sí), ventanas (minimizar, maximizar, cerrar, acomodar a un lado, escritorio), páginas de Configuración (wifi, bluetooth, pantalla, sonido, batería, actualizaciones…), brillo, modo oscuro, portapapeles, capturas y estado de la PC.
- **Dentro de cualquier app:** primero lee los botones que la app expone (UI Automation). Si no los ve, lee el texto de la pantalla con el OCR que trae Windows (local y gratis) y, si tampoco, mira una captura con una IA con visión de Groq para saber dónde hacer clic. La ventana de Jarvis se tapa en las capturas.
- **Varios pasos:** revisa el resultado de cada paso ("ventana_ahora" o mirando la pantalla) antes de seguir, y prueba otro camino si algo falla.
- **Siempre pide tu sí:** borrar, instalar, ejecutar programas descargados, PowerShell, apagar y Claude Code.

## Tu casa

Jarvis encuentra solo tus **focos WiZ** y tu **tele** en el wifi (panel Casa, el ícono de la casita). Habla directo con ellos, sin pasar por internet.

- "Prende la luz de la sala", "apaga las luces", "luces al 30%", "pon las luces en azul", "modo cine", "modo relajar".
- "Prende la tele", "pon Netflix en la tele", "sube el volumen de la tele", "silencia la tele".

Los nombres de cuartos de la app WiZ no se pueden leer desde tu wifi, así que en el panel Casa le pones nombre a cada cuarto una vez (clic sobre el nombre) y mueves cada foco a su cuarto.

**La tele:** si es **Google TV**, la enlazas una sola vez (Enlazar en el panel y escribes el código que muestra la tele) y queda con control completo. Si es **VIDAA**, Jarvis la prende y abre Netflix o YouTube; Hisense no deja controlar el volumen de VIDAA desde otros equipos.

La primera vez, Windows puede preguntar si Python puede usar la red: elige **Redes privadas** y permite.

### Fire TV

Jarvis distingue "la tele" (la Hisense con Google TV) del "Fire TV" (o Fire Stick, "el Amazon"). El Fire TV se controla por tu wifi con ADB: prender, apagar, abrir cualquier app instalada, volumen, pausa y moverse por el menú. Se activa una sola vez en el Fire TV: Configuración > Mi Fire TV > Opciones para desarrolladores > Depuración ADB (si no ves esa opción, en Acerca de toca 7 veces el nombre del Fire TV). Luego tocas Conectar en el panel Casa y aceptas el aviso en la tele marcando "Permitir siempre".

No usa Google Home: hablar directo con los focos y la tele por tu wifi es más rápido, funciona sin internet y no necesita tu cuenta de Google.

## Cambiarle el nombre

En Ajustes → Nombre del asistente. Responde a ese nombre dicho en español ("Nova, prende la luz") y sigue respondiendo a "Hey Jarvis".

## Actualizar

**Con un botón:** Ajustes → Buscar actualización → Actualizar ahora. Para eso, la primera vez `instalar.bat` te ofrece dejar la carpeta conectada a GitHub (instala Git si falta y te pide entrar a GitHub una vez).

**Con el ZIP:** descárgalo y extráelo **en la misma carpeta** donde tienes Jarvis, aceptando reemplazar los archivos, y haz doble clic en `instalar.bat`. Tu configuración, tus llaves y los modelos no se tocan.

## Instalar en tu laptop

1. **Descarga el código.** En GitHub: botón verde **Code → Download ZIP**, y descomprímelo donde quieras (por ejemplo `Documentos\jarvis`). Con Git: `git clone https://github.com/soporteQF/jarvis`.
2. **Haz doble clic en `instalar.bat`.** Se abre una ventana negra que no se cierra sola: si algo falla, el mensaje queda en pantalla para que me lo mandes. Si Windows muestra "Windows protegió su PC", toca **Más información → Ejecutar de todas formas**.
   Todo queda dentro de la carpeta de Jarvis, y el instalador **te pregunta antes** de instalar algo en Windows (Python u Ollama con `winget`, el modelo de IA, el acceso directo). Descarga cerca de 1 GB de modelos, más el cerebro local (de 5 a 10 GB según el modelo).
3. **Abre Jarvis** con el acceso directo del escritorio (o el menú Inicio, o `Jarvis.bat`) y di **"Jarvis"**. Para verlo en la consola, como antes: `Jarvis.bat voz`.

> **Cómo decir "Jarvis":** como te salga. Hay dos detectores: el de "Hey Jarvis" en inglés (*"jei yárvis"*, el más rápido) y otro que, mientras Jarvis duerme, escucha frases cortas con un Whisper chico en tu PC y busca "Jarvis" dicho en español. Nada sale a internet. Si se despierta solo, sube `activacion.umbral` a `0.65` o pon `por_transcripcion: false`.

### Requisitos
- Windows 10 u 11, micrófono y parlantes (o audífonos).
- 16 GB de RAM para el cerebro local.
- Internet para la voz peruana natural y para buscar. Sin internet usa una voz local y todo lo demás sigue funcionando.

## Comandos

```text
Jarvis.bat               conversar por voz (lo normal)
Jarvis.bat texto         escribir en vez de hablar (sirve para probar el cerebro)
Jarvis.bat texto --voz   escribir y que responda hablando
Jarvis.bat doctor        revisar que todo esté bien y cómo arreglar lo que falte
Jarvis.bat microfonos    ver tus micrófonos y parlantes
Jarvis.bat decir "Hola"  probar la voz
Jarvis.bat descargar     volver a bajar los modelos
```

## Configurar

Todo está en **`config/jarvis.yaml`** (lo crea el instalador, con un comentario en cada opción). Lo más útil:

- **`config/perfil.md`**: lo que Jarvis sabe de ti (copia `config/perfil.example.md`). Escríbelo como quieras; no se sube a GitHub.
- **`usuario.tratamiento`**: cómo te llama ("Ana", "señor", "jefe").
- **`voz.edge_voz`**: `es-PE-AlexNeural` (hombre, Perú) o `es-PE-CamilaNeural` (mujer, Perú). También hay de México, España y más.
- **`activacion.interrupcion`**: `palabra` si usas parlantes (lo cortas diciendo "Hey Jarvis", así no se escucha a sí mismo) o `voz` si usas audífonos (lo cortas con solo hablar).
- **`habilidades.apps`** y **`habilidades.sitios`**: tus propios nombres para apps y páginas.

### Cerebro gratis en la nube con Groq (si no instalas Ollama)

1. Entra a https://console.groq.com/keys, inicia sesión (sirve tu cuenta de Google) y toca **Create API Key**. Copia la llave (empieza con `gsk_`).
2. Abre el archivo **`.env`** de la carpeta de Jarvis con el Bloc de notas y pega la llave en su línea, sin espacios:
   ```
   GROQ_API_KEY=gsk_tu_llave
   ```
   Guarda. No compartas esa llave con nadie.
3. Abre Jarvis otra vez. Si Ollama no está, Jarvis ve la llave y usa Groq solo; no hace falta tocar `config\jarvis.yaml`.

Sin Ollama y sin llave, Jarvis igual funciona con los atajos (abrir apps, volumen, hora, clima…) y te dice en voz que le falta el cerebro para conversar.

### Elegir el cerebro

| `cerebro.motor` | Costo | Velocidad en tu laptop (estimada) | Necesita |
|---|---|---|---|
| `ollama` (por defecto) | gratis y privado | 3 a 6 s hasta la primera palabra | Ollama y `ollama pull gemma4:e2b` |
| `groq` | capa gratis | cerca de 1 s | `GROQ_API_KEY` en `.env` |
| `gemini` | capa gratis | 1 a 2 s | `GEMINI_API_KEY` en `.env` |
| `anthropic` | de pago | 1 a 2 s | `ANTHROPIC_API_KEY` en `.env` |

Para el oído también puedes poner `oido.motor: groq` (Whisper grande en la nube, gratis y más rápido que en tu CPU).

## Cómo está hecho

```
micrófono → compuerta "Hey Jarvis" → Whisper → detector de turnos → atajos ──→ voz → parlantes
              (openWakeWord)          (oído)   (Silero + Smart Turn)   │      (Edge / Kokoro)
                                                                       └→ IA con herramientas
```

Tomamos lo mejor de cada proyecto revisado:

- **[Pipecat](https://github.com/pipecat-ai/pipecat)** (BSD-2): el motor de conversación en tiempo real, interrumpible, con **Smart Turn v3**, que sabe en español si terminaste la frase o solo hiciste una pausa.
- **[openWakeWord](https://github.com/dscripka/openWakeWord)** (código Apache-2.0): el modelo "hey jarvis". Lo corremos con nuestro propio código liviano (`voz/palabra_clave.py`); mientras Jarvis duerme, nada llega a la transcripción ni a la IA.
- **Jarvis de Nilanjan** (MIT): el enrutador rápido sin IA, las confirmaciones para lo riesgoso y no decir "hecho" sin haberlo hecho.
- **OpenJarvis** (Apache-2.0): el cerebro intercambiable, local o en la nube.
- **Theycallmeinsane/jarvis** (MIT): el instalador que se adapta a tu PC.

```
src/jarvis/
  voz/          palabra_clave.py (Hey Jarvis) · compuerta.py (cuándo escucha) · voz_edge.py · fabrica.py
  habilidades/  sistema.py (apps, volumen, música, apagar) · web.py · tiempo.py · registro.py
  plataforma/   windows.py (acciones reales) · simulada.py (para pruebas)
  cerebro/      fabrica.py (Ollama, Groq, Gemini, Claude…)
  enrutador.py  atajos en español · atajos.py · persona.py (su personalidad) · asistente.py
```

**Agregar una habilidad** es escribir una función `async` que devuelve un `Resultado` y registrarla con una descripción: la IA la puede usar de inmediato, y si la quieres instantánea le agregas una regla al enrutador.

## Pruebas

Cada cambio se prueba solo en GitHub Actions, en **Windows** (como tu laptop) y en Linux: la instalación completa, el detector de "Hey Jarvis" con audio real, la tubería entera (audio de "Hey Jarvis, abre Spotify" → Whisper → turno → acción), la voz peruana, la IA usando herramientas y las acciones reales de Windows. Para correrlas a mano: `pip install -e .[dev]` y luego `pytest`.

## Lo que sigue

1. ~~**Núcleo de voz**~~ ✔ (esta versión)
2. ~~**Manos:**~~ ✔ manejar apps, Claude Code, escribirle a Claude. Falta: ícono en la bandeja del sistema y arranque con Windows.
3. **Memoria que aprende:** tus preferencias y "lo que hablamos ayer" (idea de Hermes Agent).
4. **Tu código, más a fondo:** que te avise por voz cuando Claude Code termine y te resuma lo que hizo.
5. **Casa y celular:** luces y TV con Home Assistant, y el celular como segundo micrófono.

## Licencias

Uso personal. Los modelos preentrenados de openWakeWord, incluido "hey jarvis", se publican bajo CC BY-NC-SA 4.0 (no comercial). Si algún día Jarvis se vuelve un producto, entrenamos una palabra propia (por ejemplo "Oye Jarvis").
