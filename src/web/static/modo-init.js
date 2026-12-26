try {
  document.documentElement.dataset.modo = localStorage.getItem('modo') || 'oscuro';
} catch {
  document.documentElement.dataset.modo = 'oscuro';
}
