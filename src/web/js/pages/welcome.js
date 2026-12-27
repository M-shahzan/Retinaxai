/**
 * RetinaXAI — Welcome Page Interaction Script
 * Handles smooth transition into the analysis workspace while preserving
 * browser history navigation (bfcache) and reduced-motion preferences.
 */

(function (window, document) {
  'use strict';

  const prefersReducedMotion = window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function clearLeavingState() {
    document.body.classList.remove('is-leaving');
  }

  // Restore visibility when navigating back via bfcache
  window.addEventListener('pageshow', clearLeavingState);

  document.addEventListener('DOMContentLoaded', () => {
    clearLeavingState();

    const cta = document.getElementById('rxBeginAnalysisBtn');
    if (!cta) return;

    cta.addEventListener('click', (event) => {
      // Allow middle-click, ctrl/cmd-click, shift-click, or reduced motion natively
      if (
        prefersReducedMotion ||
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }

      event.preventDefault();
      const targetUrl = cta.getAttribute('href') || '/workspace';
      document.body.classList.add('is-leaving');

      window.setTimeout(() => {
        window.location.href = targetUrl;
      }, 240);
    });
  });
})(window, document);
