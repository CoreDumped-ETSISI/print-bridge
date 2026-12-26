const $ = id => document.getElementById(id);
const TIPOS = [
  ['Pared exterior', '#ff8c1a', /external perimeter|outer wall/i],
  ['Pared interior', '#ffe14d', /perimeter|inner wall|wall/i],
  ['Soporte', '#3ddc55', /support/i],
  ['Techo/suelo', '#ff4d4d', /top|bottom/i],
  ['Relleno sólido', '#b366ff', /solid/i],
  ['Relleno', '#c0504d', /infill/i],
  ['Borde/falda', '#33cccc', /skirt|brim/i],
  ['Otros', '#aaaaaa', /./]
];
let actual = null, velMax = 0, mm = 0, seg_ = 0, centro = [150, 150], alto = 0;
let capas = [], giro = -0.6, incl = 0.6, zoom = 1;

function leer(texto) {
  const porZ = new Map();
  let x = 0, y = 0, z = 0, e = 0, relE = false, rel = false, tipo = 7, f = 0;
  velMax = mm = seg_ = 0;
  for (const linea of texto.split('\n')) {
    if (linea.startsWith(';TYPE:')) { tipo = TIPOS.findIndex(t => t[2].test(linea.slice(6).trim())); continue; }
    const p = linea.split(';')[0].trim().split(/\s+/);
    const v = {};
    for (const t of p.slice(1)) v[t[0]] = parseFloat(t.slice(1));
    const c = p[0];
    if (c === 'M82') relE = false;
    else if (c === 'M83') relE = true;
    else if (c === 'G90') rel = false;
    else if (c === 'G91') rel = true;
    else if (c === 'G92') { if ('E' in v) e = v.E; }
    else if (/^G[0-3]$/.test(c)) {
      const nx = 'X' in v ? (rel ? x + v.X : v.X) : x;
      const ny = 'Y' in v ? (rel ? y + v.Y : v.Y) : y;
      if ('Z' in v) z = rel ? z + v.Z : v.Z;
      if ('F' in v) f = v.F / 60;
      let de = 0;
      if ('E' in v) { de = relE ? v.E : v.E - e; e = relE ? e + v.E : v.E; }
      const arco = c === 'G2' || c === 'G3';
      if (de > 0 && (arco || nx !== x || ny !== y)) {
        const largo = Math.hypot(nx - x, ny - y);
        if (f) { velMax = Math.max(velMax, f); mm += largo; seg_ += largo / f; }
        const k = z.toFixed(3);
        if (!porZ.has(k)) porZ.set(k, { z, seg: TIPOS.map(() => []) });
        const seg = porZ.get(k).seg[tipo];
        if (arco) {
          const cx = x + (v.I || 0), cy = y + (v.J || 0), r = Math.hypot(x - cx, y - cy);
          const a = Math.atan2(y - cy, x - cx);
          let d = Math.atan2(ny - cy, nx - cx) - a;
          if (c === 'G2' && d >= 0) d -= 2 * Math.PI;
          if (c === 'G3' && d <= 0) d += 2 * Math.PI;
          const n = Math.ceil(Math.abs(d) * 8);
          let ax = x, ay = y;
          for (let i = 1; i <= n; i++) {
            const bx = cx + r * Math.cos(a + d * i / n), by = cy + r * Math.sin(a + d * i / n);
            seg.push(ax, ay, bx, by); ax = bx; ay = by;
          }
        } else seg.push(x, y, nx, ny);
      }
      x = nx; y = ny;
    }
  }
  return [...porZ.values()].sort((a, b) => a.z - b.z);
}

function dibujar() {
  const lienzo = $('vista'), g = lienzo.getContext('2d');
  const w = lienzo.width = lienzo.clientWidth, h = lienzo.height = lienzo.clientHeight;
  const s = Math.min(w, h) / 380 * zoom;
  const cos = Math.cos(giro), sin = Math.sin(giro);
  const punto = (x, y, z) => {
    const dx = x - centro[0], dy = y - centro[1];
    return [w / 2 + (dx * cos - dy * sin) * s,
            h / 2 - ((dx * sin + dy * cos) * Math.sin(incl) + (z - alto / 2) * Math.cos(incl)) * s];
  };
  const linea = (a, b) => { g.moveTo(...a); g.lineTo(...b); };
  g.strokeStyle = '#4a5a4a';
  g.beginPath();
  for (let i = 0; i <= 300; i += 50) {
    linea(punto(i, 0, 0), punto(i, 300, 0));
    linea(punto(0, i, 0), punto(300, i, 0));
  }
  g.stroke();
  const n = +$('capas').value;
  $('num').textContent = capas.length ? `${n} de ${capas.length} (Z = ${capas[n - 1].z.toFixed(2)} mm)` : '0';
  g.lineWidth = Math.max(1, s * 0.4);
  for (const [i0, capa] of capas.slice($('sola').checked ? n - 1 : 0, n).entries()) {
    g.globalAlpha = i0 % 2 ? 0.75 : 1;
    capa.seg.forEach((seg, t) => {
      g.strokeStyle = TIPOS[t][1];
      g.beginPath();
      for (let i = 0; i < seg.length; i += 4)
        linea(punto(seg[i], seg[i + 1], capa.z), punto(seg[i + 2], seg[i + 3], capa.z));
      g.stroke();
    });
  }
}

function centrar() {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const c of capas) c.seg.forEach((s, t) => {
    if (t > 5) return; // sin falda ni línea de purga
    for (let i = 0; i < s.length; i += 2) {
      x0 = Math.min(x0, s[i]); x1 = Math.max(x1, s[i]);
      y0 = Math.min(y0, s[i + 1]); y1 = Math.max(y1, s[i + 1]);
    }
  });
  centro = x0 < x1 ? [(x0 + x1) / 2, (y0 + y1) / 2] : [150, 150];
  alto = capas.length ? capas[capas.length - 1].z : 0;
  zoom = Math.min(3, Math.max(1, 220 / Math.max(x1 - x0, y1 - y0, alto, 1)));
}

function crear(etiqueta, texto) {
  const el = document.createElement(etiqueta);
  el.textContent = texto;
  return el;
}

async function abrir(pedido) {
  actual = null;
  $('aceptar').disabled = true;
  $('info').textContent = 'Cargando pieza…';
  const r = await fetch(`/api/pedidos/${pedido.id}/gcode`);
  if (!r.ok) { $('info').textContent = 'No se pudo abrir el pedido.'; return; }
  const texto = await r.text();
  capas = leer(texto);
  centrar();
  $('capas').max = $('capas').value = capas.length || 1;
  const dato = re => (texto.match(re) || [])[1];
  const metros = dato(/; (?:total )?filament used \[mm\] *[=:] *([\d.]+)/);
  const gramos = dato(/; (?:total )?filament used \[g\] *[=:] *([\d.]+)/);
  const tiempo = dato(/; (?:estimated printing time \(normal mode\) =|.*total estimated time:) *([^\n;]+)/);
  const tarjetas = [
    ['Tiempo', tiempo],
    ['Filamento', [gramos && `${gramos} g`, metros && `${(metros / 1000).toFixed(1)} m`].filter(Boolean).join(' · ')],
    ['Velocidad media', seg_ && `${Math.round(mm / seg_)} mm/s`],
    ['Velocidad máxima', velMax && `${Math.round(velMax)} mm/s`],
    ['Capas', capas.length]
  ];
  $('resumen').replaceChildren(...tarjetas.filter(t => t[1]).map(([k, v]) => {
    const d = crear('div', '');
    d.append(crear('small', k), crear('strong', v));
    return d;
  }));
  $('detalle').replaceChildren(...Object.entries(pedido.datos).flatMap(([k, v]) =>
    [crear('dt', k + (k === 'tiempo' || k === 'gramos' ? ' (indicado)' : '')), crear('dd', v)]));
  $('info').textContent = 'Arriba, lo calculado a partir del archivo; debajo, lo que indicó quien lo envió.';
  actual = pedido;
  $('aceptar').disabled = false;
  dibujar();
}

async function iniciar() {
  const pedidos = await (await fetch('/api/pedidos')).json();
  $('lista').textContent = pedidos.length ? '' : 'No hay pedidos pendientes.';
  for (const p of pedidos) {
    const b = crear('button', `${p.datos.fecha} · ${p.datos.archivo} · ${p.datos.urgencia}`);
    b.onclick = () => abrir(p);
    $('lista').append(b);
  }
  dibujar();
}

$('aceptar').onclick = async () => {
  if (!actual) return;
  $('aceptar').disabled = true;
  $('info').textContent = 'Aceptando y subiendo el archivo…';
  const r = await fetch(`/api/pedidos/${actual.id}/aceptar`, { method: 'POST' });
  if (!r.ok) { $('info').textContent = 'No se pudo aceptar el pedido.'; return; }
  actual = null; capas = [];
  centrar();
  $('resumen').replaceChildren();
  $('detalle').replaceChildren();
  const res = await r.json();
  $('info').textContent = res.ok ? 'Pedido aceptado y archivo subido.' : 'Pedido aceptado, pero NO se pudo subir el archivo (mira abajo).';
  $('salida').textContent = res.salida;
  iniciar();
};

$('leyenda').innerHTML = TIPOS.map(t => `<span style="color:${t[1]}">■</span>${t[0]} `).join(' ');
$('capas').oninput = $('sola').onchange = dibujar;
let antes = null;
$('vista').onpointerdown = e => { antes = e; $('vista').setPointerCapture(e.pointerId); };
$('vista').onpointerup = () => antes = null;
$('vista').onpointermove = e => {
  if (!antes) return;
  giro += (e.clientX - antes.clientX) / 150;
  incl = Math.min(1.57, Math.max(0, incl + (e.clientY - antes.clientY) / 150));
  antes = e;
  requestAnimationFrame(dibujar);
};
$('vista').onwheel = e => { e.preventDefault(); zoom *= e.deltaY < 0 ? 1.15 : 0.87; dibujar(); };
iniciar();
