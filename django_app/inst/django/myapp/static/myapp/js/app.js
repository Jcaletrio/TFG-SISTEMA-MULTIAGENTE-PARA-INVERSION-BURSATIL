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

  // ── Ojo de la contraseña (y del teléfono y el PIN del alta) ───────────────────────────────────────────────
  document.querySelectorAll("[data-ver-contrasena]").forEach(function (b) {
    var que = b.dataset.verContrasena || "la contraseña";
    b.addEventListener("click", function () {
      var campo = b.parentElement.querySelector("input");
      var ver = campo.type === "password";
      campo.type = ver ? "text" : "password";
      b.setAttribute("aria-pressed", String(ver));
      b.setAttribute("aria-label", (ver ? "Ocultar " : "Ver ") + que);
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

  // ── Códigos de recuperación: «Descargar en .txt» (se generan aquí, en el navegador; el servidor no los guarda) ─
  var botonCodigos = document.querySelector("[data-descargar-codigos]");
  if (botonCodigos) {
    botonCodigos.addEventListener("click", function () {
      var lista = document.querySelector("[data-codigos]");
      var lineas = [
        "Códigos de recuperación · Sistema multiagente en apoyo a la inversión bursátil (TFG · Sistema 2)",
        "Usuario: " + lista.dataset.usuario,
        "Generados el " + lista.dataset.fecha,
        "Cada código sirve una sola vez. Generar otros en «Mi cuenta» anula estos.",
        ""
      ];
      lista.querySelectorAll("li").forEach(function (li, i) {
        lineas.push((i < 9 ? " " : "") + (i + 1) + ". " + li.textContent.trim());
      });
      descargar("codigos_recuperacion_" + lista.dataset.usuario + ".txt", lineas.join("\r\n") + "\r\n",
        "text/plain;charset=utf-8");
    });
  }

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
      tr.classList.toggle("tr--error", d.estado === "error");
      cuenta.textContent = (d.estado === "esperando" || d.estado === "codigo") && d.segundos != null ? minutos(d.segundos) : "";
      formCodigo.hidden = d.estado !== "codigo";
      acciones.hidden = d.estado !== "error";
      if (d.estado === "bien") {
        // el servidor dice hasta cuándo vale y si se ha renovado; y adónde se va después (elegir datos, códigos…)
        mensaje.textContent = d.mensaje || ("Sesión iniciada · válida hasta " + hora(d.hasta));
        terminado = true;
        setTimeout(function () { window.location.href = d.siguiente || tr.dataset.siguiente; }, 1200);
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

    var reintentar = tr.querySelector("[data-tr-reintentar]");
    if (reintentar) {
      reintentar.addEventListener("click", function () {
        clearTimeout(temporizador);
        terminado = false;
        pintar({ estado: "enviando", mensaje: "Enviando la notificación…" });
        enviar(tr.dataset.reintentarUrl).then(consultar);
      });
    }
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

  // ── Filtros de las pestañas: al cambiar un desplegable se envía su formulario (sin botón) ──────────────────
  document.querySelectorAll("[data-enviar-al-cambiar]").forEach(function (s) {
    s.addEventListener("change", function () { if (s.form) s.form.submit(); });
  });

  // ── Mi diario: con «aprueba», la decisión es la del PM; el motivo es obligatorio si no apruebas ───────────────
  var formDecision = document.querySelector("[data-form-decision]");
  if (formDecision) {
    var pmDe = JSON.parse(document.getElementById("pm-de-hoy").textContent || "{}");
    var campoValor = formDecision.querySelector("[name=valor]");
    var campoPm = formDecision.querySelector("[name=pm]");
    var campoDecision = formDecision.querySelector("[name=decision]");
    var campoAccion = formDecision.querySelector("[name=accion]");
    var alinear = function () { if (campoAccion.value === "aprueba" && campoPm.value) campoDecision.value = campoPm.value; };
    var ponerPm = function () { if (pmDe[campoValor.value]) campoPm.value = pmDe[campoValor.value]; alinear(); };
    campoValor.addEventListener("change", ponerPm);
    campoPm.addEventListener("change", alinear);
    campoAccion.addEventListener("change", alinear);
    ponerPm();
  }

  // ── Sincronización de los datos reales: mientras dura, la línea de frescura pregunta cada 2 s y al acabar recarga ──
  var frescura = document.querySelector("[data-frescura][data-sincronizando]");
  if (frescura) {
    var preguntar = function () {
      fetch(frescura.dataset.estadoUrl, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
        .then(function (r) { if (r.status === 401) { window.location.href = "/acceso/"; } return r.json(); })
        .then(function (d) {
          frescura.textContent = d.frescura;
          frescura.title = d.frescura;
          if (d.sincronizando) { setTimeout(preguntar, 2000); } else { window.location.reload(); }
        })
        .catch(function () { setTimeout(preguntar, 5000); });
    };
    setTimeout(preguntar, 1500);
  }
})();
