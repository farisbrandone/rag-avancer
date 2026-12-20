// Chargé avant l'affichage pour éviter un flash de la mauvaise couleur.
document.documentElement.dataset.theme =
  localStorage.getItem("theme") ||
  (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
