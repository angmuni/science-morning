// 글자 크기 바꾸기 (보통 → 크게 → 아주 크게 → 작게)
(function () {
  var order = ["", "lg", "xl", "sm"];
  var btn = document.querySelector(".font-btn");
  if (!btn) return;
  btn.addEventListener("click", function () {
    var cur = document.documentElement.dataset.font || "";
    var next = order[(order.indexOf(cur) + 1) % order.length];
    if (next) document.documentElement.dataset.font = next;
    else delete document.documentElement.dataset.font;
    try { localStorage.setItem("ml-font", next); } catch (e) {}
  });
})();
