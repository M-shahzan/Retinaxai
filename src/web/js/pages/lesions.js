/**
 * RetinaXAI — Lesion Candidate Analysis Page Controller
 */

(function (window) {
  'use strict';

  const lesionEmpty = document.getElementById('rxLesionEmpty');
  const lesionContent = document.getElementById('rxLesionContent');
  const caseIdBadge = document.getElementById('rxCaseIdBadge');

  const lesionCount = document.getElementById('rxLesionCount');
  const peakAttention = document.getElementById('rxPeakAttention');
  const totalArea = document.getElementById('rxTotalArea');
  const otsuCutoff = document.getElementById('rxOtsuCutoff');

  const imgDetections = document.getElementById('rxImgDetections');
  const taxonomyList = document.getElementById('rxTaxonomyList');
  const candidatesTableBody = document.getElementById('rxCandidatesTableBody');

  async function loadLesionsData() {
    try {
      const state = await AnalysisState.get();
      if (!state || !state.lesion_localization) {
        lesionEmpty.style.display = 'flex';
        lesionContent.style.display = 'none';
        caseIdBadge.textContent = 'No Active Case';
        return;
      }

      lesionEmpty.style.display = 'none';
      lesionContent.style.display = 'flex';

      caseIdBadge.textContent = state.case_id || 'Active Case';

      const loc = state.lesion_localization;
      lesionCount.textContent = loc.num_lesions ?? 0;
      peakAttention.textContent = `${loc.peak_attention_pct ?? 0}%`;
      totalArea.textContent = `${(loc.total_area_px ?? 0).toLocaleString()} px`;
      otsuCutoff.textContent = Number(loc.otsu_cutoff ?? 0).toFixed(3);

      // Detection image
      if (state.images && state.images.lesion_detections) {
        imgDetections.src = state.images.lesion_detections;
      } else if (state.images && state.images.fused_cam_heatmap) {
        imgDetections.src = state.images.fused_cam_heatmap;
      }

      // Taxonomy breakdown
      const types = loc.type_breakdown || {};
      const typeEntries = Object.entries(types);
      if (typeEntries.length > 0) {
        taxonomyList.innerHTML = typeEntries.map(([name, count]) => {
          return `
            <div style="display: flex; align-items: center; justify-content: space-between; padding: var(--rx-space-2) var(--rx-space-3); background-color: var(--rx-card-bg-subtle); border-radius: var(--rx-radius-md);">
              <span style="font-weight: 600; font-size: var(--rx-text-sm);">${name}</span>
              <span class="rx-badge rx-badge-neutral" style="font-family: var(--rx-font-mono);">${count} candidates</span>
            </div>
          `;
        }).join('');
      } else {
        taxonomyList.innerHTML = `
          <div style="font-size: var(--rx-text-xs); color: var(--rx-text-secondary); padding: var(--rx-space-2);">
            No distinct lesion categories isolated.
          </div>
        `;
      }

      // Candidates Table
      const candidates = loc.candidates || [];
      if (candidates.length > 0) {
        candidatesTableBody.innerHTML = candidates.map((c, i) => {
          const bboxStr = c.bbox ? `[${c.bbox.x}, ${c.bbox.y}, ${c.bbox.w}, ${c.bbox.h}]` : 'N/A';
          const centroidStr = c.centroid ? `(${c.centroid.x}, ${c.centroid.y})` : 'N/A';
          const maxAct = c.max_activation ? `${Math.round(c.max_activation * 100)}%` : 'N/A';
          const areaStr = c.area ? `${c.area} px` : 'N/A';

          return `
            <tr>
              <td style="font-family: var(--rx-font-mono); font-weight: 600;">#${i + 1}</td>
              <td><span class="rx-badge rx-badge-neutral">${c.name || 'Candidate'}</span></td>
              <td style="font-family: var(--rx-font-mono); font-size: var(--rx-text-xs);">${bboxStr}</td>
              <td style="font-family: var(--rx-font-mono);">${areaStr}</td>
              <td style="font-family: var(--rx-font-mono); color: var(--rx-primary-accent); font-weight: 600;">${maxAct}</td>
              <td style="font-family: var(--rx-font-mono); font-size: var(--rx-text-xs);">${centroidStr}</td>
            </tr>
          `;
        }).join('');
      } else {
        candidatesTableBody.innerHTML = `
          <tr>
            <td colspan="6" style="text-align: center; color: var(--rx-text-muted); padding: var(--rx-space-6);">
              No activation-derived lesion candidates detected above threshold.
            </td>
          </tr>
        `;
      }

    } catch (err) {
      console.error('[Lesions] Error loading state:', err);
      lesionEmpty.style.display = 'flex';
      lesionContent.style.display = 'none';
    }
  }

  // Listen for changes
  window.addEventListener('rx:analysis-updated', loadLesionsData);
  window.addEventListener('rx:analysis-cleared', loadLesionsData);

  document.addEventListener('DOMContentLoaded', loadLesionsData);

})(window);
