/*
 * Comportamiento de la interfaz (sin bibliotecas, sin nada de Internet): panel plegable, menú del usuario, ojo de la
 * contraseña, tablas (orden, filtro y CSV con la marca del modo de prueba) y la consulta del estado de Trade Republic
 * cada 2 segundos (pantalla 5.4). Nunca abre ventanas emergentes del navegador (alert, confirm, prompt).
 */
(function () {
  "use strict";

  var MODO_PRUEBA = document.body.dataset.modo === "prueba";
  var MARCA = "DATOS DE PRUEBA";

  function token() {
    var campo = document.querySelector("input[name=csrfmiddlewaretoken]");
    return campo ? campo.value : "";
  }

  // ── Panel lateral plegable ────────────────────────────────────────────────────────────────────────────────
  var app = document.getElementById("app");
  var plegar = document.querySelector("[data-plegar]");
  if (app && plegar) {
    if (localStorage.getItem("panelPlegado") === "1") app.classList.add("esta-plegada");
    plegar.addEventListener("click", function () {
      app.classList.toggle("esta-plegada");
      localStorage.setItem("panelPlegado", app.classList.contains("esta-plegada") ? "1" : "0");
      window.dispatchEvent(new Event("resize"));
    });
  }

  // ── Menú del usuario ──────────────────────────────────────────────────────────────────────────────────────
  var botonMenu = document.querySelector("[data-menu]");
  if (botonMenu) {
    var lista = botonMenu.nextElementSibling;
    botonMenu.addEventListener("click", function (e) {
      e.stopPropagation();
      var abierto = !lista.hidden;
      lista.hidden = abierto;
      botonMenu.setAttribute("aria-expanded", String(!abierto));
    });
    document.addEventListener("click", function (e) {
      if (!lista.hidden && !lista.contains(e.target)) { lista.hidden = true; botonMenu.setAttribute("aria-expanded", "false"); }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { lista.hidden = true; botonMenu.setAttribute("aria-expanded", "false"); }
    });
  }

  // ── Ojo de la contraseña ──────────────────────────────────────────────────────────────────────────────────
  document.querySelectorAll("[data-ver-contrasena]").forEach(function (b) {
    b.addEventListener("click", function () {
      var campo = b.parentElement.querySelector("input");
      var ver = campo.type === "password";
      campo.type = ver ? "text" : "password";
      b.setAttribute("aria-pressed", String(ver));
      b.setAttribute("aria-label", ver ? "Ocultar la contraseña" : "Ver la contraseña");
    });
  });

  // ── Tablas: orden por columna, filtro y «Descargar CSV» ───────────────────────────────────────────────────
  function textoCelda(td) { return (td.dataset.valor !== undefined ? td.dataset.valor : td.textContent).trim(); }

  function csvDeTabla(tabla) {
    var filas = [];
    if (MODO_PRUEBA) filas.push("# " + MARCA + " - no son resultados del estudio");
    tabla.querySelectorAll("tr").forEach(function (tr) {
      if (tr.hidden) return;
      var celdas = [];
      tr.querySelectorAll("th, td").forEach(function (c) {
        var t = textoCelda(c).replace(/"/g, '""');
        celdas.push(/[;"\n]/.test(t) ? '"' + t + '"' : t);
      });
      filas.push(celdas.join(";"));
    });
    return filas.join("\r\n");
  }

  function descargar(nombre, contenido, tipo) {
    var blob = new Blob(["\ufeff" + contenido], { type: tipo });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = nombre;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  }
  window.TFG = { descargar: descargar, csvDeTabla: csvDeTabla, MODO_PRUEBA: MODO_PRUEBA, MARCA: MARCA };

  function prepararTabla(caja) {
    var tabla = caja.querySelector("table");
    if (!tabla) return;
    var cuerpo = tabla.tBodies[0];
    tabla.querySelectorAll("th[data-orden]").forEach(function (th, i) {
      th.tabIndex = 0;
      function ordenar() {
        var asc = th.getAttribute("aria-sort") !== "ascending";
        tabla.querySelectorAll("th").forEach(function (o) { o.removeAttribute("aria-sort"); });
        th.setAttribute("aria-sort", asc ? "ascending" : "descending");
        var col = Array.prototype.indexOf.call(th.parentElement.children, th);
        var numero = th.dataset.orden === "numero";
        var filas = Array.prototype.slice.call(cuerpo.rows);
        filas.sort(function (a, b) {
          var x = textoCelda(a.cells[col]), y = textoCelda(b.cells[col]);
          var r = numero ? (parseFloat(x) || 0) - (parseFloat(y) || 0) : x.localeCompare(y, "es");
          return asc ? r : -r;
        });
        filas.forEach(function (f) { cuerpo.appendChild(f); });
      }
      th.addEventListener("click", ordenar);
      th.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ordenar(); } });
    });
    var filtro = caja.querySelector("[data-tabla-filtro]");
    if (filtro) {
      filtro.addEventListener("input", function () {
        var q = filtro.value.trim().toLowerCase();
        Array.prototype.forEach.call(cuerpo.rows, function (f) { f.hidden = q && f.textContent.toLowerCase().indexOf(q) < 0; });
      });
    }
    var csv = caja.querySelector("[data-tabla-csv]");
    if (csv) {
      csv.addEventListener("click", function () {
        var nombre = (caja.dataset.archivo || "tabla") + (MODO_PRUEBA ? "_DATOS_DE_PRUEBA" : "") + ".csv";
        descargar(nombre, csvDeTabla(tabla), "text/csv;charset=utf-8");
      });
    }
  }
  document.querySelectorAll("[data-tabla]").forEach(prepararTabla);
  window.TFG.prepararTabla = prepararTabla;

  // ── Trade Republic: estado cada 2 segundos (pantalla 5.4) ─────────────────────────────────────────────────
  var tr = document.querySelector("[data-tr]");
  if (tr) {
    var anillo = tr.querySelector("[data-anillo]");
    var cuenta = tr.querySelector("[data-anillo-cuenta]");
    var mensaje = tr.querySelector("[data-tr-mensaje]");
    var formCodigo = tr.querySelector("[data-tr-codigo]");
    var acciones = tr.querySelector("[data-tr-acciones]");
    var temporizador = null, terminado = false;

    function hora(iso) {
      var d = new Date(iso);
      function dos(n) { return (n < 10 ? "0" : "") + n; }
      return dos(d.getDate()) + "/" + dos(d.getMonth() + 1) + " " + dos(d.getHours()) + ":" + dos(d.getMinutes());
    }
    function minutos(s) { return Math.floor(s / 60) + ":" + (s % 60 < 10 ? "0" : "") + (s % 60); }

    function pintar(d) {
      anillo.className = "anillo anillo--" + d.estado;
      cuenta.textContent = d.estado === "esperando" && d.segundos != null ? minutos(d.segundos) : "";
      formCodigo.hidden = d.estado !== "codigo";
      acciones.hidden = d.estado !== "error";
      if (d.estado === "bien") {
        mensaje.textContent = "Sesión iniciada · válida hasta " + hora(d.hasta) + (d.simulado ? " · simulada" : " · guardada para la VM");
        terminado = true;
        setTimeout(function () { window.location.href = tr.dataset.siguiente; }, 1200);
      } else {
        mensaje.textContent = d.mensaje || "";
        terminado = d.estado === "error";
      }
    }

    function consultar() {
      fetch(tr.dataset.estadoUrl, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
        .then(function (r) { if (r.status === 401) { window.location.href = "/acceso/"; } return r.json(); })
        .then(function (d) { pintar(d); if (!terminado) temporizador = setTimeout(consultar, 2000); })
        .catch(function () {
          pintar({ estado: "error", mensaje: "No se ha podido consultar el estado. Comprueba que la aplicación sigue abierta." });
        });
    }

    function enviar(url, datos) {
      var cuerpo = new URLSearchParams(datos || {});
      return fetch(url, {
        method: "POST", credentials: "same-origin", body: cuerpo,
        headers: { "X-CSRFToken": token(), "X-Requested-With": "fetch" }
      });
    }

    tr.querySelector("[data-tr-reintentar]").addEventListener("click", function () {
      clearTimeout(temporizador);
      terminado = false;
      pintar({ estado: "enviando", mensaje: "Enviando la notificación…" });
      enviar(tr.dataset.reintentarUrl).then(consultar);
    });
    formCodigo.addEventListener("submit", function (e) {
      e.preventDefault();
      var campo = formCodigo.querySelector("input[name=codigo]");
      enviar(tr.dataset.codigoUrl, { codigo: campo.value }).then(function (r) {
        if (!r.ok) { mensaje.textContent = "El código tiene que tener 6 cifras."; return; }
        campo.value = "";
        if (terminado === false) { clearTimeout(temporizador); consultar(); }
      });
    });
    consultar();
  }
})();
