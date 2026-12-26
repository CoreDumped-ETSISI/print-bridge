const AVISOS = {
  cancel: '¿Abortar la impresión?',
  stop: '¿Parar del todo la impresora?',
  restart: '¿Reiniciar el firmware?'
};

document.querySelectorAll('[data-orden]').forEach(boton => {
  boton.onclick = async () => {
    const orden = boton.dataset.orden;
    if (AVISOS[orden] && !confirm(t(AVISOS[orden]))) return;
    const salida = document.getElementById('salida');
    salida.textContent = `Ejecutando ${orden}…`;
    try {
      const r = await window.apiFetch(`api/impresora/${orden}`, { method: 'POST' });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        salida.textContent = data.detail || data.salida || `Error ${r.status}`;
        return;
      }
      salida.textContent = data.salida || 'OK';
      if (['pause', 'resume', 'cancel', 'stop', 'restart'].includes(orden)) {
        document.dispatchEvent(new Event('impresora-cambio'));
      }
    } catch (e) {
      salida.textContent = 'No se pudo hablar con el servidor: ' + e.message;
    }
  };
});
