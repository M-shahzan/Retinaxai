/**
 * RetinaXAI — Workspace Page Controller
 * Separates the clean Upload state from Processing and Analysis Results states.
 * Preserves existing session management, validation, triage policies, benchmark cases,
 * layer switching, and backend API contracts.
 */

(function (window) {
  'use strict';

  const ALLOWED_EXTENSIONS = /\.(jpe?g|png|tiff?)$/i;
  const ALLOWED_MIMES = new Set(['image/jpeg', 'image/jpg', 'image/png', 'image/tiff']);

  let selectedFile = null;
  let selectedSample = null;
  let selectionValid = false;
  let isSubmitting = false;
  let currentImages = {};
  let activeObjectUrl = null;

  // Body & State views
  const bodyEl = document.body;

  // Upload View Elements
  const dropzone = document.getElementById('rxDropzone');
  const browseBtn = document.getElementById('rxBrowseBtn');
  const fileInput = document.getElementById('rxFileInput');
  const previewBox = document.getElementById('rxUploadPreview');
  const previewImg = document.getElementById('rxUploadPreviewImg');
  const previewPlaceholder = document.getElementById('rxUploadPreviewPlaceholder');
  const previewFilename = document.getElementById('rxPreviewFilename');
  const previewResolution = document.getElementById('rxPreviewResolution');
  const previewSizeItem = document.getElementById('rxPreviewSizeItem');
  const previewSize = document.getElementById('rxPreviewSize');
  const previewStatus = document.getElementById('rxPreviewStatus');
  const previewStatusIcon = document.getElementById('rxPreviewStatusIcon');
  const previewStatusText = document.getElementById('rxPreviewStatusText');
  const replaceImgBtn = document.getElementById('rxReplaceImgBtn');
  const removeImgBtn = document.getElementById('rxRemoveImgBtn');

  // Advanced Settings Elements
  const advancedToggle = document.getElementById('rxAdvancedToggle');
  const advancedPanel = document.getElementById('rxAdvancedPanel');
  const triagePolicy = document.getElementById('rxTriagePolicy');
  const sampleSelect = document.getElementById('rxSampleSelect');

  // Submit Button
  const analyzeBtn = document.getElementById('rxAnalyzeBtn');

  // Loading View Elements (Circular Scanner & Real Processing Stages)
  const loadingView = document.getElementById('rxLoadingView');
  const loadingEyebrow = document.getElementById('rxLoadingEyebrow');
  const loadingTitle = document.getElementById('rxLoadingTitle');
  const loadingSubtitle = document.getElementById('rxLoadingSubtitle');
  const scanImage = document.getElementById('rxScanImage');
  const scanFallback = document.getElementById('rxScanFallback');
  const stageList = document.getElementById('rxStageList');
  const loadingWait = document.getElementById('rxLoadingWait');
  const loadingErrorBox = document.getElementById('rxLoadingErrorBox');
  const loadingErrorMsg = document.getElementById('rxLoadingErrorMsg');
  const retryAnalysisBtn = document.getElementById('rxRetryAnalysisBtn');
  const backToUploadBtn = document.getElementById('rxBackToUploadBtn');

  const STAGE_ORDER = ['validate', 'preprocess', 'inference', 'explain'];
  const STAGE_ICONS = {
    pending: '<span class="rx-stage-circle-pending"></span>',
    processing: '<span class="rx-stage-spinner"></span>',
    complete: '<span class="rx-stage-circle-complete"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m3.5 8.5 3 3 6-6.5"/></svg></span>',
    error: '<span class="rx-stage-circle-error"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><line x1="8" y1="4.5" x2="8" y2="9"/><circle cx="8" cy="11.8" r="0.6" fill="currentColor" stroke="none"/></svg></span>'
  };
  const STAGE_LABELS = {
    pending: 'Pending',
    processing: 'Processing',
    complete: 'Complete',
    error: 'Failed'
  };
  let lastActiveStage = 'validate';

  // Model Information Modal
  const modelInfoBtn = document.getElementById('rxModelInfoBtn');
  const resModelInfoBtn = document.getElementById('rxResModelInfoBtn');
  const modelInfoModal = document.getElementById('rxModelInfoModal');
  const modelInfoClose = document.getElementById('rxModelInfoClose');
  const modalModel = document.getElementById('rxModalModel');
  const modalDevice = document.getElementById('rxModalDevice');
  const modalCheckpoint = document.getElementById('rxModalCheckpoint');
  let lastModalTrigger = null;

  // Results View Elements (Redesigned Overview + Interpretability)
  const resetBtn = document.getElementById('rxResetBtn');
  const caseIdBadge = document.getElementById('rxCaseIdBadge');
  const viewerEl = document.getElementById('rxViewer');
  const viewerStage = document.getElementById('rxViewerStage');
  const activeImg = document.getElementById('rxActiveImg');
  const layerSwitcher = document.getElementById('rxLayerSwitcher');
  const viewerMeta = document.getElementById('rxViewerMeta');
  const zoomInBtn = document.getElementById('rxZoomInBtn');
  const zoomOutBtn = document.getElementById('rxZoomOutBtn');
  const zoomResetBtn = document.getElementById('rxZoomResetBtn');
  const fullscreenBtn = document.getElementById('rxFullscreenBtn');

  // Right-panel Segmented Tabs
  const tabOverviewBtn = document.getElementById('rxTabOverviewBtn');
  const tabInterpBtn = document.getElementById('rxTabInterpBtn');
  const tabOverviewPanel = document.getElementById('rxTabOverviewPanel');
  const tabInterpPanel = document.getElementById('rxTabInterpPanel');

  // Overview Tab Elements
  const drGradeLabel = document.getElementById('rxDrGradeLabel');
  const drSubMeta = document.getElementById('rxDrSubMeta');
  const dmeMetricBlock = document.getElementById('rxDmeMetricBlock');
  const dmeScore = document.getElementById('rxDmeScore');
  const dmeRiskPill = document.getElementById('rxDmeRiskPill');
  const dmeRiskIcon = document.getElementById('rxDmeRiskIcon');
  const dmeRiskText = document.getElementById('rxDmeRiskText');
  const drDistributionBars = document.getElementById('rxDrDistributionBars');

  // Interpretability Tab Elements
  const interpExplanation = document.getElementById('rxInterpExplanation');
  const interpUncertainty = document.getElementById('rxInterpUncertainty');
  const triageUrgencyText = document.getElementById('rxTriageUrgencyText');
  const triagePolicyText = document.getElementById('rxTriagePolicyText');
  const triageRiskPill = document.getElementById('rxTriageRiskPill');
  const triageRecommendations = document.getElementById('rxTriageRecommendations');

  // Viewer zoom & pan state (preserved across right-panel tab switches and image mode changes)
  const MIN_ZOOM = 1;
  const MAX_ZOOM = 4;
  const ZOOM_STEP = 0.35;
  let viewerZoom = 1;
  let panX = 0;
  let panY = 0;
  let isPanning = false;
  let panStartX = 0;
  let panStartY = 0;
  let currentLayer = 'original';

  // --------------------------------------------------------------------------
  // View State Management & Loading Stage Helpers
  // --------------------------------------------------------------------------
  function setViewState(state) {
    bodyEl.classList.remove('rx-state-upload', 'rx-state-loading', 'rx-state-results');
    if (state === 'loading') bodyEl.classList.add('rx-state-loading');
    else if (state === 'results') bodyEl.classList.add('rx-state-results');
    else bodyEl.classList.add('rx-state-upload');
  }

  function setStageState(stageKey, state) {
    if (!stageList) return;
    const row = stageList.querySelector(`[data-stage="${stageKey}"]`);
    if (!row) return;
    row.classList.remove('is-processing', 'is-complete', 'is-error');
    row.setAttribute('data-state', state);
    if (state === 'processing') {
      row.classList.add('is-processing');
      lastActiveStage = stageKey;
    } else if (state === 'complete') {
      row.classList.add('is-complete');
    } else if (state === 'error') {
      row.classList.add('is-error');
    }
    const iconEl = row.querySelector('.rx-stage-icon');
    const statusEl = row.querySelector('.rx-stage-status');
    if (iconEl) iconEl.innerHTML = STAGE_ICONS[state] || STAGE_ICONS.pending;
    if (statusEl) statusEl.textContent = STAGE_LABELS[state] || 'Pending';
  }

  function resetLoadingUI() {
    lastActiveStage = 'validate';
    if (loadingView) {
      loadingView.classList.remove('is-stopped', 'is-error');
      loadingView.setAttribute('aria-busy', 'true');
    }
    if (loadingEyebrow) loadingEyebrow.textContent = 'Analysis In Progress';
    if (loadingTitle) loadingTitle.textContent = 'Analyzing your retinal image.';
    if (loadingSubtitle) loadingSubtitle.textContent = 'Processing retinal features and generating explainable predictions.';
    if (loadingWait) loadingWait.style.display = 'block';
    if (loadingErrorBox) loadingErrorBox.classList.remove('is-visible');

    // Initialize all rows cleanly from actual server events (zero fake timers)
    STAGE_ORDER.forEach((stage) => setStageState(stage, 'pending'));

    // Populate actual selected retinal image inside circular scanner
    const previewSrc = activeObjectUrl || (selectedSample ? ApiClient.getSampleImageUrl(selectedSample) : null);
    if (scanImage && scanFallback) {
      if (previewSrc) {
        scanImage.src = previewSrc;
        scanImage.style.display = 'block';
        scanFallback.style.display = 'none';
      } else {
        scanImage.src = '';
        scanImage.style.display = 'none';
        scanFallback.style.display = 'flex';
      }
    }
  }

  function showLoadingError(message) {
    if (loadingView) {
      loadingView.classList.add('is-stopped', 'is-error');
      loadingView.setAttribute('aria-busy', 'false');
    }
    if (loadingEyebrow) loadingEyebrow.textContent = 'Analysis Interrupted';
    if (loadingTitle) loadingTitle.textContent = 'Unable to complete analysis.';
    if (loadingSubtitle) loadingSubtitle.textContent = 'Your selected image and settings have been preserved.';
    if (loadingWait) loadingWait.style.display = 'none';
    if (loadingErrorMsg) loadingErrorMsg.textContent = message || 'An unexpected error occurred during analysis.';
    if (loadingErrorBox) loadingErrorBox.classList.add('is-visible');
    if (lastActiveStage) setStageState(lastActiveStage, 'error');
  }

  function stopLoadingAnimations() {
    if (loadingView) {
      loadingView.classList.add('is-stopped');
      loadingView.setAttribute('aria-busy', 'false');
    }
  }

  function revokeActiveObjectUrl() {
    if (activeObjectUrl) {
      URL.revokeObjectURL(activeObjectUrl);
      activeObjectUrl = null;
    }
  }

  function formatFileSize(bytes) {
    if (typeof bytes !== 'number' || !Number.isFinite(bytes)) return null;
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function updateSubmitButton() {
    if (!analyzeBtn) return;
    const enabled = selectionValid && Boolean(selectedFile || selectedSample) && !isSubmitting;
    analyzeBtn.disabled = !enabled;
  }

  function setStatusIndicator(kind, message) {
    if (!previewStatus || !previewStatusText || !previewStatusIcon) return;
    previewStatus.classList.remove('is-ready', 'is-error');
    if (previewBox) previewBox.classList.remove('is-ready', 'is-error');

    if (kind === 'error') {
      const badge = document.createElement('span');
      badge.className = 'rx-upload-status-badge';
      badge.textContent = 'Invalid';
      previewStatus.classList.add('is-error');
      previewStatus.style.display = 'flex';
      if (previewBox) previewBox.classList.add('is-error');
      previewStatusIcon.innerHTML = '<path d="M12 3.2 21 19.5H3L12 3.2z"/><line x1="12" y1="9.5" x2="12" y2="13.8"/><circle cx="12" cy="16.8" r="0.65" fill="currentColor" stroke="none"/>';
      previewStatusText.innerHTML = '';
      previewStatusText.appendChild(badge);
      previewStatusText.appendChild(document.createTextNode(message));
    } else {
      previewStatus.style.display = 'none';
      previewStatusText.textContent = '';
    }
  }

  function showEmptyDropzone() {
    if (dropzone) dropzone.classList.remove('is-hidden');
    if (previewBox) previewBox.classList.remove('is-visible', 'is-ready', 'is-error');
    if (previewImg) {
      previewImg.src = '';
      previewImg.style.display = 'block';
    }
    if (previewPlaceholder) previewPlaceholder.style.display = 'none';
  }

  function showPreviewCard({ src, filename, resolution, sizeText, statusKind, statusText, showPlaceholder }) {
    if (dropzone) dropzone.classList.add('is-hidden');
    if (previewBox) previewBox.classList.add('is-visible');

    if (previewFilename) previewFilename.textContent = filename || 'Selected image';
    if (previewResolution) previewResolution.textContent = resolution || 'Pending';

    if (previewSizeItem && previewSize) {
      if (sizeText) {
        previewSize.textContent = sizeText;
        previewSizeItem.style.display = 'inline-flex';
      } else {
        previewSizeItem.style.display = 'none';
      }
    }

    if (showPlaceholder || !src) {
      if (previewImg) previewImg.style.display = 'none';
      if (previewPlaceholder) previewPlaceholder.style.display = 'flex';
    } else {
      if (previewImg) {
        previewImg.src = src;
        previewImg.style.display = 'block';
      }
      if (previewPlaceholder) previewPlaceholder.style.display = 'none';
    }

    setStatusIndicator(statusKind, statusText);
  }

  function clearSelection() {
    revokeActiveObjectUrl();
    selectedFile = null;
    selectedSample = null;
    selectionValid = false;
    if (fileInput) fileInput.value = '';
    if (sampleSelect) sampleSelect.value = '';
    showEmptyDropzone();
    updateSubmitButton();
  }

  // --------------------------------------------------------------------------
  // File Selection & Genuine Client-Side Validation
  // --------------------------------------------------------------------------
  function handleFileSelect(file) {
    if (!file) return;

    revokeActiveObjectUrl();
    selectedFile = file;
    selectedSample = null;
    selectionValid = false;
    if (sampleSelect) sampleSelect.value = '';
    if (fileInput) fileInput.value = '';

    const sizeText = formatFileSize(file.size);
    const hasValidType = ALLOWED_MIMES.has((file.type || '').toLowerCase()) || ALLOWED_EXTENSIONS.test(file.name || '');

    if (!hasValidType) {
      showPreviewCard({
        src: null,
        filename: file.name,
        resolution: 'Unsupported',
        sizeText: sizeText,
        statusKind: 'error',
        statusText: 'Use a JPEG, PNG, or TIFF image.',
        showPlaceholder: true
      });
      updateSubmitButton();
      return;
    }

    const objectUrl = URL.createObjectURL(file);
    activeObjectUrl = objectUrl;

    // Decode image to verify readability and measure actual dimensions
    const probe = new Image();
    probe.onload = () => {
      if (selectedFile !== file) return;
      selectionValid = true;
      showPreviewCard({
        src: objectUrl,
        filename: file.name,
        resolution: `${probe.naturalWidth} × ${probe.naturalHeight} px`,
        sizeText: sizeText,
        statusKind: 'ready',
        statusText: 'Retinal check runs when you click Run Analysis.',
        showPlaceholder: false
      });
      updateSubmitButton();
    };
    probe.onerror = () => {
      if (selectedFile !== file) return;
      // Browsers cannot natively render all TIFF encodings even when OpenCV can read them
      const isTiff = /\.tiff?$/i.test(file.name || '') || (file.type || '').toLowerCase() === 'image/tiff';
      if (isTiff) {
        selectionValid = true;
        showPreviewCard({
          src: null,
          filename: file.name,
          resolution: 'Decoded on server',
          sizeText: sizeText,
          statusKind: 'ready',
          statusText: 'TIFF selected — validated during analysis.',
          showPlaceholder: true
        });
      } else {
        selectionValid = false;
        showPreviewCard({
          src: null,
          filename: file.name,
          resolution: 'Unreadable',
          sizeText: sizeText,
          statusKind: 'error',
          statusText: 'Cannot read image. Replace with JPEG, PNG, or TIFF.',
          showPlaceholder: true
        });
      }
      updateSubmitButton();
    };
    probe.src = objectUrl;
  }

  function handleSampleSelect(filename) {
    revokeActiveObjectUrl();
    if (!filename) {
      selectedSample = null;
      if (!selectedFile) {
        selectionValid = false;
        showEmptyDropzone();
      }
      updateSubmitButton();
      return;
    }

    selectedSample = filename;
    selectedFile = null;
    selectionValid = true;
    if (fileInput) fileInput.value = '';

    const sampleUrl = ApiClient.getSampleImageUrl(filename);
    const probe = new Image();
    probe.onload = () => {
      if (selectedSample !== filename) return;
      showPreviewCard({
        src: sampleUrl,
        filename: `${filename} (IDRiD benchmark case)`,
        resolution: `${probe.naturalWidth} × ${probe.naturalHeight} px`,
        sizeText: null,
        statusKind: 'ready',
        statusText: 'Benchmark ready — retinal check runs next.',
        showPlaceholder: false
      });
      updateSubmitButton();
    };
    probe.onerror = () => {
      if (selectedSample !== filename) return;
      selectionValid = false;
      showPreviewCard({
        src: null,
        filename: filename,
        resolution: 'Unavailable',
        sizeText: null,
        statusKind: 'error',
        statusText: 'Could not load benchmark image. Please select another case or upload a file.',
        showPlaceholder: true
      });
      updateSubmitButton();
    };
    probe.src = sampleUrl;
  }

  // --------------------------------------------------------------------------
  // Advanced Settings Accordion
  // --------------------------------------------------------------------------
  function toggleAdvancedSettings() {
    if (!advancedToggle || !advancedPanel) return;
    const isOpen = advancedToggle.getAttribute('aria-expanded') === 'true';
    const next = !isOpen;
    advancedToggle.setAttribute('aria-expanded', String(next));
    advancedPanel.setAttribute('aria-hidden', String(!next));
    advancedPanel.classList.toggle('is-open', next);
  }

  // --------------------------------------------------------------------------
  // Model Information Modal
  // --------------------------------------------------------------------------
  function openModelModal(triggerEl) {
    if (!modelInfoModal) return;
    lastModalTrigger = triggerEl || document.activeElement;
    modelInfoModal.classList.add('is-open');
    modelInfoModal.setAttribute('aria-hidden', 'false');
    if (modelInfoClose) modelInfoClose.focus();
  }

  function closeModelModal() {
    if (!modelInfoModal) return;
    modelInfoModal.classList.remove('is-open');
    modelInfoModal.setAttribute('aria-hidden', 'true');
    if (lastModalTrigger && typeof lastModalTrigger.focus === 'function') {
      lastModalTrigger.focus();
    } else if (modelInfoBtn) {
      modelInfoBtn.focus();
    }
  }

  // --------------------------------------------------------------------------
  // Retinal Image Viewer Controls (Zoom, Pan, Reset, Fullscreen, Modes)
  // --------------------------------------------------------------------------
  function applyViewerTransform() {
    if (!activeImg) return;
    if (viewerZoom <= 1.001) {
      viewerZoom = 1;
      panX = 0;
      panY = 0;
    }
    activeImg.style.transform = `translate(${panX}px, ${panY}px) scale(${viewerZoom})`;
    if (viewerStage) {
      viewerStage.classList.toggle('is-zoomed', viewerZoom > 1);
    }
    if (zoomInBtn) zoomInBtn.disabled = viewerZoom >= MAX_ZOOM - 0.01;
    if (zoomOutBtn) zoomOutBtn.disabled = viewerZoom <= MIN_ZOOM + 0.01;
  }

  function adjustZoom(delta) {
    const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round((viewerZoom + delta) * 100) / 100));
    viewerZoom = next;
    applyViewerTransform();
  }

  function resetViewerTransform() {
    viewerZoom = 1;
    panX = 0;
    panY = 0;
    applyViewerTransform();
  }

  function toggleFullscreen() {
    if (!viewerEl) return;
    if (document.fullscreenElement === viewerEl) {
      document.exitFullscreen?.();
    } else if (viewerEl.requestFullscreen) {
      viewerEl.requestFullscreen().catch(() => {});
    }
  }

  function switchLayer(layerKey) {
    if (!currentImages) return;
    let targetSrc = null;
    if (layerKey === 'original') targetSrc = currentImages.original;
    else if (layerKey === 'clahe') targetSrc = currentImages.clahe || currentImages.original;
    else if (layerKey === 'ben_graham') targetSrc = currentImages.ben_graham || currentImages.original;

    if (targetSrc && activeImg) {
      currentLayer = layerKey;
      activeImg.src = targetSrc;
      activeImg.style.display = 'block';
      // Intentionally preserve viewerZoom, panX, panY across mode changes
      if (layerSwitcher) {
        layerSwitcher.querySelectorAll('.rx-viewer-mode-btn').forEach((btn) => {
          const isActive = btn.getAttribute('data-layer') === layerKey;
          btn.classList.toggle('is-active', isActive);
          btn.setAttribute('aria-pressed', String(isActive));
        });
      }
    }
  }

  // --------------------------------------------------------------------------
  // Right-Panel Segmented Tabs (Analysis Overview | Interpretability)
  // Does NOT affect left retinal image viewer, zoom, pan, or selected mode.
  // --------------------------------------------------------------------------
  function activateRightTab(tabKey, moveFocus = false) {
    const isInterp = tabKey === 'interp';
    if (tabOverviewBtn && tabInterpBtn && tabOverviewPanel && tabInterpPanel) {
      tabOverviewBtn.classList.toggle('is-active', !isInterp);
      tabOverviewBtn.setAttribute('aria-selected', String(!isInterp));
      tabOverviewBtn.tabIndex = isInterp ? -1 : 0;

      tabInterpBtn.classList.toggle('is-active', isInterp);
      tabInterpBtn.setAttribute('aria-selected', String(isInterp));
      tabInterpBtn.tabIndex = isInterp ? 0 : -1;

      tabOverviewPanel.hidden = isInterp;
      tabOverviewPanel.classList.toggle('is-active', !isInterp);

      tabInterpPanel.hidden = !isInterp;
      tabInterpPanel.classList.toggle('is-active', isInterp);

      if (moveFocus) {
        (isInterp ? tabInterpBtn : tabOverviewBtn).focus();
      }
    }
  }

  // --------------------------------------------------------------------------
  // Formatting & Dynamic Interpretability Helpers
  // --------------------------------------------------------------------------
  const DR_GRADE_LABELS = {
    0: 'Grade 0 (No DR)',
    1: 'Grade 1 (Mild NPDR)',
    2: 'Grade 2 (Moderate NPDR)',
    3: 'Grade 3 (Severe NPDR)',
    4: 'Grade 4 (PDR)'
  };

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

  function detectFormatFromSelection() {
    const name = selectedFile ? selectedFile.name : (selectedSample || '');
    const ext = (name.match(/\.([a-z0-9]+)$/i) || [])[1];
    if (ext) {
      const u = ext.toUpperCase();
      if (u === 'JPG' || u === 'JPEG') return 'JPEG';
      if (u === 'TIF' || u === 'TIFF') return 'TIFF';
      return u;
    }
    if (selectedFile && selectedFile.type) {
      const t = selectedFile.type.split('/')[1];
      if (t) return t.toUpperCase() === 'JPG' ? 'JPEG' : t.toUpperCase();
    }
    return '';
  }

  function formatPolicyLabel(policyKey) {
    if (policyKey === 'high_sensitivity') return 'Screening policy: High Sensitivity (Early Referral)';
    if (policyKey === 'balanced') return 'Screening policy: Balanced';
    if (policyKey === 'high_specificity') return 'Screening policy: High Specificity';
    return 'Screening policy: Standard Screening (Balanced)';
  }

  function buildUncertaintyNote(drDistribution, drGrade) {
    if (!Array.isArray(drDistribution) || drDistribution.length < 2) return '';
    const sorted = [...drDistribution].sort((a, b) => Number(b.probability) - Number(a.probability));
    const top = sorted[0];
    const runnerUp = sorted[1];
    const topProb = Number(top.probability);
    const gap = topProb - Number(runnerUp.probability);

    if (topProb < 55 || gap < 15) {
      return `Model uncertainty note: The predicted class (Grade ${drGrade}, ${Number(top.probability).toFixed(2)}%) shows a modest margin over Grade ${runnerUp.grade} (${Number(runnerUp.probability).toFixed(2)}%). Clinical correlation is especially important for borderline predictions.`;
    }
    return `Model uncertainty note: Top predicted class margin is ${gap.toFixed(1)} percentage points above the next highest grade (Grade ${runnerUp.grade} at ${Number(runnerUp.probability).toFixed(2)}%). Softmax probabilities are uncalibrated estimates, not diagnostic certainty.`;
  }

  function renderAnalysis(data) {
    if (!data) return;

    setViewState('results');
    activateRightTab('overview', false);
    resetViewerTransform();

    currentImages = data.images || {};
    currentLayer = 'original';
    if (currentImages.original && activeImg) {
      activeImg.src = currentImages.original;
      activeImg.style.display = 'block';
    }
    if (layerSwitcher) {
      layerSwitcher.querySelectorAll('.rx-viewer-mode-btn').forEach((btn) => {
        const isActive = btn.getAttribute('data-layer') === 'original';
        btn.classList.toggle('is-active', isActive);
        btn.setAttribute('aria-pressed', String(isActive));
      });
    }

    const meta = data.image_metadata || {};
    if (viewerMeta) {
      const resFormatted = (meta.resolution || '').replace(/\s*x\s*/i, ' × ');
      const fmt = detectImageFormat(meta, currentImages.original);
      if (resFormatted && fmt) viewerMeta.textContent = `${resFormatted} · ${fmt}`;
      else viewerMeta.textContent = resFormatted || fmt || '';
    }

    if (caseIdBadge) caseIdBadge.textContent = `Case: ${data.case_id || 'Active'}`;

    const diag = data.diagnosis || {};
    const drGrade = Number(diag.dr_grade ?? 0);
    const drProbNum = Number(diag.dr_confidence ?? 0);

    // Tab 1: Analysis Overview (strictly quantitative)
    if (drGradeLabel) drGradeLabel.textContent = diag.dr_label || `Grade ${drGrade}`;
    if (drSubMeta) drSubMeta.textContent = `Grade ${drGrade} · Model probability: ${drProbNum.toFixed(2)}%`;

    const dmeProbNum = Number(diag.dme_probability ?? 0);
    const isDmePositive = Number(diag.dme_status) === 1;
    if (dmeScore) dmeScore.textContent = `${dmeProbNum.toFixed(2)}%`;
    if (dmeMetricBlock) dmeMetricBlock.classList.toggle('is-low', !isDmePositive);
    if (dmeRiskPill) dmeRiskPill.classList.toggle('is-low', !isDmePositive);
    if (dmeRiskText) dmeRiskText.textContent = isDmePositive ? 'DME Risk Detected' : 'No DME Risk Detected';
    if (dmeRiskIcon) {
      dmeRiskIcon.innerHTML = isDmePositive
        ? '<path d="M12 3.2 21 19.5H3L12 3.2z"/><line x1="12" y1="9.5" x2="12" y2="13.8"/><circle cx="12" cy="16.8" r="0.6" fill="currentColor" stroke="none"/>'
        : '<circle cx="12" cy="12" r="9.5"/><path d="m8.5 12.2 2.4 2.4 4.8-5.1"/>';
    }

    if (drDistributionBars && Array.isArray(diag.dr_distribution)) {
      drDistributionBars.innerHTML = diag.dr_distribution.map((dist) => {
        const g = Number(dist.grade);
        const pct = Math.max(0, Math.min(100, Number(dist.probability ?? 0)));
        const isPred = g === drGrade;
        const label = DR_GRADE_LABELS[g] || dist.label || `Grade ${g}`;
        return `
          <div class="rx-ov-bar-row${isPred ? ' is-predicted' : ''}">
            <span class="rx-ov-bar-label">${label}</span>
            <div class="rx-ov-bar-track" role="progressbar" aria-valuenow="${pct.toFixed(2)}" aria-valuemin="0" aria-valuemax="100" aria-label="${label}">
              <div class="rx-ov-bar-fill" style="width: ${pct > 0 ? Math.max(pct, 1.5) : 0}%;"></div>
            </div>
            <span class="rx-ov-bar-pct">${pct.toFixed(2)}%</span>
          </div>
        `;
      }).join('');
    }

    // Tab 2: Interpretability (explanation, Grad-CAM summary, priority, recommendations)
    const triage = data.triage || {};
    if (interpExplanation) {
      const baseExplanation = triage.explanation || '';
      const dmeSummary = isDmePositive
        ? `Combined assessment indicates elevated DME risk (${dmeProbNum.toFixed(2)}%) alongside predicted ${diag.dr_label || `Grade ${drGrade}`}.`
        : `Combined assessment indicates low DME risk (${dmeProbNum.toFixed(2)}%) alongside predicted ${diag.dr_label || `Grade ${drGrade}`}.`;
      interpExplanation.textContent = baseExplanation ? `${baseExplanation} ${dmeSummary}` : dmeSummary;
    }

    if (interpUncertainty) {
      interpUncertainty.textContent = buildUncertaintyNote(diag.dr_distribution, drGrade);
    }

    if (triageUrgencyText) {
      triageUrgencyText.textContent = triage.urgency || 'Routine follow-up';
    }
    if (triagePolicyText) {
      triagePolicyText.textContent = formatPolicyLabel(triage.policy);
    }
    if (triageRiskPill) {
      const risk = String(triage.risk_level || 'Low');
      triageRiskPill.textContent = `${risk} Risk`;
      triageRiskPill.classList.remove('is-high', 'is-low');
      if (risk.toLowerCase() === 'high') triageRiskPill.classList.add('is-high');
      else if (risk.toLowerCase() === 'low') triageRiskPill.classList.add('is-low');
    }

    if (triageRecommendations) {
      if (Array.isArray(triage.recommendations) && triage.recommendations.length > 0) {
        triageRecommendations.innerHTML = triage.recommendations.map((r) => `<li>${r}</li>`).join('');
      } else {
        triageRecommendations.innerHTML = '<li>Follow standard screening guidance with a qualified eye-care professional.</li>';
      }
    }
  }

  // --------------------------------------------------------------------------
  // Session Restore & Reset
  // --------------------------------------------------------------------------
  async function restoreSession() {
    try {
      const activeData = await AnalysisState.get();
      if (activeData && activeData.diagnosis) {
        renderAnalysis(activeData);
      } else {
        setViewState('upload');
      }
    } catch (err) {
      console.warn('[Workspace] Could not restore session:', err);
      setViewState('upload');
    }
  }

  async function resetWorkspace() {
    await AnalysisState.clear();
    isSubmitting = false;
    currentImages = {};
    clearSelection();
    resetViewerTransform();

    if (activeImg) {
      activeImg.src = '';
      activeImg.style.display = 'none';
    }
    activateRightTab('overview', false);
    setViewState('upload');
  }

  // --------------------------------------------------------------------------
  // Initialization & Event Wiring
  // --------------------------------------------------------------------------
  async function init() {
    // 1. Check backend system status for Model Information modal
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

    // 2. Populate benchmark test cases in Testing Utilities dropdown
    try {
      const samples = await ApiClient.getSamples();
      if (sampleSelect && samples.length > 0) {
        samples.forEach((s) => {
          const opt = document.createElement('option');
          opt.value = s.filename;
          opt.textContent = `${s.id}: ${s.title}`;
          sampleSelect.appendChild(opt);
        });
      }
    } catch (e) {
      console.warn('[Workspace] Sample loading error:', e);
    }

    // 3. Wire Viewer Mode Switcher (Original / CLAHE / Ben Graham)
    if (layerSwitcher) {
      layerSwitcher.addEventListener('click', (e) => {
        const btn = e.target.closest('.rx-viewer-mode-btn');
        if (btn) switchLayer(btn.getAttribute('data-layer'));
      });
    }

    // 4. Wire Zoom, Reset, Fullscreen & Drag-to-Pan controls
    if (zoomInBtn) zoomInBtn.addEventListener('click', () => adjustZoom(ZOOM_STEP));
    if (zoomOutBtn) zoomOutBtn.addEventListener('click', () => adjustZoom(-ZOOM_STEP));
    if (zoomResetBtn) zoomResetBtn.addEventListener('click', resetViewerTransform);
    if (fullscreenBtn) fullscreenBtn.addEventListener('click', toggleFullscreen);

    if (viewerStage) {
      viewerStage.addEventListener('wheel', (e) => {
        if (!bodyEl.classList.contains('rx-state-results')) return;
        e.preventDefault();
        adjustZoom(e.deltaY < 0 ? 0.2 : -0.2);
      }, { passive: false });

      viewerStage.addEventListener('pointerdown', (e) => {
        if (viewerZoom <= 1 || e.button !== 0) return;
        isPanning = true;
        panStartX = e.clientX - panX;
        panStartY = e.clientY - panY;
        viewerStage.classList.add('is-panning');
        viewerStage.setPointerCapture?.(e.pointerId);
      });

      viewerStage.addEventListener('pointermove', (e) => {
        if (!isPanning) return;
        panX = e.clientX - panStartX;
        panY = e.clientY - panStartY;
        applyViewerTransform();
      });

      const endPan = () => {
        if (!isPanning) return;
        isPanning = false;
        viewerStage.classList.remove('is-panning');
      };
      viewerStage.addEventListener('pointerup', endPan);
      viewerStage.addEventListener('pointercancel', endPan);
    }

    // 5. Wire Right-Panel Segmented Tabs with keyboard navigation
    if (tabOverviewBtn) tabOverviewBtn.addEventListener('click', () => activateRightTab('overview', false));
    if (tabInterpBtn) tabInterpBtn.addEventListener('click', () => activateRightTab('interp', false));
    [tabOverviewBtn, tabInterpBtn].filter(Boolean).forEach((btn) => {
      btn.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          const next = btn === tabOverviewBtn ? 'interp' : 'overview';
          activateRightTab(next, true);
        } else if (e.key === 'Home') {
          e.preventDefault();
          activateRightTab('overview', true);
        } else if (e.key === 'End') {
          e.preventDefault();
          activateRightTab('interp', true);
        }
      });
    });

    // 6. Populate pending stage icons cleanly on initialization
    STAGE_ORDER.forEach((stage) => setStageState(stage, 'pending'));

    // 7. Restore existing analysis or display clean Upload state
    await restoreSession();
  }

  // Dropzone & File Picker Events
  if (browseBtn && fileInput) {
    browseBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      fileInput.click();
    });
  }

  if (dropzone && fileInput) {
    dropzone.addEventListener('click', (e) => {
      if (e.target.closest('#rxBrowseBtn')) return;
      fileInput.click();
    });
    dropzone.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        fileInput.click();
      }
    });

    dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropzone.classList.add('is-drag-over');
    });

    dropzone.addEventListener('dragleave', (e) => {
      if (!dropzone.contains(e.relatedTarget)) {
        dropzone.classList.remove('is-drag-over');
      }
    });

    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.classList.remove('is-drag-over');
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        handleFileSelect(e.dataTransfer.files[0]);
      }
    });

    fileInput.addEventListener('change', (e) => {
      if (e.target.files && e.target.files[0]) {
        handleFileSelect(e.target.files[0]);
      }
    });
  }

  if (replaceImgBtn && fileInput) {
    replaceImgBtn.addEventListener('click', () => fileInput.click());
  }

  if (removeImgBtn) {
    removeImgBtn.addEventListener('click', clearSelection);
  }

  // Advanced Settings Toggle & Sample Selector
  if (advancedToggle) {
    advancedToggle.addEventListener('click', toggleAdvancedSettings);
  }

  if (sampleSelect) {
    sampleSelect.addEventListener('change', (e) => handleSampleSelect(e.target.value));
  }

  // Model Info Modal Events (wired for both Upload/Loading and Results headers)
  if (modelInfoBtn) modelInfoBtn.addEventListener('click', () => openModelModal(modelInfoBtn));
  if (resModelInfoBtn) resModelInfoBtn.addEventListener('click', () => openModelModal(resModelInfoBtn));
  if (modelInfoClose) modelInfoClose.addEventListener('click', closeModelModal);
  if (modelInfoModal) {
    modelInfoModal.addEventListener('click', (e) => {
      if (e.target === modelInfoModal) closeModelModal();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && modelInfoModal && modelInfoModal.classList.contains('is-open')) {
      closeModelModal();
    }
  });

  // Run Analysis Submission (shared between primary CTA and Retry Analysis)
  async function executeAnalysis() {
    if (isSubmitting || !selectionValid || (!selectedFile && !selectedSample)) return;

    isSubmitting = true;
    updateSubmitButton();
    resetLoadingUI();
    setViewState('loading');

    const policy = triagePolicy ? triagePolicy.value : 'screening';
    const requestToken = AnalysisState.createRequestToken();

    const handleStageEvent = (stage, status) => {
      if (!AnalysisState.isRequestActive(requestToken)) return;
      if (STAGE_ORDER.includes(stage)) {
        setStageState(stage, status === 'complete' ? 'complete' : 'processing');
      }
    };

    try {
      let result;
      if (selectedFile) {
        result = await ApiClient.analyzeFile(selectedFile, policy, { onStage: handleStageEvent });
      } else {
        result = await ApiClient.analyzeSample(selectedSample, policy, { onStage: handleStageEvent });
      }

      if (!AnalysisState.isRequestActive(requestToken)) {
        return;
      }

      // Stop scanning and loading ring animations cleanly before transitioning
      stopLoadingAnimations();

      // Handle backend retinal validation rejection concisely in the Upload preview state
      if (result && result.status === 'invalid_image') {
        const meta = result.image_metadata || {};
        const displayName = selectedFile ? selectedFile.name : (selectedSample || 'Selected image');
        const sizeText = selectedFile ? formatFileSize(selectedFile.size) : null;
        setViewState('upload');
        selectionValid = false;
        showPreviewCard({
          src: result.images?.original || activeObjectUrl || null,
          filename: displayName,
          resolution: meta.resolution || 'Unknown',
          sizeText: sizeText,
          statusKind: 'error',
          statusText: meta.validation_message || 'Not a valid retinal fundus image. Please replace it.',
          showPlaceholder: false
        });
        return;
      }

      // Attach detected source format locally so viewer footer persists it across refreshes
      const detectedFormat = detectFormatFromSelection();
      if (detectedFormat && result && result.image_metadata) {
        result.image_metadata.source_format = detectedFormat;
      }

      await AnalysisState.save(result, requestToken);

      if (AnalysisState.isRequestActive(requestToken)) {
        renderAnalysis(result);
      }
    } catch (err) {
      if (AnalysisState.isRequestActive(requestToken)) {
        showLoadingError(`Analysis failed: ${err.message}`);
      }
    } finally {
      isSubmitting = false;
      updateSubmitButton();
    }
  }

  if (analyzeBtn) {
    analyzeBtn.addEventListener('click', executeAnalysis);
  }

  if (retryAnalysisBtn) {
    retryAnalysisBtn.addEventListener('click', executeAnalysis);
  }

  if (backToUploadBtn) {
    backToUploadBtn.addEventListener('click', () => {
      stopLoadingAnimations();
      setViewState('upload');
      updateSubmitButton();
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener('click', resetWorkspace);
  }

  document.addEventListener('DOMContentLoaded', init);

})(window);
