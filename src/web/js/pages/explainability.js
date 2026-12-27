/**
 * RetinaXAI — Explainability Page Controller
 * Dual side-by-side interactive comparison viewers (Original ↔ DR Attention &
 * Original ↔ DME Attention) with independent comparison sliders, synchronized
 * layer zoom/pan, preprocessing display modes, shared opacity slider, and
 * preserved access to Lesion Candidates.
 */

(function (window) {
  'use strict';

  const expEmpty = document.getElementById('rxExpEmpty');
  const expContent = document.getElementById('rxExpContent');
  const caseIdBadge = document.getElementById('rxCaseIdBadge');
  const newAnalysisBtn = document.getElementById('rxNewAnalysisBtn');

  // Model Info Modal
  const modelInfoBtn = document.getElementById('rxModelInfoBtn');
  const modelInfoModal = document.getElementById('rxModelInfoModal');
  const modelInfoClose = document.getElementById('rxModelInfoClose');
  const modalModel = document.getElementById('rxModalModel');
  const modalDevice = document.getElementById('rxModalDevice');
  const modalCheckpoint = document.getElementById('rxModalCheckpoint');

  // Secondary Segmented Tabs
  const tabAttentionBtn = document.getElementById('rxTabAttentionBtn');
  const tabLesionsBtn = document.getElementById('rxTabLesionsBtn');
  const panelAttention = document.getElementById('rxPanelAttention');
  const panelLesions = document.getElementById('rxPanelLesions');

  // Context Pills & Metadata
  const drContextPill = document.getElementById('rxDrContextPill');
  const dmeContextPill = document.getElementById('rxDmeContextPill');
  const drMeta = document.getElementById('rxDrMeta');
  const dmeMeta = document.getElementById('rxDmeMeta');

  // Footer Text (updates cleanly per active Explainability tab)
  const expFooterText = document.getElementById('rxExpFooterText');
  const opacitySlider = document.getElementById('rxOpacitySlider');
  const opacityValue = document.getElementById('rxOpacityValue');

  // Lesion Candidates legacy elements (preserved without redesign)
  const lesionCount = document.getElementById('rxLesionCount');
  const peakAttention = document.getElementById('rxPeakAttention');
  const totalArea = document.getElementById('rxTotalArea');
  const otsuCutoff = document.getElementById('rxOtsuCutoff');
  const imgDetections = document.getElementById('rxImgDetections');
  const taxonomyList = document.getElementById('rxTaxonomyList');
  const candidatesTableBody = document.getElementById('rxCandidatesTableBody');

  const MIN_ZOOM = 1;
  const MAX_ZOOM = 4;
  const ZOOM_STEP = 0.35;
  const MODE_LABELS = {
    original: 'Original',
    clahe: 'CLAHE',
    ben_graham: 'Ben Graham'
  };

  let activeImages = {};

  // --------------------------------------------------------------------------
  // Viewer Instance Factory (Independent slider, zoom, pan, mode, fullscreen)
  // Both base and overlay share the EXACT same zoom/pan transform.
  // --------------------------------------------------------------------------
  function createComparisonViewer(config) {
    const root = document.getElementById(config.rootId);
    const stage = root.querySelector('.rx-cmp-stage');
    const baseImg = document.getElementById(config.baseImgId);
    const overlayImg = document.getElementById(config.overlayImgId);
    const missingEl = document.getElementById(config.missingId);
    const handle = document.getElementById(config.handleId);
    const labelBadge = document.getElementById(config.labelId);
    const zoomInBtn = root.querySelector('[data-action="zoom-in"]');
    const zoomOutBtn = root.querySelector('[data-action="zoom-out"]');
    const resetBtn = root.querySelector('[data-action="reset"]');
    const fsBtn = root.querySelector('[data-action="fullscreen"]');
    const modeBtns = root.querySelectorAll('.rx-viewer-mode-btn');

    const state = {
      split: 50,
      zoom: 1,
      panX: 0,
      panY: 0,
      mode: 'original',
      hasOverlay: false,
      draggingHandle: false,
      panning: false,
      panStartX: 0,
      panStartY: 0
    };

    function applySplit(pct) {
      state.split = Math.max(0, Math.min(100, pct));
      stage.style.setProperty('--rx-split', `${state.split}%`);
      handle.setAttribute('aria-valuenow', String(Math.round(state.split)));
    }

    function applyTransform() {
      if (state.zoom <= 1.001) {
        state.zoom = 1;
        state.panX = 0;
        state.panY = 0;
      }
      const tf = `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom})`;
      // Apply identical transform to BOTH base and overlay layers to maintain pixel alignment
      baseImg.style.transform = tf;
      overlayImg.style.transform = tf;
      stage.classList.toggle('is-zoomed', state.zoom > 1);
      if (zoomInBtn) zoomInBtn.disabled = state.zoom >= MAX_ZOOM - 0.01;
      if (zoomOutBtn) zoomOutBtn.disabled = state.zoom <= MIN_ZOOM + 0.01;
    }

    function adjustZoom(delta) {
      state.zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round((state.zoom + delta) * 100) / 100));
      applyTransform();
    }

    function resetView() {
      state.zoom = 1;
      state.panX = 0;
      state.panY = 0;
      applyTransform();
    }

    function updateLabel() {
      const modeName = MODE_LABELS[state.mode] || 'Original';
      if (labelBadge) labelBadge.textContent = `${modeName} ↔ ${config.overlayLabel}`;
    }

    function setMode(modeKey) {
      state.mode = modeKey;
      const src = activeImages[modeKey] || activeImages.original || '';
      if (src) {
        baseImg.src = src;
        baseImg.style.display = 'block';
      }
      modeBtns.forEach((btn) => {
        const active = btn.getAttribute('data-mode') === modeKey;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', String(active));
      });
      updateLabel();
      // Preserve zoom, pan, split, and opacity
    }

    function setOverlaySrc(src) {
      if (src) {
        state.hasOverlay = true;
        overlayImg.src = src;
        overlayImg.style.display = 'block';
        if (missingEl) missingEl.style.display = 'none';
        handle.style.display = 'flex';
        root.querySelector('.rx-cmp-divider').style.display = 'block';
      } else {
        state.hasOverlay = false;
        overlayImg.src = '';
        overlayImg.style.display = 'none';
        if (missingEl) missingEl.style.display = 'flex';
        handle.style.display = 'none';
        root.querySelector('.rx-cmp-divider').style.display = 'none';
      }
    }

    function setOpacity(opacity01) {
      overlayImg.style.opacity = String(Math.max(0, Math.min(1, opacity01)));
    }

    function updateSplitFromClientX(clientX) {
      const rect = stage.getBoundingClientRect();
      if (rect.width <= 0) return;
      const pct = ((clientX - rect.left) / rect.width) * 100;
      applySplit(pct);
    }

    // Handle Dragging (mouse + touch via Pointer Events)
    handle.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      state.draggingHandle = true;
      handle.classList.add('is-dragging');
      handle.setPointerCapture?.(e.pointerId);
    });

    handle.addEventListener('pointermove', (e) => {
      if (!state.draggingHandle) return;
      updateSplitFromClientX(e.clientX);
    });

    const endHandleDrag = () => {
      if (!state.draggingHandle) return;
      state.draggingHandle = false;
      handle.classList.remove('is-dragging');
    };
    handle.addEventListener('pointerup', endHandleDrag);
    handle.addEventListener('pointercancel', endHandleDrag);

    // Keyboard control on comparison slider handle
    handle.addEventListener('keydown', (e) => {
      const step = e.shiftKey ? 10 : 4;
      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        applySplit(state.split - step);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        applySplit(state.split + step);
      } else if (e.key === 'Home') {
        e.preventDefault();
        applySplit(0);
      } else if (e.key === 'End') {
        e.preventDefault();
        applySplit(100);
      }
    });

    // Stage drag-to-pan when zoomed (and wheel zoom)
    stage.addEventListener('wheel', (e) => {
      e.preventDefault();
      adjustZoom(e.deltaY < 0 ? 0.2 : -0.2);
    }, { passive: false });

    stage.addEventListener('pointerdown', (e) => {
      if (e.target === handle || state.zoom <= 1 || e.button !== 0) return;
      state.panning = true;
      state.panStartX = e.clientX - state.panX;
      state.panStartY = e.clientY - state.panY;
      stage.classList.add('is-panning');
      stage.setPointerCapture?.(e.pointerId);
    });

    stage.addEventListener('pointermove', (e) => {
      if (!state.panning) return;
      state.panX = e.clientX - state.panStartX;
      state.panY = e.clientY - state.panStartY;
      applyTransform();
    });

    const endPan = () => {
      if (!state.panning) return;
      state.panning = false;
      stage.classList.remove('is-panning');
    };
    stage.addEventListener('pointerup', endPan);
    stage.addEventListener('pointercancel', endPan);

    // Toolbar buttons
    if (zoomInBtn) zoomInBtn.addEventListener('click', () => adjustZoom(ZOOM_STEP));
    if (zoomOutBtn) zoomOutBtn.addEventListener('click', () => adjustZoom(-ZOOM_STEP));
    if (resetBtn) resetBtn.addEventListener('click', resetView);
    if (fsBtn) {
      fsBtn.addEventListener('click', () => {
        if (document.fullscreenElement === root) {
          document.exitFullscreen?.();
        } else {
          root.requestFullscreen?.().catch(() => {});
        }
      });
    }

    // Preprocessing display mode pills
    modeBtns.forEach((btn) => {
      btn.addEventListener('click', () => setMode(btn.getAttribute('data-mode')));
    });

    // Initialize defaults
    applySplit(50);
    applyTransform();

    return {
      setMode,
      setOverlaySrc,
      setOpacity,
      applySplit,
      resetView,
      getState: () => ({ ...state })
    };
  }

  const drViewer = createComparisonViewer({
    rootId: 'rxDrViewer',
    baseImgId: 'rxDrBaseImg',
    overlayImgId: 'rxDrOverlayImg',
    missingId: 'rxDrMissing',
    handleId: 'rxDrHandle',
    labelId: 'rxDrViewerLabel',
    overlayLabel: 'DR Attention'
  });

  const dmeViewer = createComparisonViewer({
    rootId: 'rxDmeViewer',
    baseImgId: 'rxDmeBaseImg',
    overlayImgId: 'rxDmeOverlayImg',
    missingId: 'rxDmeMissing',
    handleId: 'rxDmeHandle',
    labelId: 'rxDmeViewerLabel',
    overlayLabel: 'DME Attention'
  });

  // --------------------------------------------------------------------------
  // Secondary Segmented Tabs (Model Attention | Lesion Candidates)
  // --------------------------------------------------------------------------
  function activateTab(tabKey, moveFocus = false) {
    const isLesions = tabKey === 'lesions';
    tabAttentionBtn.classList.toggle('is-active', !isLesions);
    tabAttentionBtn.setAttribute('aria-selected', String(!isLesions));
    tabAttentionBtn.tabIndex = isLesions ? -1 : 0;

    tabLesionsBtn.classList.toggle('is-active', isLesions);
    tabLesionsBtn.setAttribute('aria-selected', String(isLesions));
    tabLesionsBtn.tabIndex = isLesions ? 0 : -1;

    panelAttention.hidden = isLesions;
    panelAttention.classList.toggle('is-active', !isLesions);

    panelLesions.hidden = !isLesions;
    panelLesions.classList.toggle('is-active', isLesions);

    if (expFooterText) {
      expFooterText.textContent = isLesions
        ? 'For research use only · Activation-derived estimates are not clinically confirmed lesions.'
        : 'For research use only · Visualizations do not confirm clinical lesions.';
    }

    if (isLesions && window.LesionCandidatesPanel) {
      window.requestAnimationFrame(() => window.LesionCandidatesPanel.fitMediaFrame());
    }

    if (moveFocus) {
      (isLesions ? tabLesionsBtn : tabAttentionBtn).focus();
    }
  }

  // --------------------------------------------------------------------------
  // Shared Overlay Opacity Slider (0–100%, default 50%)
  // --------------------------------------------------------------------------
  function applySharedOpacity(valPct) {
    const pct = Math.max(0, Math.min(100, Number(valPct)));
    const opacity01 = pct / 100;
    if (opacityValue) opacityValue.textContent = `${Math.round(pct)}%`;
    if (opacitySlider) opacitySlider.style.setProperty('--rx-range-pct', `${pct}%`);
    drViewer.setOpacity(opacity01);
    dmeViewer.setOpacity(opacity01);
  }

  // --------------------------------------------------------------------------
  // Metadata Helper
  // --------------------------------------------------------------------------
  function detectImageFormat(meta, originalSrc) {
    if (meta && meta.source_format) return String(meta.source_format).toUpperCase();
    if (typeof originalSrc === 'string') {
      const m = originalSrc.match(/^data:image\/([a-z0-9+.-]+);base64,/i);
      if (m) {
        const raw = m[1].toUpperCase();
        return raw === 'JPG' ? 'JPEG' : raw;
      }
    }
    return '';
  }

  function populateLesionLegacyTab(state) {
    const loc = state.lesion_localization || {};
    if (lesionCount) lesionCount.textContent = loc.num_lesions ?? 0;
    if (peakAttention) peakAttention.textContent = `${loc.peak_attention_pct ?? 0}%`;
    if (totalArea) totalArea.textContent = `${(loc.total_area_px ?? 0).toLocaleString()} px`;
    if (otsuCutoff) otsuCutoff.textContent = Number(loc.otsu_cutoff ?? 0).toFixed(3);

    if (imgDetections) {
      imgDetections.src = (state.images && (state.images.lesion_detections || state.images.fused_cam_heatmap)) || '';
    }

    if (taxonomyList) {
      const entries = Object.entries(loc.type_breakdown || {});
      taxonomyList.innerHTML = entries.length > 0
        ? entries.map(([name, count]) => `
            <div style="display:flex;align-items:center;justify-content:space-between;padding:var(--rx-space-2) var(--rx-space-3);background-color:var(--rx-card-bg-subtle);border-radius:var(--rx-radius-md);">
              <span style="font-weight:600;font-size:var(--rx-text-sm);">${name}</span>
              <span class="rx-badge rx-badge-neutral" style="font-family:var(--rx-font-mono);">${count} candidates</span>
            </div>`).join('')
        : '<div style="font-size:var(--rx-text-xs);color:var(--rx-text-secondary);">No distinct lesion candidate groups isolated.</div>';
    }

    if (candidatesTableBody) {
      const candidates = loc.candidates || [];
      candidatesTableBody.innerHTML = candidates.length > 0
        ? candidates.map((c, i) => `
            <tr>
              <td style="font-family:var(--rx-font-mono);font-weight:600;">#${i + 1}</td>
              <td><span class="rx-badge rx-badge-neutral">${c.name || 'Candidate'}</span></td>
              <td style="font-family:var(--rx-font-mono);font-size:var(--rx-text-xs);">${c.bbox ? `[${c.bbox.x}, ${c.bbox.y}, ${c.bbox.w}, ${c.bbox.h}]` : 'N/A'}</td>
              <td style="font-family:var(--rx-font-mono);">${c.area ? `${c.area} px` : 'N/A'}</td>
              <td style="font-family:var(--rx-font-mono);color:var(--rx-u-coral);font-weight:600;">${c.max_activation ? `${Math.round(c.max_activation * 100)}%` : 'N/A'}</td>
              <td style="font-family:var(--rx-font-mono);font-size:var(--rx-text-xs);">${c.centroid ? `(${c.centroid.x}, ${c.centroid.y})` : 'N/A'}</td>
            </tr>`).join('')
        : '<tr><td colspan="6" style="text-align:center;color:var(--rx-text-muted);padding:var(--rx-space-6);">No activation-derived lesion candidates detected above threshold.</td></tr>';
    }
  }

  // --------------------------------------------------------------------------
  // Load Active Analysis State
  // --------------------------------------------------------------------------
  async function loadExplainabilityData() {
    try {
      const state = await AnalysisState.get();
      if (!state || !state.images || !state.images.original) {
        expEmpty.classList.add('is-visible');
        expContent.style.display = 'none';
        if (caseIdBadge) caseIdBadge.textContent = 'No Active Case';
        return;
      }

      expEmpty.classList.remove('is-visible');
      expContent.style.display = 'flex';
      if (caseIdBadge) caseIdBadge.textContent = `Case: ${state.case_id || 'Active'}`;

      activeImages = state.images || {};
      drViewer.setMode('original');
      drViewer.setOverlaySrc(activeImages.dr_gradcam || null);
      dmeViewer.setMode('original');
      dmeViewer.setOverlaySrc(activeImages.dme_gradcam || null);

      applySharedOpacity(opacitySlider ? opacitySlider.value : 50);

      // Actual resolution + file format readout
      const meta = state.image_metadata || {};
      const resStr = (meta.resolution || '').replace(/\s*x\s*/i, ' × ');
      const fmt = detectImageFormat(meta, activeImages.original);
      const metaText = resStr && fmt ? `${resStr} · ${fmt}` : (resStr || fmt || '');
      if (drMeta) drMeta.textContent = metaText;
      if (dmeMeta) dmeMeta.textContent = metaText;

      // Contextual badges (actual model outputs, zero hardcoded numbers)
      const diag = state.diagnosis || {};
      if (drContextPill) {
        const g = diag.dr_grade ?? 0;
        drContextPill.textContent = diag.dr_label ? `Grade ${g} (${diag.dr_label})` : `Grade ${g}`;
      }

      if (dmeContextPill) {
        const isDmePositive = Number(diag.dme_status) === 1;
        const prob = Number(diag.dme_probability ?? 0).toFixed(2);
        dmeContextPill.textContent = `${isDmePositive ? 'DME Risk Detected' : 'No DME Risk Detected'} (${prob}%)`;
        dmeContextPill.classList.toggle('is-low', !isDmePositive);
      }

      // Populate redesigned interactive Lesion Candidates tab
      if (window.LesionCandidatesPanel) {
        window.LesionCandidatesPanel.load(state);
      } else {
        populateLesionLegacyTab(state);
      }

    } catch (err) {
      console.error('[Explainability] Error loading state:', err);
      expEmpty.classList.add('is-visible');
      expContent.style.display = 'none';
    }
  }

  // --------------------------------------------------------------------------
  // Model Information Modal & Status
  // --------------------------------------------------------------------------
  function openModal() {
    if (!modelInfoModal) return;
    modelInfoModal.classList.add('is-open');
    modelInfoModal.setAttribute('aria-hidden', 'false');
    if (modelInfoClose) modelInfoClose.focus();
  }

  function closeModal() {
    if (!modelInfoModal) return;
    modelInfoModal.classList.remove('is-open');
    modelInfoModal.setAttribute('aria-hidden', 'true');
    if (modelInfoBtn) modelInfoBtn.focus();
  }

  async function initStatus() {
    try {
      const status = await ApiClient.getStatus();
      if (status.status === 'online') {
        if (modalModel) modalModel.textContent = status.model || 'MultiTaskEfficientNet-B3';
        if (modalDevice) modalDevice.textContent = status.device || 'CPU';
        if (modalCheckpoint) modalCheckpoint.textContent = status.checkpoint_loaded ? 'Loaded' : 'Not loaded';
      } else {
        if (modalDevice) modalDevice.textContent = 'Unavailable';
        if (modalCheckpoint) modalCheckpoint.textContent = 'Unavailable';
      }
    } catch (_) {
      if (modalDevice) modalDevice.textContent = 'Unavailable';
      if (modalCheckpoint) modalCheckpoint.textContent = 'Unavailable';
    }
  }

  // Events
  if (tabAttentionBtn) tabAttentionBtn.addEventListener('click', () => activateTab('attention', false));
  if (tabLesionsBtn) tabLesionsBtn.addEventListener('click', () => activateTab('lesions', false));
  [tabAttentionBtn, tabLesionsBtn].filter(Boolean).forEach((btn) => {
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        activateTab(btn === tabAttentionBtn ? 'lesions' : 'attention', true);
      } else if (e.key === 'Home') {
        e.preventDefault();
        activateTab('attention', true);
      } else if (e.key === 'End') {
        e.preventDefault();
        activateTab('lesions', true);
      }
    });
  });

  if (opacitySlider) {
    opacitySlider.addEventListener('input', (e) => applySharedOpacity(e.target.value));
  }

  if (modelInfoBtn) modelInfoBtn.addEventListener('click', openModal);
  if (modelInfoClose) modelInfoClose.addEventListener('click', closeModal);
  if (modelInfoModal) {
    modelInfoModal.addEventListener('click', (e) => {
      if (e.target === modelInfoModal) closeModal();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && modelInfoModal && modelInfoModal.classList.contains('is-open')) {
      closeModal();
    }
  });

  if (newAnalysisBtn) {
    newAnalysisBtn.addEventListener('click', async () => {
      await AnalysisState.clear();
      window.location.href = '/workspace';
    });
  }

  window.addEventListener('rx:analysis-updated', loadExplainabilityData);
  window.addEventListener('rx:analysis-cleared', loadExplainabilityData);

  document.addEventListener('DOMContentLoaded', () => {
    initStatus();
    loadExplainabilityData();
  });

})(window);
