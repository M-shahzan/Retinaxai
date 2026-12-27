/**
 * RetinaXAI — Explainability: Interactive Lesion Candidates Controller
 * Drives the persistent Candidate Region Viewer (image + fused DR Grad-CAM++ heatmap
 * + interactive SVG bounding boxes) and the dynamic right-hand panel
 * (Candidate Analysis overview <-> Selected Candidate details).
 *
 * Reads actual backend array formats:
 *   - bounding_box: [x, y, w, h] in original image pixel coordinates
 *   - centroid: [cx, cy] true connected-component mask centroid
 *   - area: component pixel area (px²)
 *   - max_activation / mean_activation: normalized attention intensity [0, 1]
 */

(function (window) {
  'use strict';

  const MIN_ZOOM = 1;
  const MAX_ZOOM = 4;
  const ZOOM_STEP = 0.35;

  // DOM References
  const viewerEl = document.getElementById('rxLcViewer');
  const stageEl = document.getElementById('rxLcStage');
  const mediaEl = document.getElementById('rxLcMedia');
  const baseImg = document.getElementById('rxLcBaseImg');
  const heatmapImg = document.getElementById('rxLcHeatmapImg');
  const svgEl = document.getElementById('rxLcSvg');
  const metaEl = document.getElementById('rxLcMeta');

  const zoomInBtn = document.getElementById('rxLcZoomIn');
  const zoomOutBtn = document.getElementById('rxLcZoomOut');
  const resetBtn = document.getElementById('rxLcReset');
  const fsBtn = document.getElementById('rxLcFullscreen');

  const toggleBoxes = document.getElementById('rxLcToggleBoxes');
  const toggleHeatmap = document.getElementById('rxLcToggleHeatmap');
  const opacityGroup = document.getElementById('rxLcOpacityGroup');
  const opacitySlider = document.getElementById('rxLcOpacitySlider');
  const opacityVal = document.getElementById('rxLcOpacityVal');
  const modesWrap = document.getElementById('rxLcModes');

  const stateOverview = document.getElementById('rxLcStateOverview');
  const stateDetail = document.getElementById('rxLcStateDetail');

  const totalCountEl = document.getElementById('rxLcTotalCount');
  const totalAreaEl = document.getElementById('rxLcTotalArea');
  const typeFilter = document.getElementById('rxLcTypeFilter');
  const tableBody = document.getElementById('rxLcTableBody');
  const zeroState = document.getElementById('rxLcZeroState');

  const methodBtn = document.getElementById('rxLcMethodBtn');
  const methodPanel = document.getElementById('rxLcMethodPanel');
  const methodList = document.getElementById('rxLcMethodList');

  const backBtn = document.getElementById('rxLcBackBtn');
  const selTitle = document.getElementById('rxLcSelTitle');
  const selEstimate = document.getElementById('rxLcSelEstimate');
  const selPeak = document.getElementById('rxLcSelPeak');
  const selArea = document.getElementById('rxLcSelArea');
  const selInterpretation = document.getElementById('rxLcSelInterpretation');
  const selRelevance = document.getElementById('rxLcSelRelevance');
  const techBtn = document.getElementById('rxLcTechBtn');
  const techPanel = document.getElementById('rxLcTechPanel');
  const techList = document.getElementById('rxLcTechList');

  // Shared Component State
  let currentImages = {};
  let currentLoc = {};
  let allCandidates = [];
  let imgW = 0;
  let imgH = 0;
  let selectedId = null;
  let activeFilter = 'all';

  // Viewer Transform State
  let zoom = 1;
  let panX = 0;
  let panY = 0;
  let savedOverviewView = null;
  let isPanning = false;
  let panStartX = 0;
  let panStartY = 0;

  // --------------------------------------------------------------------------
  // Safe Data Parsing Helpers (supports backend arrays without fabrication)
  // --------------------------------------------------------------------------
  function parseBBox(c) {
    if (Array.isArray(c.bounding_box) && c.bounding_box.length === 4) {
      const [x, y, w, h] = c.bounding_box.map(Number);
      if ([x, y, w, h].every(Number.isFinite) && w > 0 && h > 0) {
        return { x, y, w, h };
      }
    }
    if (c.bbox && typeof c.bbox === 'object') {
      const { x, y, w, h } = c.bbox;
      if ([x, y, w, h].every((v) => Number.isFinite(Number(v))) && Number(w) > 0 && Number(h) > 0) {
        return { x: Number(x), y: Number(y), w: Number(w), h: Number(h) };
      }
    }
    return null;
  }

  function parseCentroid(c) {
    if (Array.isArray(c.centroid) && c.centroid.length === 2) {
      const [cx, cy] = c.centroid.map(Number);
      if (Number.isFinite(cx) && Number.isFinite(cy)) return { x: cx, y: cy };
    }
    if (c.centroid && typeof c.centroid === 'object') {
      const cx = Number(c.centroid.x);
      const cy = Number(c.centroid.y);
      if (Number.isFinite(cx) && Number.isFinite(cy)) return { x: cx, y: cy };
    }
    return null;
  }

  function parseResolution(meta, src) {
    if (meta && typeof meta.resolution === 'string') {
      const m = meta.resolution.match(/(\d+)\s*[x×]\s*(\d+)/i);
      if (m) return { w: Number(m[1]), h: Number(m[2]) };
    }
    if (baseImg && baseImg.naturalWidth > 0) {
      return { w: baseImg.naturalWidth, h: baseImg.naturalHeight };
    }
    return { w: 0, h: 0 };
  }

  function detectFormat(meta, src) {
    if (meta && meta.source_format) return String(meta.source_format).toUpperCase();
    if (typeof src === 'string') {
      const m = src.match(/^data:image\/([a-z0-9+.-]+);base64,/i);
      if (m) {
        const raw = m[1].toUpperCase();
        return raw === 'JPG' ? 'JPEG' : raw;
      }
    }
    return '';
  }

  function getDisplayId(c, fallbackIdx) {
    return c.lesion_id != null ? Number(c.lesion_id) : fallbackIdx + 1;
  }

  function getEstimatedLabel(c) {
    return c.name ? String(c.name) : 'Activation Region';
  }

  function getPeakPct(c) {
    const v = Number(c.max_activation);
    return Number.isFinite(v) ? v * 100 : null;
  }

  function getMeanPct(c) {
    const v = Number(c.mean_activation);
    return Number.isFinite(v) ? v * 100 : null;
  }

  function getAreaPx(c) {
    const v = Number(c.area);
    return Number.isFinite(v) && v >= 0 ? Math.round(v) : null;
  }

  /**
   * Maps normalized peak relative activation intensity to a visual priority tier.
   * Reflects model activation intensity — not clinically confirmed lesion severity.
   */
  function getActivationTier(c) {
    const pct = getPeakPct(c);
    if (pct != null && pct >= 70) {
      return {
        key: 'high',
        label: 'High',
        stroke: '#EF4444',
        badge: '#DC2626',
        fill: 'rgba(239, 68, 68, 0.09)',
        fillHover: 'rgba(239, 68, 68, 0.2)'
      };
    }
    if (pct != null && pct >= 48) {
      return {
        key: 'mod',
        label: 'Moderate',
        stroke: '#F59E0B',
        badge: '#D97706',
        fill: 'rgba(245, 158, 11, 0.09)',
        fillHover: 'rgba(245, 158, 11, 0.2)'
      };
    }
    return {
      key: 'low',
      label: 'Low',
      stroke: '#22C55E',
      badge: '#16A34A',
      fill: 'rgba(34, 197, 94, 0.09)',
      fillHover: 'rgba(34, 197, 94, 0.2)'
    };
  }

  // --------------------------------------------------------------------------
  // Media Sizing & Pan/Zoom Alignment
  // --------------------------------------------------------------------------
  function fitMediaFrame() {
    if (!stageEl || !mediaEl || !imgW || !imgH) return;
    const rect = stageEl.getBoundingClientRect();
    if (rect.width <= 10 || rect.height <= 10) return;
    const availW = Math.max(120, rect.width - 16);
    const availH = Math.max(120, rect.height - 12);
    const aspect = imgW / imgH;
    let w = availW;
    let h = w / aspect;
    if (h > availH) {
      h = availH;
      w = h * aspect;
    }
    mediaEl.style.width = `${Math.round(w)}px`;
    mediaEl.style.height = `${Math.round(h)}px`;
  }

  function applyTransform() {
    if (!mediaEl) return;
    if (zoom <= 1.001) {
      zoom = 1;
      panX = 0;
      panY = 0;
    }
    mediaEl.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
    // Counter-scale badge tags smoothly so labels stay crisp when zoomed
    if (svgEl) {
      const invScale = 1 / Math.pow(zoom, 0.72);
      svgEl.querySelectorAll('.rx-lc-box-tag').forEach((tag) => {
        const ax = Number(tag.getAttribute('data-ax'));
        const ay = Number(tag.getAttribute('data-ay'));
        if (Number.isFinite(ax) && Number.isFinite(ay)) {
          tag.setAttribute('transform', `translate(${ax} ${ay}) scale(${invScale.toFixed(3)}) translate(${-ax} ${-ay})`);
        }
      });
    }
    if (stageEl) stageEl.classList.toggle('is-zoomed', zoom > 1);
    if (zoomInBtn) zoomInBtn.disabled = zoom >= MAX_ZOOM - 0.01;
    if (zoomOutBtn) zoomOutBtn.disabled = zoom <= MIN_ZOOM + 0.01;
  }

  function adjustZoom(delta) {
    zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round((zoom + delta) * 100) / 100));
    applyTransform();
  }

  function resetView() {
    zoom = 1;
    panX = 0;
    panY = 0;
    applyTransform();
  }

  function focusOnCandidate(candidate) {
    const bbox = parseBBox(candidate);
    if (!bbox || !imgW || !imgH || !mediaEl) return;

    const mW = mediaEl.offsetWidth;
    const mH = mediaEl.offsetHeight;
    if (!mW || !mH) return;

    // Gentle zoom capped so user keeps clear retinal context
    const boxRatioW = bbox.w / imgW;
    const boxRatioH = bbox.h / imgH;
    const desired = Math.min(0.45 / Math.max(boxRatioW, 0.05), 0.45 / Math.max(boxRatioH, 0.05));
    const targetZoom = Math.min(2.35, Math.max(1.35, desired));

    const centerX = ((bbox.x + bbox.w / 2) / imgW - 0.5) * mW;
    const centerY = ((bbox.y + bbox.h / 2) / imgH - 0.5) * mH;

    zoom = Math.round(targetZoom * 100) / 100;
    panX = Math.round(-centerX * zoom);
    panY = Math.round(-centerY * zoom);
    applyTransform();
  }

  // --------------------------------------------------------------------------
  // Interactive SVG Bounding Box Overlay
  // --------------------------------------------------------------------------
  function renderBoundingBoxes() {
    if (!svgEl || !imgW || !imgH) return;
    svgEl.setAttribute('viewBox', `0 0 ${imgW} ${imgH}`);

    const fontPx = Math.max(16, Math.round(Math.min(imgW, imgH) * 0.032));
    const padX = fontPx * 0.55;
    const tagH = fontPx * 1.48;
    const tagYOffset = tagH * 0.92;

    const ns = 'http://www.w3.org/2000/svg';
    svgEl.innerHTML = '';

    // Draw larger boxes first so smaller overlapping boxes remain easily clickable on top!
    const indexed = allCandidates.map((c, idx) => ({
      c,
      id: getDisplayId(c, idx),
      bbox: parseBBox(c),
      area: getAreaPx(c) || 0
    })).filter((item) => item.bbox);

    indexed.sort((a, b) => b.area - a.area);

    indexed.forEach(({ c, id, bbox }) => {
      const tier = getActivationTier(c);
      const g = document.createElementNS(ns, 'g');
      g.setAttribute('class', 'rx-lc-box-group');
      g.setAttribute('data-id', String(id));
      g.setAttribute('data-tier', tier.key);
      g.setAttribute('tabindex', '0');
      g.setAttribute('role', 'button');
      g.style.setProperty('--lc-box-stroke', tier.stroke);
      g.style.setProperty('--lc-badge-bg', tier.badge);
      g.style.setProperty('--lc-box-fill', tier.fill);
      g.style.setProperty('--lc-box-fill-hover', tier.fillHover);
      const peakStr = getPeakPct(c) != null ? `, peak attention ${getPeakPct(c).toFixed(1)}% (${tier.label} intensity)` : '';
      g.setAttribute('aria-label', `Select Candidate #${id}${peakStr}`);

      if (selectedId != null) {
        if (id === selectedId) g.classList.add('is-selected');
        else g.classList.add('is-dimmed');
      }

      const rect = document.createElementNS(ns, 'rect');
      rect.setAttribute('class', 'rx-lc-box-rect');
      rect.setAttribute('x', bbox.x);
      rect.setAttribute('y', bbox.y);
      rect.setAttribute('width', bbox.w);
      rect.setAttribute('height', bbox.h);
      rect.setAttribute('rx', Math.max(4, fontPx * 0.22));
      g.appendChild(rect);

      // Concise numbered tag (#1, #2, #3) — never obstructs image with full lesion names
      const labelText = `#${id}`;
      const tagW = Math.max(fontPx * 2.1, labelText.length * fontPx * 0.72 + padX * 2);
      const tagX = Math.max(0, Math.min(imgW - tagW, bbox.x));
      const tagY = bbox.y - tagYOffset >= 0 ? bbox.y - tagYOffset : bbox.y + 4;
      const anchorY = bbox.y - tagYOffset >= 0 ? bbox.y : tagY;

      const tagGroup = document.createElementNS(ns, 'g');
      tagGroup.setAttribute('class', 'rx-lc-box-tag');
      tagGroup.setAttribute('data-ax', String(tagX));
      tagGroup.setAttribute('data-ay', String(anchorY));

      const tagBg = document.createElementNS(ns, 'rect');
      tagBg.setAttribute('class', 'rx-lc-box-label-bg');
      tagBg.setAttribute('x', tagX);
      tagBg.setAttribute('y', tagY);
      tagBg.setAttribute('width', tagW);
      tagBg.setAttribute('height', tagH);
      tagBg.setAttribute('rx', fontPx * 0.34);
      tagGroup.appendChild(tagBg);

      const textEl = document.createElementNS(ns, 'text');
      textEl.setAttribute('class', 'rx-lc-box-label-text');
      textEl.setAttribute('x', tagX + tagW / 2);
      textEl.setAttribute('y', tagY + tagH / 2);
      textEl.setAttribute('font-size', fontPx);
      textEl.textContent = labelText;
      tagGroup.appendChild(textEl);

      g.appendChild(tagGroup);

      g.addEventListener('click', (e) => {
        e.stopPropagation();
        selectCandidate(id, true);
      });

      g.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          selectCandidate(id, true);
        }
      });

      svgEl.appendChild(g);
    });
  }

  function updateBoxHighlightStyles() {
    if (!svgEl) return;
    svgEl.querySelectorAll('.rx-lc-box-group').forEach((g) => {
      const id = Number(g.getAttribute('data-id'));
      g.classList.remove('is-selected', 'is-dimmed');
      if (selectedId != null) {
        if (id === selectedId) g.classList.add('is-selected');
        else g.classList.add('is-dimmed');
      }
    });
  }

  // --------------------------------------------------------------------------
  // Right Panel: Candidate Register (Default State) & Methodology
  // --------------------------------------------------------------------------
  function populateTypeFilter() {
    if (!typeFilter) return;
    const types = Array.from(new Set(allCandidates.map((c) => getEstimatedLabel(c))));
    if (types.length > 1) {
      typeFilter.innerHTML = `<option value="all">All Types (${allCandidates.length})</option>` +
        types.map((t) => `<option value="${t}">${t}</option>`).join('');
      typeFilter.classList.add('is-visible');
      typeFilter.value = types.includes(activeFilter) ? activeFilter : 'all';
    } else {
      activeFilter = 'all';
      typeFilter.classList.remove('is-visible');
    }
  }

  function renderTable() {
    if (!tableBody || !zeroState) return;
    const filtered = allCandidates
      .map((c, idx) => ({ c, id: getDisplayId(c, idx) }))
      .filter(({ c }) => activeFilter === 'all' || getEstimatedLabel(c) === activeFilter);

    if (filtered.length === 0) {
      tableBody.innerHTML = '';
      zeroState.style.display = 'block';
      return;
    }

    zeroState.style.display = 'none';
    tableBody.innerHTML = filtered.map(({ c, id }) => {
      const area = getAreaPx(c);
      const peak = getPeakPct(c);
      const tier = getActivationTier(c);
      const isSel = selectedId === id;
      return `
        <tr data-id="${id}" tabindex="0" role="button" class="${isSel ? 'is-selected' : ''}" aria-label="Inspect Candidate #${id} (${tier.label} activation)">
          <td class="rx-lc-td-num" style="font-weight:700;"><span class="rx-lc-row-id"><span class="rx-lc-sev-dot rx-lc-sev-dot--${tier.key}" title="${tier.label} relative activation"></span>#${id}</span></td>
          <td>${getEstimatedLabel(c)}</td>
          <td class="rx-lc-td-num">${area != null ? area.toLocaleString() : '—'}</td>
          <td class="rx-lc-td-act" style="color:${tier.badge};">${peak != null ? `${peak.toFixed(1)}%` : '—'}</td>
        </tr>
      `;
    }).join('');

    tableBody.querySelectorAll('tr[data-id]').forEach((row) => {
      const id = Number(row.getAttribute('data-id'));
      row.addEventListener('click', () => selectCandidate(id, true));
      row.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          selectCandidate(id, true);
        }
      });
    });
  }

  function renderMethodology() {
    if (!methodList) return;
    const otsu = Number.isFinite(Number(currentLoc.otsu_cutoff)) ? Number(currentLoc.otsu_cutoff).toFixed(4) : 'Computed per scan';
    const rows = [
      ['Attention source', 'Multi-scale DR Grad-CAM++'],
      ['Layer fusion weights', '[0.20, 0.30, 0.50]'],
      ['Tissue mask erosion', '3.5% margin'],
      ['Otsu cutoff (this scan)', otsu],
      ['Minimum cutoff floor', '0.25 (normalized [0, 1])'],
      ['Connected components', '8-neighbor extraction'],
      ['Area bounds', '20 px² to 15% of frame'],
      ['Activation range', 'Normalized [0, 1] relative'],
      ['Type labeling', 'Heuristic RGB/HSV/LAB + shape (unverified)']
    ];
    methodList.innerHTML = rows.map(([k, v]) => `
      <div class="rx-lc-kv-row">
        <span class="rx-lc-kv-key">${k}</span>
        <span class="rx-lc-kv-val">${v}</span>
      </div>`).join('');
  }

  // --------------------------------------------------------------------------
  // Deterministic Per-Candidate Interpretation & Clinical Relevance
  // Uses actual candidate metrics — zero identical generic text or causal claims.
  // --------------------------------------------------------------------------
  function buildRegionInterpretation(c, id) {
    const peak = getPeakPct(c);
    const mean = getMeanPct(c);
    const area = getAreaPx(c);
    const totalImgPx = imgW > 0 && imgH > 0 ? imgW * imgH : null;
    const areaPct = area != null && totalImgPx ? (area / totalImgPx) * 100 : null;
    const circ = Number(c.circularity);
    const aspect = Number(c.aspect_ratio);

    const peaks = allCandidates.map(getPeakPct).filter((v) => v != null);
    const maxPeak = peaks.length ? Math.max(...peaks) : null;

    let intensityPhrase = 'shows localized attention';
    if (peak != null && maxPeak != null && peaks.length > 1) {
      if (Math.abs(peak - maxPeak) < 0.2) {
        intensityPhrase = `carries the highest peak relative activation (${peak.toFixed(1)}%) among the extracted candidates`;
      } else if (peak >= maxPeak * 0.85) {
        intensityPhrase = `shows relatively strong peak activation (${peak.toFixed(1)}%), close to the scan's maximum (${maxPeak.toFixed(1)}%)`;
      } else {
        intensityPhrase = `shows lower relative activation (${peak.toFixed(1)}%) compared to the scan's peak candidate (${maxPeak.toFixed(1)}%)`;
      }
    } else if (peak != null) {
      intensityPhrase = `has a peak relative activation of ${peak.toFixed(1)}%`;
    }

    const meanPhrase = mean != null ? ` with a mean activation of ${mean.toFixed(1)}% across the component` : '';
    const extentPhrase = area != null
      ? (areaPct != null
          ? `It spans approximately ${area.toLocaleString()} px² (${areaPct.toFixed(2)}% of the image frame)`
          : `It spans approximately ${area.toLocaleString()} px²`)
      : 'Its pixel extent is unavailable';

    let shapePhrase = '';
    if (Number.isFinite(circ) && Number.isFinite(aspect)) {
      if (aspect > 2.0) shapePhrase = ` and exhibits an elongated footprint (aspect ratio ${aspect.toFixed(2)}, circularity ${circ.toFixed(2)})`;
      else if (circ >= 0.65) shapePhrase = ` with a relatively compact, rounded footprint (circularity ${circ.toFixed(2)})`;
      else shapePhrase = ` with an irregular contour (circularity ${circ.toFixed(2)}, aspect ratio ${aspect.toFixed(2)})`;
    }

    const locationPhrase = c.quadrant ? `, positioned in the ${c.quadrant}` : '';
    return `Candidate #${id} ${intensityPhrase}${meanPhrase} in the multi-scale fused DR Grad-CAM++ map. ${extentPhrase}${shapePhrase}${locationPhrase}. It was extracted via Otsu adaptive thresholding and connected-component analysis; activation intensity does not establish causal responsibility for the model prediction.`;
  }

  function buildClinicalRelevance(c) {
    const q = c.quadrant ? String(c.quadrant) : '';
    const isCentral = q.toLowerCase().includes('central') || q.toLowerCase().includes('macular');
    const locNote = isCentral
      ? 'Because this cluster overlaps the central region of the image frame, closer inspection may help assess proximity to the macula.'
      : q
        ? `Because this cluster lies in the ${q}, closer inspection may help review peripheral or arcadal retinal tissue in that area.`
        : 'Closer inspection of the corresponding retinal tissue may help assess local appearance.';
    return `${locNote} Relative activation intensity alone cannot confirm the presence, severity, or specific type of any retinal lesion.`;
  }

  function renderSelectedDetails(c, id) {
    if (selTitle) selTitle.textContent = `Candidate #${id}`;

    if (selEstimate) {
      selEstimate.textContent = c.name
        ? `Unverified morphological estimate: ${c.name}`
        : 'Neutral label: Activation Region (no morphological subtype verified)';
    }

    const peak = getPeakPct(c);
    const area = getAreaPx(c);
    const tier = getActivationTier(c);
    if (selPeak) {
      selPeak.textContent = peak != null ? `${peak.toFixed(1)}%` : '—';
      selPeak.style.color = tier.badge;
    }
    if (selArea) selArea.textContent = area != null ? area.toLocaleString() : '—';

    if (selInterpretation) selInterpretation.textContent = buildRegionInterpretation(c, id);
    if (selRelevance) selRelevance.textContent = buildClinicalRelevance(c);

    // Technical Details (strictly actual available backend fields — zero fabricated values)
    if (techList) {
      const bbox = parseBBox(c);
      const cent = parseCentroid(c);
      const mean = getMeanPct(c);
      const rows = [];

      if (bbox) rows.push(['Bounding box (X, Y, W, H)', `${Math.round(bbox.x)}, ${Math.round(bbox.y)}, ${Math.round(bbox.w)}, ${Math.round(bbox.h)} px`]);
      if (cent) rows.push(['Component centroid (X, Y)', `${cent.x.toFixed(1)}, ${cent.y.toFixed(1)} px`]);
      if (area != null) rows.push(['Estimated component area', `${area.toLocaleString()} px²`]);
      if (peak != null) rows.push(['Peak activation', `${peak.toFixed(1)}%`]);
      if (mean != null) rows.push(['Mean activation', `${mean.toFixed(1)}%`]);
      if (Number.isFinite(Number(c.circularity))) rows.push(['Circularity', Number(c.circularity).toFixed(3)]);
      if (Number.isFinite(Number(c.aspect_ratio))) rows.push(['Aspect ratio', Number(c.aspect_ratio).toFixed(2)]);
      if (c.quadrant) rows.push(['Image quadrant', c.quadrant]);
      if (imgW > 0 && imgH > 0) rows.push(['Coordinate space', `${imgW} × ${imgH} px`]);
      rows.push(['Classification method', c.name ? 'Heuristic RGB/HSV/LAB + shape (unverified)' : 'None']);

      techList.innerHTML = rows.map(([k, v]) => `
        <div class="rx-lc-kv-row">
          <span class="rx-lc-kv-key">${k}</span>
          <span class="rx-lc-kv-val">${v}</span>
        </div>`).join('');
    }
  }

  // --------------------------------------------------------------------------
  // Unified Selection State Machine
  // --------------------------------------------------------------------------
  function selectCandidate(id, shouldFocus) {
    const idx = allCandidates.findIndex((c, i) => getDisplayId(c, i) === id);
    if (idx === -1) return;

    const wasEmpty = selectedId == null;
    if (wasEmpty) {
      savedOverviewView = { zoom, panX, panY };
    }

    selectedId = id;
    const candidate = allCandidates[idx];

    if (stateOverview) stateOverview.classList.remove('is-active');
    if (stateDetail) stateDetail.classList.add('is-active');

    // Reset Technical Details collapsed on candidate switch for clean reading
    if (techBtn && techPanel) {
      techBtn.setAttribute('aria-expanded', 'false');
      techPanel.setAttribute('aria-hidden', 'true');
      techPanel.classList.remove('is-open');
    }

    renderSelectedDetails(candidate, id);
    updateBoxHighlightStyles();

    if (shouldFocus) {
      focusOnCandidate(candidate);
    }
  }

  function clearSelection() {
    if (selectedId == null) return;
    selectedId = null;

    if (stateDetail) stateDetail.classList.remove('is-active');
    if (stateOverview) stateOverview.classList.add('is-active');

    updateBoxHighlightStyles();
    renderTable();

    if (savedOverviewView) {
      zoom = savedOverviewView.zoom;
      panX = savedOverviewView.panX;
      panY = savedOverviewView.panY;
      savedOverviewView = null;
      applyTransform();
    }
  }

  // --------------------------------------------------------------------------
  // Image Mode & Overlay Controls
  // --------------------------------------------------------------------------
  function setMode(modeKey) {
    const src = currentImages[modeKey] || currentImages.original || '';
    if (src && baseImg) baseImg.src = src;
    if (modesWrap) {
      modesWrap.querySelectorAll('.rx-viewer-mode-btn').forEach((btn) => {
        const active = btn.getAttribute('data-mode') === modeKey;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', String(active));
      });
    }
    // Preserves zoom, pan, heatmap opacity, toggles, and selected candidate
  }

  function updateHeatmapOpacity() {
    if (!opacitySlider || !heatmapImg) return;
    const pct = Math.max(0, Math.min(100, Number(opacitySlider.value)));
    if (opacityVal) opacityVal.textContent = `${Math.round(pct)}%`;
    opacitySlider.style.setProperty('--rx-lc-pct', `${pct}%`);
    heatmapImg.style.opacity = String(pct / 100);
  }

  function syncHeatmapVisibility() {
    const show = toggleHeatmap ? toggleHeatmap.checked : true;
    if (heatmapImg) heatmapImg.classList.toggle('is-hidden', !show);
    if (opacitySlider) opacitySlider.disabled = !show;
    if (opacityGroup) opacityGroup.classList.toggle('is-disabled', !show);
  }

  function toggleAccordion(btn, panel) {
    if (!btn || !panel) return;
    const open = btn.getAttribute('aria-expanded') === 'true';
    btn.setAttribute('aria-expanded', String(!open));
    panel.setAttribute('aria-hidden', String(open));
    panel.classList.toggle('is-open', !open);
  }

  // --------------------------------------------------------------------------
  // Public Loader API (called by explainability.js when state loads)
  // --------------------------------------------------------------------------
  function load(state) {
    if (!state || !state.images || !state.images.original) return;

    currentImages = state.images || {};
    currentLoc = state.lesion_localization || {};
    allCandidates = Array.isArray(currentLoc.candidates) ? currentLoc.candidates : [];
    selectedId = null;
    savedOverviewView = null;
    activeFilter = 'all';

    // Reset panel to default overview
    if (stateDetail) stateDetail.classList.remove('is-active');
    if (stateOverview) stateOverview.classList.add('is-active');

    // Summary metrics (non-overlapping connected component sum)
    const computedAreaSum = allCandidates.reduce((acc, c) => acc + (getAreaPx(c) || 0), 0);
    const displayArea = Number.isFinite(Number(currentLoc.total_area_px)) && Number(currentLoc.total_area_px) >= 0
      ? Number(currentLoc.total_area_px)
      : computedAreaSum;

    if (totalCountEl) totalCountEl.textContent = String(allCandidates.length);
    if (totalAreaEl) totalAreaEl.textContent = Math.round(displayArea).toLocaleString();

    // Parse image dimensions & format
    const meta = state.image_metadata || {};
    const res = parseResolution(meta, currentImages.original);
    imgW = res.w;
    imgH = res.h;
    const fmt = detectFormat(meta, currentImages.original);
    if (metaEl) {
      const resText = imgW && imgH ? `${imgW} × ${imgH}` : '';
      metaEl.textContent = resText && fmt ? `${resText} · ${fmt}` : (resText || fmt || '');
    }

    // Load images
    if (baseImg) {
      baseImg.onload = () => {
        if (!imgW || !imgH) {
          imgW = baseImg.naturalWidth;
          imgH = baseImg.naturalHeight;
        }
        fitMediaFrame();
        renderBoundingBoxes();
      };
      baseImg.src = currentImages.original;
    }

    if (heatmapImg) {
      const hSrc = currentImages.fused_cam_heatmap || '';
      heatmapImg.src = hSrc;
      heatmapImg.style.display = hSrc ? 'block' : 'none';
    }

    setMode('original');
    updateHeatmapOpacity();
    syncHeatmapVisibility();
    populateTypeFilter();
    renderTable();
    renderMethodology();
    fitMediaFrame();
    renderBoundingBoxes();
    resetView();
  }

  // Event Wiring
  if (zoomInBtn) zoomInBtn.addEventListener('click', () => adjustZoom(ZOOM_STEP));
  if (zoomOutBtn) zoomOutBtn.addEventListener('click', () => adjustZoom(-ZOOM_STEP));
  if (resetBtn) resetBtn.addEventListener('click', resetView);
  if (fsBtn && viewerEl) {
    fsBtn.addEventListener('click', () => {
      if (document.fullscreenElement === viewerEl) document.exitFullscreen?.();
      else viewerEl.requestFullscreen?.().catch(() => {});
    });
  }

  document.addEventListener('fullscreenchange', () => {
    window.requestAnimationFrame(fitMediaFrame);
  });

  if (stageEl) {
    stageEl.addEventListener('wheel', (e) => {
      e.preventDefault();
      adjustZoom(e.deltaY < 0 ? 0.2 : -0.2);
    }, { passive: false });

    stageEl.addEventListener('pointerdown', (e) => {
      if (e.target.closest('.rx-lc-box-group') || zoom <= 1 || e.button !== 0) return;
      isPanning = true;
      panStartX = e.clientX - panX;
      panStartY = e.clientY - panY;
      stageEl.classList.add('is-panning');
      stageEl.setPointerCapture?.(e.pointerId);
    });

    stageEl.addEventListener('pointermove', (e) => {
      if (!isPanning) return;
      panX = e.clientX - panStartX;
      panY = e.clientY - panStartY;
      applyTransform();
    });

    const endPan = () => {
      if (!isPanning) return;
      isPanning = false;
      stageEl.classList.remove('is-panning');
    };
    stageEl.addEventListener('pointerup', endPan);
    stageEl.addEventListener('pointercancel', endPan);
  }

  if (toggleBoxes && svgEl) {
    toggleBoxes.addEventListener('change', () => {
      svgEl.classList.toggle('is-hidden', !toggleBoxes.checked);
    });
  }

  if (toggleHeatmap) toggleHeatmap.addEventListener('change', syncHeatmapVisibility);
  if (opacitySlider) opacitySlider.addEventListener('input', updateHeatmapOpacity);

  if (modesWrap) {
    modesWrap.addEventListener('click', (e) => {
      const btn = e.target.closest('.rx-viewer-mode-btn');
      if (btn) setMode(btn.getAttribute('data-mode'));
    });
  }

  if (typeFilter) {
    typeFilter.addEventListener('change', (e) => {
      activeFilter = e.target.value;
      renderTable();
    });
  }

  if (backBtn) backBtn.addEventListener('click', clearSelection);
  if (methodBtn) methodBtn.addEventListener('click', () => toggleAccordion(methodBtn, methodPanel));
  if (techBtn) techBtn.addEventListener('click', () => toggleAccordion(techBtn, techPanel));

  document.addEventListener('keydown', (e) => {
    const lesionsPanel = document.getElementById('rxPanelLesions');
    if (e.key === 'Escape' && lesionsPanel && !lesionsPanel.hidden && selectedId != null) {
      const modal = document.getElementById('rxModelInfoModal');
      if (modal && modal.classList.contains('is-open')) return;
      clearSelection();
    }
  });

  window.addEventListener('resize', () => {
    fitMediaFrame();
  });

  window.LesionCandidatesPanel = {
    load,
    fitMediaFrame,
    selectCandidate,
    clearSelection,
    getSelectedId: () => selectedId
  };

})(window);
