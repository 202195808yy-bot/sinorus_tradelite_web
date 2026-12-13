document.addEventListener("DOMContentLoaded", () => {
  const toggleBtn = document.getElementById("sidebarToggle");
  const sidebar = document.getElementById("tlSidebar");
  if (toggleBtn && sidebar) {
    toggleBtn.addEventListener("click", () => {
      const isHidden = sidebar.classList.toggle("d-none");
      toggleBtn.setAttribute("aria-expanded", String(!isHidden));
    });
  }

  // M0 Global search keyboard shortcut: "/" or Ctrl/Cmd+K
  const searchInput = document.getElementById("globalSearchInput");
  if (searchInput) {
    document.addEventListener("keydown", (e) => {
      const tag = (document.activeElement && document.activeElement.tagName) || "";
      const isTyping = ["INPUT", "TEXTAREA", "SELECT"].includes(tag) || (document.activeElement && document.activeElement.isContentEditable);
      if ((e.key === "/" && !isTyping) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k")) {
        e.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
    });
  }
});
