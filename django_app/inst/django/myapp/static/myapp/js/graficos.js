/*
 * Gráficos con Plotly local (static/myapp/vendor/plotly.min.js). Las figuras llegan ya hechas desde Python como JSON
 * (tfg_engine/graficos/tema.py), dentro de <script type="application/json">, que el navegador no ejecuta.
 *
 * Cada gráfico tiene dos botones propios en su barra: «Descargar PNG» y «Descargar SVG». La imagen sale tal como se ve,
 * sobre el color de las tarjetas, y en el modo de prueba lleva dentro la marca «DATOS DE PRUEBA» (una anotación de la
 * propia figura) y el nombre del archivo termina en _DATOS_DE_PRUEBA. «Ver tabla» enseña los mismos datos en una tabla.
 */
(function () {
  "use strict";
  if (typeof Plotly === "undefined") return;

  var SUPERFICIE = "#111827";
  var TFG = window.TFG || { MODO_PRUEBA: false };
  // Plotly rellena los iconos de su barra (no los traza), así que van como figuras rellenas, dibujadas aquí:
  // un marco con una montaña para el PNG y un trazo con sus nodos para el SVG.
  var ICONO_PNG = { width: 24, height: 24, path: "M3 4H21V20H3Z M5 6V18H19V6Z M6 17L10 11L13 14.5L15 12.5L18 17Z M16 7.5a1.5 1.5 0 1 0 0.01 0Z" };
  var ICONO_SVG = { width: 24, height: 24, path: "M3 16H7V20H3Z M17 4H21V8H17Z M6.3 16.3L16.3 6.3L17.7 7.7L7.7 17.7Z M10.5 10.5H13.5V13.5H10.5Z" };

  function nombreArchivo(base) {
    return base + (TFG.MODO_PRUEBA ? "_DATOS_DE_PRUEBA" : "");
  }

  function exportar(div, formato) {
    var copia = { data: div.data, layout: Object.assign({}, div.layout, { paper_bgcolor: SUPERFICIE, plot_bgcolor: SUPERFICIE }) };
    var ancho = div.clientWidth || 900, alto = div.clientHeight || 420;
    Plotly.toImage(copia, { format: formato, width: ancho, height: alto, scale: formato === "png" ? 2 : 1 }).then(function (url) {
      var a = document.createElement("a");
      a.href = url;
      a.download = nombreArchivo(div.dataset.archivo || "grafico") + "." + formato;
      document.body.appendChild(a);
      a.click();
      a.remove();
    });
  }

  function botones(div) {
    return [
      { name: "Descargar PNG", title: "Descargar PNG", icon: ICONO_PNG, click: function () { exportar(div, "png"); } },
      { name: "Descargar SVG", title: "Descargar SVG", icon: ICONO_SVG, click: function () { exportar(div, "svg"); } }
    ];
  }

  function formatoNumero(v) {
    if (typeof v !== "number") return v == null ? "" : String(v);
    return v.toLocaleString("es-ES", { maximumFractionDigits: 4 });
  }

  function tablaDe(div) {
    // Una fila por punto: x (o la fila de la matriz) y una columna por serie
    var trazas = div.data || [];
    var tabla = document.createElement("table");
    tabla.className = "tabla";
    var cab = tabla.createTHead().insertRow();
    if (trazas.length && trazas[0].type === "heatmap") {
      var t = trazas[0];
      cab.insertCell().outerHTML = "<th></th>";
      (t.x || []).forEach(function (x) { var th = document.createElement("th"); th.className = "num"; th.textContent = x; cab.appendChild(th); });
      var cuerpo = tabla.createTBody();
      (t.z || []).forEach(function (fila, i) {
        var tr = cuerpo.insertRow();
        var th = document.createElement("td"); th.textContent = (t.y || [])[i]; tr.appendChild(th);
        fila.forEach(function (v) { var td = tr.insertCell(); td.className = "num"; td.textContent = formatoNumero(v); });
      });
      return tabla;
    }
    var horizontal = trazas.length && trazas[0].orientation === "h";
    var ejeCat = horizontal ? "y" : "x", ejeVal = horizontal ? "x" : "y";
    var th0 = document.createElement("th"); th0.textContent = ejeCat === "x" ? "Fecha o categoría" : "Categoría"; cab.appendChild(th0);
    trazas.forEach(function (t) { var th = document.createElement("th"); th.className = "num"; th.textContent = t.name || ""; cab.appendChild(th); });
    var claves = (trazas[0] && trazas[0][ejeCat]) || [];
    var cuerpo2 = tabla.createTBody();
    claves.forEach(function (k, i) {
      var tr = cuerpo2.insertRow();
      var td0 = tr.insertCell(); td0.textContent = k;
      trazas.forEach(function (t) { var td = tr.insertCell(); td.className = "num"; td.textContent = formatoNumero((t[ejeVal] || [])[i]); });
    });
    return tabla;
  }

  document.querySelectorAll("[data-grafico]").forEach(function (div) {
    var origen = document.getElementById(div.dataset.grafico);
    if (!origen) return;
    var figura = JSON.parse(origen.textContent);
    // Si la figura fija su alto (mapas y barras con una fila por valor), el lienzo crece con ella y no se sale
    if (figura.layout && figura.layout.height) div.style.height = figura.layout.height + "px";
    Plotly.newPlot(div, figura.data, figura.layout, {
      displaylogo: false,
      responsive: true,
      modeBarButtons: [botones(div), ["zoom2d", "pan2d", "resetScale2d"]]
    });
  });

  document.querySelectorAll("[data-ver-tabla]").forEach(function (b) {
    b.addEventListener("click", function () {
      var id = b.dataset.verTabla;
      var div = document.getElementById(id);
      var caja = document.querySelector('[data-tabla-de="' + id + '"]');
      if (!caja.hidden) { caja.hidden = true; b.lastChild.textContent = "Ver tabla"; return; }
      if (!caja.childElementCount) {
        caja.setAttribute("data-tabla", "");
        caja.dataset.archivo = div.dataset.archivo || id;
        caja.innerHTML = '<div class="tabla__barra"><span></span><button class="boton boton--secundario boton--peque" type="button" data-tabla-csv>Descargar CSV</button></div><div class="tabla__caja"></div>';
        caja.querySelector(".tabla__caja").appendChild(tablaDe(div));
        if (TFG.prepararTabla) TFG.prepararTabla(caja);
      }
      caja.hidden = false;
      b.lastChild.textContent = "Ocultar la tabla";
    });
  });
})();
