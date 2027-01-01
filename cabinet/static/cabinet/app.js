(function () {
  var root = document.getElementById("progress-root");
  if (!root) return;
  var url = root.getAttribute("data-progress-url");
  var summary = root.getAttribute("data-summary-url");
  function tick() {
    fetch(url, { credentials: "same-origin" })
      .then(function (r) { return r.text(); })
      .then(function (html) {
        root.innerHTML = html;
        if (html.indexOf("Открыть сводку") !== -1) {
          window.location = summary;
          return;
        }
        if (html.indexOf("Выполняется") !== -1 || html.indexOf("В очереди") !== -1 || html.indexOf("Отменяется") !== -1) {
          setTimeout(tick, 800);
        }
      })
      .catch(function () { setTimeout(tick, 1500); });
  }
  setTimeout(tick, 600);
})();
