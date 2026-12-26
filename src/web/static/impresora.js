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
    salida.textContent = `Ejecutando creality.py --${orden}…`;
    try {
      const r = await fetch(`/api/impresora/${orden}`, { method: 'POST' });
      salida.textContent = (await r.json()).salida;
    } catch (e) {
      salida.textContent = 'No se pudo hablar con el servidor: ' + e.message;
    }
  };
});
