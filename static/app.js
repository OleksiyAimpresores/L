// Captura global de teclado para lector de códigos de barra
// El lector tipo teclado envía caracteres rápidos con un terminador (Enter/Tab)
// Detectamos ráfagas rápidas y las procesamos sin necesidad de textbox activo

let capturaActiva = false;
let buffer = "";
let lastTime = 0;
const MAX_INTERVAL_MS = 80; // umbral mayor para distinguir tipeo humano vs escaneo
let flushTimerId = null;
const FLUSH_IDLE_MS = 300; // cierre por inactividad si no llega Enter/Tab

const btnActivar = document.getElementById("btnActivar");
const btnDesactivar = document.getElementById("btnDesactivar");
const lista = document.getElementById("listaIngresos");

// Referencias de visualización (Último leído)
const lastOT = document.getElementById("lastOT");
const lastPlancha = document.getElementById("lastPlancha");
const lastPliego = document.getElementById("lastPliego");
const lastLado = document.getElementById("lastLado");
const lastColor = document.getElementById("lastColor");

btnActivar.addEventListener("click", () => {
  capturaActiva = true;
  buffer = "";
  btnActivar.disabled = true;
  btnDesactivar.disabled = false;
  try { document.body.focus(); window.focus(); } catch (_) {}
});

btnDesactivar.addEventListener("click", () => {
  capturaActiva = false;
  buffer = "";
  btnActivar.disabled = false;
  btnDesactivar.disabled = true;
});

function esRafagaLectura(delta) {
  return delta < MAX_INTERVAL_MS;
}

window.addEventListener("keydown", (e) => {
  if (!capturaActiva) return;

  const now = Date.now();
  const delta = now - lastTime;
  lastTime = now;

  if (e.key === "Enter" || e.key === "Tab") {
    // Siempre procesar el buffer al presionar Enter/Tab, tanto escáner como manual
    const code = buffer.trim();
    buffer = "";
    if (flushTimerId) { clearTimeout(flushTimerId); flushTimerId = null; }
    if (code.length > 0) {
      onCodigoLeido(code);
    }
    e.preventDefault();
    e.stopPropagation();
    return;
  }

  if (e.key.length === 1) {
    // carácter imprimible
    buffer += e.key; // siempre acumular, sea ráfaga o manual
    if (esRafagaLectura(delta)) {
      e.preventDefault();
      // Programar cierre por inactividad si el lector no envía Enter/Tab
      if (flushTimerId) clearTimeout(flushTimerId);
      flushTimerId = setTimeout(() => {
        const code = buffer.trim();
        buffer = "";
        if (code.length > 0) {
          onCodigoLeido(code);
        }
      }, FLUSH_IDLE_MS);
    } else {
      // Para tipeo manual, solo programar cierre por inactividad sin prevenir default
      if (flushTimerId) clearTimeout(flushTimerId);
      flushTimerId = setTimeout(() => {
        const code = buffer.trim();
        buffer = "";
        if (code.length > 0) {
          onCodigoLeido(code);
        }
      }, FLUSH_IDLE_MS);
    }
  }
});

function normalizaEspacios(str) {
  return str.replace(/\s+/g, " ").trim();
}

function parsePorEspacios(code) {
  const limpio = normalizaEspacios(code);
  const partes = limpio.split(" ");
  return {
    OT: partes[0] || "",
    Plancha: partes[1] || "",
    Pliego: partes[2] || "",
    Lado: partes[3] || "",
    Color: partes[4] || "",
  };
}

async function onCodigoLeido(code) {
  const datos = parsePorEspacios(code);

  // Actualizar "Último leído"
  lastOT.textContent = datos.OT;
  lastPlancha.textContent = datos.Plancha;
  lastPliego.textContent = datos.Pliego;
  lastLado.textContent = datos.Lado;
  lastColor.textContent = datos.Color;

  // Guardado automático
  await guardarIngreso(datos);
}

function flashRowPreview() {
  btnActivar.textContent = "Guardado";
  setTimeout(() => {
    btnActivar.textContent = "Activar lectura";
    // Reactivar captura automáticamente
    capturaActiva = true;
    buffer = "";
    btnActivar.disabled = true;
    btnDesactivar.disabled = false;
    try { document.body.focus(); window.focus(); } catch (_) {}
  }, 600);
}

// Agrega una fila optimista en la parte superior (después del header)
function addOptimisticItem(item) {
  const li = document.createElement("li");
  li.className = "pending";
  const fecha = new Date().toISOString().replace("T", " ").slice(0, 19) + " (pendiente)";
  li.innerHTML = `
      <span>${(item.OT || "")}</span>
      <span>${(item.Plancha || "")}</span>
      <span>${(item.Pliego || "")}</span>
      <span>${(item.Lado || "")}</span>
      <span>${(item.Color || "")}</span>
      <span>${fecha}</span>
    `;
  // Insertar después del header si existe
  const header = lista.querySelector(".header-row");
  if (header && header.nextSibling) {
    lista.insertBefore(li, header.nextSibling);
  } else if (header) {
    lista.appendChild(li);
  } else {
    // Si no hay header, simplemente al inicio
    lista.insertBefore(li, lista.firstChild);
  }
  return li;
}

function removeOptimisticItem() {
  const li = lista.querySelector("li.pending");
  if (li) li.remove();
}

async function guardarIngreso(payload) {
  const body = {
    OT: (payload.OT || "").trim(),
    Plancha: (payload.Plancha || "").trim(),
    Pliego: (payload.Pliego || "").trim(),
    Lado: (payload.Lado || "").trim(),
    Color: (payload.Color || "").trim(),
  };
  // Agregar visualización optimista inmediata
  addOptimisticItem(body);
  flashRowPreview();

  try {
    const res = await fetch("/api/ingresos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (data.ok) {
      // Reconciliar con datos reales desde Intranet
      await cargarIngresos();
      // La re-renderización borra la fila optimista; si por alguna razón no, la removemos
      removeOptimisticItem();
    } else {
      // En caso de error, quitar la fila optimista y avisar
      removeOptimisticItem();
      alert("Error: " + (data.message || "Error desconocido"));
    }
  } catch (err) {
    removeOptimisticItem();
    alert("Error de red: " + err.message);
  }
}

async function cargarIngresos() {
  try {
    const res = await fetch("/api/ingresos");
    const data = await res.json();
    if (data.ok) {
      renderLista(data.data || []);
    }
  } catch (err) {
    console.error(err);
  }
}

function renderLista(items) {
  lista.innerHTML = "";
  const header = document.createElement("li");
  header.className = "header-row";
  header.innerHTML = `
    <span>OT</span>
    <span>Plancha</span>
    <span>Pliego</span>
    <span>Lado</span>
    <span>Color</span>
    <span>Fecha</span>
  `;
  lista.appendChild(header);

  items.forEach((it) => {
    const li = document.createElement("li");
    const fecha = (it.FechaCreacion || "").toString().replace("T", " ");
    li.innerHTML = `
      <span>${it.OT || ""}</span>
      <span>${it.Plancha || ""}</span>
      <span>${it.Pliego || ""}</span>
      <span>${it.Lado || ""}</span>
      <span>${it.Color || ""}</span>
      <span>${fecha}</span>
    `;
    lista.appendChild(li);
  });
}

// Inicializar
cargarIngresos();
// Activar lectura por defecto al cargar
capturaActiva = true;
buffer = "";
btnActivar.disabled = true;
btnDesactivar.disabled = false;
try { document.body.focus(); window.focus(); } catch (_) {}