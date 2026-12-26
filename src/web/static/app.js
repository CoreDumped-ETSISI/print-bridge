const $ = id => document.getElementById(id);
let fichero = null;

function modo() {
  document.querySelectorAll('.avanzado').forEach(l => {
    l.hidden = !$('avanzado').checked;
    l.querySelector('input,select').disabled = l.hidden;
  });
}
$('avanzado').onchange = modo;
modo();

function elegir(f) {
  if (!f) return;
  if (!f.name.toLowerCase().endsWith('.gcode')) { alert(t('Solo se admiten archivos .gcode')); return; }
  fichero = f;
  $('nombre').textContent = f.name;
}
$('archivo').onchange = e => elegir(e.target.files[0]);
$('zona').ondragover = e => { e.preventDefault(); $('zona').classList.add('encima'); };
$('zona').ondragleave = () => $('zona').classList.remove('encima');
$('zona').ondrop = e => { e.preventDefault(); $('zona').classList.remove('encima'); elegir(e.dataTransfer.files[0]); };

function aplicarSesion(sesion) {
  const autenticado = Boolean(sesion?.autenticado);
  $('form').hidden = !autenticado;
  $('bloqueo-login').hidden = autenticado;
  $('btn-login-form').href = sesion?.login_url || '/login?redirect=/impresora/';

  const activa = sesion?.impresion_activa;
  const mostrarActiva = Boolean(activa && activa.es_autor);
  $('aviso-activa').hidden = !mostrarActiva;
  if (mostrarActiva) {
    $('aviso-activa-detalle').textContent = `${activa.archivo || ''} · ${activa.estado || ''} (${activa.progreso ?? 0}%)`.trim();
    $('aviso-activa-link').href = `${window.APP_BASE}visor`;
  }
}

window.pbReady.then(aplicarSesion);
document.addEventListener('sesion', e => aplicarSesion(e.detail));

$('form').onsubmit = async e => {
  e.preventDefault();
  if (!fichero) { alert(t('Falta el archivo .gcode')); return; }
  const datos = new FormData($('form'));
  datos.append('archivo', fichero);
  try {
    const r = await window.apiFetch('api/pedidos', { method: 'POST', body: datos });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || ('error ' + r.status));
    }
    $('estado').textContent = 'Pedido guardado. Ya aparece en el visor.';
  } catch (err) {
    $('estado').textContent = 'No se pudo guardar: ' + err.message;
  }
};
