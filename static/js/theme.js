/* Тема (светлая / тёмная) и меню — общие для всех страниц. Подключается в <head>. */
(function () {
  var KEY = "bw.theme";
  var root = document.documentElement;
  function saved() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function apply(mode) {
    if (mode === "light" || mode === "dark") root.setAttribute("data-theme", mode);
    else root.removeAttribute("data-theme");
  }
  apply(saved());

  function isDark() {
    var t = root.getAttribute("data-theme");
    if (t) return t === "dark";
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  document.addEventListener("click", function (e) {
    var t = e.target.closest && e.target.closest("[data-bw-theme]");
    if (t) {
      var next = isDark() ? "light" : "dark";
      apply(next);
      try { localStorage.setItem(KEY, next); } catch (err) { /* хранилище недоступно */ }
      return;
    }
    var b = e.target.closest && e.target.closest("[data-bw-burger]");
    if (b) root.classList.toggle("bw-nav-open");
  });
})();
