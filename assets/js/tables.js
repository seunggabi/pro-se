"use strict";

if ("ResizeObserver" in window) {
  const tables = new ResizeObserver(entries => {
    for (const {target: table} of entries) {
      const wide = table.scrollWidth > table.clientWidth + 1;
      const note = table.previousElementSibling;
      if (wide && !note?.classList.contains("scroll-note")) {
        const hint = document.createElement("p");
        hint.className = "scroll-note";
        hint.textContent = "표를 좌우로 밀면 나머지 열을 볼 수 있습니다.";
        table.before(hint);
        table.tabIndex = 0;
      } else if (!wide && note?.classList.contains("scroll-note")) {
        note.remove();
        table.removeAttribute("tabindex");
      }
    }
  });
  document.querySelectorAll(".markdown-body table").forEach(table => tables.observe(table));
}
