// Runs before first paint (loaded from <head>, no flash): applies the saved theme choice.
// "light" | "dark" | "system" (default). The resolved theme goes on <html data-theme>, the choice on data-theme-pref.
(function () {
  var pref = "system";
  try {
    var saved = localStorage.getItem("tf-theme");
    if (saved === "light" || saved === "dark") pref = saved;
  } catch (e) {}
  var dark = pref === "dark" || (pref === "system" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  document.documentElement.setAttribute("data-theme-pref", pref);
})();
