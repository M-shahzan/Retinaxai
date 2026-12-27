/**
 * RetinaXAI — Shared Navigation Controller
 * Manages responsive horizontal navbar, active-page highlighting, and mobile drawer.
 */

(function (window) {
  'use strict';

  const NAV_ITEMS = [
    { label: 'Overview', path: '/workspace', icon: 'visibility' },
    { label: 'Explainability', path: '/explainability', icon: 'view_in_ar' },
    { label: 'Clinical Report', path: '/report', icon: 'description' }
  ];

  function getActiveRoute() {
    const p = window.location.pathname.toLowerCase().replace(/\/$/, '') || '/';
    if (p === '' || p === '/index.html') return '/';
    if (p === '/workspace.html') return '/workspace';
    if (p === '/explainability.html') return '/explainability';
    if (p === '/lesions.html') return '/lesions';
    if (p === '/report.html') return '/report';
    return p;
  }

  function renderNavbar(containerId = 'rxNavbarContainer') {
    const container = document.getElementById(containerId);
    if (!container) return;

    const currentPath = getActiveRoute();

    const linksHtml = NAV_ITEMS.map((item) => {
      const isActive = item.path === currentPath;
      return `
        <li>
          <a href="${item.path}" class="rx-nav-link ${isActive ? 'active' : ''}" ${isActive ? 'aria-current="page"' : ''}>
            <span class="material-symbols-outlined" style="font-size: 18px;">${item.icon}</span>
            <span>${item.label}</span>
          </a>
        </li>
      `;
    }).join('');

    const mobileLinksHtml = NAV_ITEMS.map((item) => {
      const isActive = item.path === currentPath;
      return `
        <li>
          <a href="${item.path}" class="rx-nav-link ${isActive ? 'active' : ''}" ${isActive ? 'aria-current="page"' : ''}>
            <span class="material-symbols-outlined" style="font-size: 20px;">${item.icon}</span>
            <span>${item.label}</span>
          </a>
        </li>
      `;
    }).join('');

    const isWorkspace = currentPath === '/workspace';

    container.innerHTML = `
      <header class="rx-header">
        <div class="rx-container rx-navbar">
          <!-- Brand -->
          <a href="/" class="rx-brand" aria-label="RetinaXAI Home">
            <div class="rx-brand-mark">R</div>
            <div class="rx-brand-text">
              <span class="rx-brand-name">Retina<span>XAI</span></span>
              <span class="rx-brand-tag">Medical AI Research</span>
            </div>
          </a>

          <!-- Desktop Navigation -->
          <nav aria-label="Main Navigation">
            <ul class="rx-nav-menu">
              ${linksHtml}
            </ul>
          </nav>

          <!-- Primary CTA & Mobile Toggle -->
          <div class="rx-nav-actions">
            ${
              !isWorkspace
                ? `<a href="/workspace" class="rx-btn rx-btn-primary rx-btn-sm">
                    <span class="material-symbols-outlined" style="font-size: 16px;">play_arrow</span>
                    <span>Start Analysis</span>
                  </a>`
                : `<a href="/" class="rx-btn rx-btn-outline rx-btn-sm">
                    <span class="material-symbols-outlined" style="font-size: 16px;">info</span>
                    <span>Overview</span>
                  </a>`
            }
            <button class="rx-nav-mobile-toggle" id="rxMobileToggle" aria-label="Toggle navigation menu" aria-expanded="false">
              <span class="material-symbols-outlined">menu</span>
            </button>
          </div>
        </div>

        <!-- Mobile Drawer -->
        <div class="rx-mobile-drawer" id="rxMobileDrawer">
          <ul class="rx-mobile-nav-list">
            ${mobileLinksHtml}
          </ul>
        </div>
      </header>
    `;

    // Wire up mobile toggle
    const toggleBtn = document.getElementById('rxMobileToggle');
    const drawer = document.getElementById('rxMobileDrawer');
    if (toggleBtn && drawer) {
      toggleBtn.addEventListener('click', () => {
        const isOpen = drawer.classList.toggle('open');
        toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        toggleBtn.innerHTML = isOpen
          ? '<span class="material-symbols-outlined">close</span>'
          : '<span class="material-symbols-outlined">menu</span>';
      });
    }
  }

  function renderFooter(containerId = 'rxFooterContainer') {
    const container = document.getElementById(containerId);
    if (!container) return;

    container.innerHTML = `
      <footer class="rx-footer rx-no-print">
        <div class="rx-container rx-footer-content">
          <div class="rx-footer-disclaimer">
            <strong style="color: var(--rx-text-primary);">RetinaXAI Research Platform</strong> • For experimental and research evaluation only. Not certified as a primary medical diagnostic device. All lesion estimates and risk indicators must be verified by a qualified clinician.
          </div>
          <ul class="rx-footer-links">
            <li><a href="/">Home</a></li>
            <li><a href="/workspace">Overview</a></li>
            <li><a href="/explainability">Explainability</a></li>
            <li><a href="/report">Clinical Report</a></li>
          </ul>
        </div>
      </footer>
    `;
  }

  document.addEventListener('DOMContentLoaded', () => {
    renderNavbar();
    renderFooter();
  });

  window.RetinaNav = {
    renderNavbar,
    renderFooter,
    getActiveRoute
  };

})(window);
