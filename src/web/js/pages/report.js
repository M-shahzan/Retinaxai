/**
 * RetinaXAI — Clinical Report Page Controller
 * Populates the standalone 8-section research report directly from the shared
 * AnalysisState without triggering inference. Exports sanitized JSON omitting
 * internal session identifiers and raw base64 image payloads.
 */

(function (window) {
  'use strict';

  const DR_STAGE_DESC = {
    0: 'No Diabetic Retinopathy',
    1: 'Mild Non-Proliferative DR',
    2: 'Moderate Non-Proliferative DR',
    3: 'Severe Non-Proliferative DR',
    4: 'Proliferative DR'
  };

  // DOM References
  const caseIdBadge = document.getElementById('rxCaseIdBadge');
  const reportEmpty = document.getElementById('rxReportEmpty');
  const reportSheet = document.getElementById('rxReportSheet');
  const exportJsonBtn = document.getElementById('rxExportJsonBtn');
  const printBtn = document.getElementById('rxPrintBtn');
  const newAnalysisBtn = document.getElementById('rxNewAnalysisBtn');

  const modelVersionEl = document.getElementById('rxRepModelVersion');
  const reportTimestamp = document.getElementById('rxReportTimestamp');
  const footerTimestamp = document.getElementById('rxRepFooterTimestamp');

  const repCaseId = document.getElementById('rxRepCaseId');
  const repResolution = document.getElementById('rxRepResolution');
  const repFormat = document.getElementById('rxRepFormat');
  const repValidation = document.getElementById('rxRepValidation');
  const repPolicy = document.getElementById('rxRepPolicy');
  const repThresholds = document.getElementById('rxRepThresholds');
  const repAnalysisTime = document.getElementById('rxRepAnalysisTime');

  const sumDr = document.getElementById('rxRepSumDr');
  const sumDrProb = document.getElementById('rxRepSumDrProb');
  const sumDmeScore = document.getElementById('rxRepSumDmeScore');
  const sumDmeLabel = document.getElementById('rxRepSumDmeLabel');
  const sumPriority = document.getElementById('rxRepSumPriority');
  const sumRiskTier = document.getElementById('rxRepSumRiskTier');
  const sumCandidates = document.getElementById('rxRepSumCandidates');

  const repDrTable = document.getElementById('rxRepDrTable');
  const repDmeScore = document.getElementById('rxRepDmeScore');
  const repDmeStatus = document.getElementById('rxRepDmeStatus');
  const repDmeThreshold = document.getElementById('rxRepDmeThreshold');

  const repInterpText = document.getElementById('rxRepInterpText');
  const repUncertaintyText = document.getElementById('rxRepUncertaintyText');
  const repPriorityText = document.getElementById('rxRepPriorityText');
  const repRecommendations = document.getElementById('rxRepRecommendations');

  const repImgOrig = document.getElementById('rxRepImgOrig');
  const repImgDrCam = document.getElementById('rxRepImgDrCam');
  const repImgDmeCam = document.getElementById('rxRepImgDmeCam');
  const repDrCamSub = document.getElementById('rxRepDrCamSub');

  const lesionBase = document.getElementById('rxRepLesionBase');
  const lesionHm = document.getElementById('rxRepLesionHm');
  const lesionSvg = document.getElementById('rxRepLesionSvg');
  const repLesionCount = document.getElementById('rxRepLesionCount');
  const repLesionArea = document.getElementById('rxRepLesionArea');
  const repLesionOtsu = document.getElementById('rxRepLesionOtsu');
  const repCandidatesTable = document.getElementById('rxRepCandidatesTable');

  const repAuditAnalysisId = document.getElementById('rxRepAuditAnalysisId');

  // Model Info Modal
  const modelInfoBtn = document.getElementById('rxModelInfoBtn');
  const modelInfoModal = document.getElementById('rxModelInfoModal');
  const modelInfoClose = document.getElementById('rxModelInfoClose');
  const modalModel = document.getElementById('rxModalModel');
  const modalDevice = document.getElementById('rxModalDevice');
  const modalCheckpoint = document.getElementById('rxModalCheckpoint');

  let activeReportState = null;
  let platformVersion = null;
  let lastModalTrigger = null;

  // --------------------------------------------------------------------------
  // Helpers (strictly faithful to backend implementation in src/server.py)
  // --------------------------------------------------------------------------
  function getPolicyDetails(policyKey) {
    // Matches src/server.py lines 330-335 exact branching
    if (policyKey === 'screening') {
      return {
        label: 'Standard Screening (screening)',
        drThreshold: 0.30,
        dmeThreshold: 0.35
      };
    }
    if (policyKey === 'balanced') {
      return {
        label: 'Balanced (balanced)',
        drThreshold: 0.45,
        dmeThreshold: 0.45
      };
    }
    return {
      label: policyKey ? `High Specificity branch (${policyKey})` : 'Default (else branch)',
      drThreshold: 0.60,
      dmeThreshold: 0.60
    };
  }

  function detectFormat(meta, originalSrc) {
    if (meta && meta.source_format) return String(meta.source_format).toUpperCase();
    if (typeof originalSrc === 'string') {
      const m = originalSrc.match(/^data:image\/([a-z0-9+.-]+);base64,/i);
      if (m) {
        const raw = m[1].toUpperCase();
        return raw === 'JPG' ? 'JPEG' : raw;
      }
    }
    return 'Unavailable';
  }

  function parseResolution(meta) {
    if (meta && typeof meta.resolution === 'string') {
      const m = meta.resolution.match(/(\d+)\s*[x×]\s*(\d+)/i);
      if (m) return { w: Number(m[1]), h: Number(m[2]), text: `${m[1]} × ${m[2]} px` };
    }
    return { w: 0, h: 0, text: 'Unavailable' };
  }

  function parseBBox(c) {
    if (Array.isArray(c.bounding_box) && c.bounding_box.length === 4) {
      const [x, y, w, h] = c.bounding_box.map(Number);
      if ([x, y, w, h].every(Number.isFinite) && w > 0 && h > 0) return { x, y, w, h };
    }
    return null;
  }

  function buildUncertaintyNote(drDistribution, drGrade) {
    if (!Array.isArray(drDistribution) || drDistribution.length < 2) return '';
    const sorted = [...drDistribution].sort((a, b) => Number(b.probability) - Number(a.probability));
    const top = sorted[0];
    const runnerUp = sorted[1];
    const topProb = Number(top.probability);
    const gap = topProb - Number(runnerUp.probability);

    if (topProb < 55 || gap < 15) {
      return `Model uncertainty note: The predicted class (Grade ${drGrade}, ${topProb.toFixed(2)}%) shows a modest margin over Grade ${runnerUp.grade} (${Number(runnerUp.probability).toFixed(2)}%). Clinical review is especially important for borderline model outputs.`;
    }
    return `Model uncertainty note: The top predicted class leads the second highest grade (Grade ${runnerUp.grade}, ${Number(runnerUp.probability).toFixed(2)}%) by ${gap.toFixed(1)} percentage points. Softmax outputs remain uncalibrated model probabilities.`;
  }

  /**
   * Builds non-prescriptive interpretation & specialist evaluation guidance
   * strictly aligned with actual model outputs (DR grade, DME risk, triage tier)
   * without claiming confirmed retinal lesions or prescribing medications/lasers/targets.
   */
  function buildSafeInterpretation(diag, isDmeDetected, dmeProbPct) {
    const drGrade = Number(diag.dr_grade ?? 0);
    const drLabel = diag.dr_label || DR_STAGE_DESC[drGrade] || `Grade ${drGrade}`;
    const drProbPct = Number(diag.dr_confidence ?? 0);

    const drNote = `The model assigns its highest probability to Grade ${drGrade} (${drLabel}, model probability ${drProbPct.toFixed(2)}%). This represents an automated grading estimate and does not independently confirm microaneurysms, hemorrhages, hard exudates, or neovascularization.`;

    const dmeNote = isDmeDetected
      ? `The DME risk head outputs a score of ${dmeProbPct.toFixed(2)}% (DME Risk Detected under the applied threshold), indicating elevated fundus-based risk that warrants specialist evaluation; it does not confirm retinal fluid or macular thickening without clinical imaging.`
      : `The DME risk head outputs a score of ${dmeProbPct.toFixed(2)}% (No DME Risk Detected under the applied threshold). A negative risk score does not definitively exclude macular pathology on clinical examination or OCT.`;

    return `${drNote} ${dmeNote}`;
  }

  function buildSafeRecommendations(triage, isDmeDetected, drGrade) {
    const risk = String(triage.risk_level || 'Low').toLowerCase();
    const items = [];

    if (risk === 'high') {
      items.push('Consider prompt referral to a qualified ophthalmologist or retinal specialist for comprehensive dilated fundus examination.');
      if (isDmeDetected) {
        items.push('Discuss whether Optical Coherence Tomography (OCT) imaging is appropriate to evaluate macular structure.');
      }
      if (drGrade >= 3) {
        items.push('Request specialist clinical staging to verify retinopathy severity and determine appropriate monitoring intervals.');
      }
    } else if (risk === 'medium') {
      items.push('Arrange a follow-up dilated retinal examination with a qualified eye-care professional within the suggested screening timeframe.');
      items.push('Advise prompt clinical evaluation if any new visual symptoms or central vision changes occur.');
    } else {
      items.push('Continue routine periodic retinal screening as advised by a qualified eye-care professional.');
      items.push('Seek earlier evaluation if visual symptoms develop between scheduled examinations.');
    }

    items.push('All clinical management, diagnostic confirmation, and treatment decisions must be determined exclusively by the evaluating clinician.');
    return items;
  }

  function getActivationTier(c) {
    const v = Number(c.max_activation);
    const pct = Number.isFinite(v) ? v * 100 : null;
    if (pct != null && pct >= 70) {
      return { key: 'high', label: 'High', stroke: '#EF4444', badge: '#DC2626', fill: 'rgba(239, 68, 68, 0.08)' };
    }
    if (pct != null && pct >= 48) {
      return { key: 'mod', label: 'Moderate', stroke: '#F59E0B', badge: '#D97706', fill: 'rgba(245, 158, 11, 0.08)' };
    }
    return { key: 'low', label: 'Low', stroke: '#22C55E', badge: '#16A34A', fill: 'rgba(34, 197, 94, 0.08)' };
  }

  // --------------------------------------------------------------------------
  // Static SVG Bounding-Box Renderer (Vector Crisp for PDF)
  // --------------------------------------------------------------------------
  function renderCandidateSvg(candidates, imgW, imgH) {
    if (!lesionSvg) return;
    lesionSvg.innerHTML = '';
    if (!imgW || !imgH || !Array.isArray(candidates) || candidates.length === 0) return;

    lesionSvg.setAttribute('viewBox', `0 0 ${imgW} ${imgH}`);
    const fontPx = Math.max(18, Math.round(Math.min(imgW, imgH) * 0.032));
    const padX = fontPx * 0.5;
    const tagH = fontPx * 1.42;
    const ns = 'http://www.w3.org/2000/svg';

    candidates.forEach((c, idx) => {
      const bbox = parseBBox(c);
      if (!bbox) return;
      const id = c.lesion_id != null ? Number(c.lesion_id) : idx + 1;
      const tier = getActivationTier(c);

      const rect = document.createElementNS(ns, 'rect');
      rect.setAttribute('x', bbox.x);
      rect.setAttribute('y', bbox.y);
      rect.setAttribute('width', bbox.w);
      rect.setAttribute('height', bbox.h);
      rect.setAttribute('rx', Math.max(4, fontPx * 0.2));
      rect.setAttribute('fill', tier.fill);
      rect.setAttribute('stroke', tier.stroke);
      rect.setAttribute('stroke-width', '2.5');
      rect.setAttribute('vector-effect', 'non-scaling-stroke');
      lesionSvg.appendChild(rect);

      const label = `#${id}`;
      const tagW = Math.max(fontPx * 2.0, label.length * fontPx * 0.72 + padX * 2);
      const tagX = Math.max(0, Math.min(imgW - tagW, bbox.x));
      const tagY = bbox.y - tagH * 0.92 >= 0 ? bbox.y - tagH * 0.92 : bbox.y + 4;

      const bg = document.createElementNS(ns, 'rect');
      bg.setAttribute('x', tagX);
      bg.setAttribute('y', tagY);
      bg.setAttribute('width', tagW);
      bg.setAttribute('height', tagH);
      bg.setAttribute('rx', fontPx * 0.3);
      bg.setAttribute('fill', tier.badge);
      lesionSvg.appendChild(bg);

      const text = document.createElementNS(ns, 'text');
      text.setAttribute('x', tagX + tagW / 2);
      text.setAttribute('y', tagY + tagH / 2);
      text.setAttribute('fill', '#FFFFFF');
      text.setAttribute('font-size', fontPx);
      text.setAttribute('font-family', 'ui-monospace, SFMono-Regular, Menlo, monospace');
      text.setAttribute('font-weight', '700');
      text.setAttribute('dominant-baseline', 'central');
      text.setAttribute('text-anchor', 'middle');
      text.textContent = label;
      lesionSvg.appendChild(text);
    });
  }

  // --------------------------------------------------------------------------
  // Load & Render Report
  // --------------------------------------------------------------------------
  async function loadReportData() {
    try {
      const state = await AnalysisState.get();
      if (!state || !state.diagnosis) {
        activeReportState = null;
        if (reportEmpty) reportEmpty.classList.add('is-visible');
        if (reportSheet) reportSheet.classList.remove('is-visible');
        if (caseIdBadge) caseIdBadge.textContent = 'Case: --';
        if (exportJsonBtn) exportJsonBtn.disabled = true;
        if (printBtn) printBtn.disabled = true;
        return;
      }

      activeReportState = state;
      if (reportEmpty) reportEmpty.classList.remove('is-visible');
      if (reportSheet) reportSheet.classList.add('is-visible');
      if (exportJsonBtn) exportJsonBtn.disabled = false;
      if (printBtn) printBtn.disabled = false;

      const caseId = state.case_id || 'Uploaded_Scan';
      if (caseIdBadge) caseIdBadge.textContent = `Case: ${caseId}`;

      // Dates
      const analysisDate = new Date(state.createdAt || Date.now());
      const analysisDateText = `${analysisDate.toLocaleDateString()} ${analysisDate.toLocaleTimeString()}`;
      const generatedNow = new Date();
      const generatedText = `${generatedNow.toLocaleDateString()} ${generatedNow.toLocaleTimeString()}`;
      if (reportTimestamp) reportTimestamp.textContent = `Generated: ${generatedText}`;
      if (footerTimestamp) footerTimestamp.textContent = `Generated: ${generatedText}`;
      if (modelVersionEl) {
        modelVersionEl.textContent = platformVersion ? `Platform Version: ${platformVersion}` : 'Checkpoint: best_model.pth';
      }

      // 01 — Examination Metadata
      const meta = state.image_metadata || {};
      const imgs = state.images || {};
      const res = parseResolution(meta);
      const formatText = detectFormat(meta, imgs.original);
      const triage = state.triage || {};
      const policy = getPolicyDetails(triage.policy);
      const isValid = meta.is_valid_fundus !== false;

      if (repCaseId) repCaseId.textContent = caseId;
      if (repResolution) repResolution.textContent = res.text;
      if (repFormat) repFormat.textContent = formatText;
      if (repValidation) {
        repValidation.textContent = isValid ? 'Valid fundus image' : 'Validation failed';
        repValidation.className = `rx-rep-meta-val ${isValid ? 'rx-rep-meta-val--valid' : 'rx-rep-meta-val--invalid'}`;
      }
      if (repPolicy) repPolicy.textContent = policy.label;
      if (repThresholds) repThresholds.textContent = `DR ≥ ${policy.drThreshold.toFixed(2)} · DME ≥ ${policy.dmeThreshold.toFixed(2)}`;
      if (repAnalysisTime) repAnalysisTime.textContent = analysisDateText;

      // 02 — Analysis Summary & 03 — Detailed Model Predictions
      const diag = state.diagnosis || {};
      const drGrade = Number(diag.dr_grade ?? 0);
      const drLabel = diag.dr_label || DR_STAGE_DESC[drGrade] || `Grade ${drGrade}`;
      const drProb = Number(diag.dr_confidence ?? 0);
      const dmeProb = Number(diag.dme_probability ?? 0);
      const isDmeDetected = Number(diag.dme_status) === 1;
      const dmeText = isDmeDetected ? 'DME Risk Detected' : 'No DME Risk Detected';

      const loc = state.lesion_localization || {};
      const candidates = Array.isArray(loc.candidates) ? loc.candidates : [];
      const candCount = Number.isFinite(Number(loc.num_lesions)) ? Number(loc.num_lesions) : candidates.length;

      if (sumDr) sumDr.textContent = `Grade ${drGrade} — ${drLabel}`;
      if (sumDrProb) sumDrProb.textContent = `Predicted class probability: ${drProb.toFixed(2)}%`;
      if (sumDmeScore) {
        sumDmeScore.textContent = `${dmeProb.toFixed(2)}%`;
        sumDmeScore.className = `rx-rep-sum-val${isDmeDetected ? ' rx-rep-sum-val--coral' : ''}`;
      }
      if (sumDmeLabel) sumDmeLabel.textContent = dmeText;
      if (sumPriority) sumPriority.textContent = triage.urgency || 'Routine follow-up';
      if (sumRiskTier) sumRiskTier.textContent = `${triage.risk_level || 'Low'} Risk`;
      if (sumCandidates) sumCandidates.textContent = `${candCount} region${candCount === 1 ? '' : 's'}`;

      // 5-Class DR Table
      if (repDrTable) {
        if (Array.isArray(diag.dr_distribution) && diag.dr_distribution.length > 0) {
          repDrTable.innerHTML = diag.dr_distribution.map((dist) => {
            const g = Number(dist.grade);
            const p = Number(dist.probability ?? 0);
            const isPred = g === drGrade;
            return `
              <tr class="${isPred ? 'is-predicted' : ''}">
                <td class="rx-rep-td-mono">Grade ${g}</td>
                <td>${DR_STAGE_DESC[g] || dist.label || `Grade ${g}`}${isPred ? ' (Predicted)' : ''}</td>
                <td class="rx-rep-td-num">${Number.isFinite(p) ? `${p.toFixed(2)}%` : '—'}</td>
              </tr>`;
          }).join('');
        } else {
          repDrTable.innerHTML = '<tr><td colspan="3" style="color:#647082;">Probability distribution unavailable.</td></tr>';
        }
      }

      // DME Block
      if (repDmeScore) repDmeScore.textContent = `${dmeProb.toFixed(2)}%`;
      if (repDmeStatus) {
        repDmeStatus.textContent = dmeText;
        repDmeStatus.className = `rx-rep-dme-status ${isDmeDetected ? 'rx-rep-dme-status--pos' : 'rx-rep-dme-status--neg'}`;
      }
      if (repDmeThreshold) repDmeThreshold.textContent = `Applied threshold: ${policy.dmeThreshold.toFixed(2)} (${(policy.dmeThreshold * 100).toFixed(0)}%)`;

      // 04 — Clinical Interpretation & Recommendations (sanitized, non-prescriptive)
      if (repInterpText) repInterpText.textContent = buildSafeInterpretation(diag, isDmeDetected, dmeProb);
      if (repUncertaintyText) repUncertaintyText.textContent = buildUncertaintyNote(diag.dr_distribution, drGrade);

      const riskLower = String(triage.risk_level || 'Low').toLowerCase();
      if (repPriorityText) {
        repPriorityText.textContent = `${triage.risk_level || 'Low'} Risk · ${triage.urgency || 'Routine follow-up'}`;
        repPriorityText.className = `rx-rep-priority-val rx-rep-priority-val--${riskLower === 'high' ? 'high' : riskLower === 'medium' ? 'medium' : 'low'}`;
      }

      if (repRecommendations) {
        const recs = buildSafeRecommendations(triage, isDmeDetected, drGrade);
        repRecommendations.innerHTML = recs.map((r) => `<li>${r}</li>`).join('');
      }

      // 05 — Visual Explainability (3 equal static figures)
      if (repImgOrig) repImgOrig.src = imgs.original || '';
      if (repImgDrCam) repImgDrCam.src = imgs.dr_gradcam || imgs.original || '';
      if (repImgDmeCam) repImgDmeCam.src = imgs.dme_gradcam || imgs.original || '';
      if (repDrCamSub) repDrCamSub.textContent = `Grad-CAM · Target Grade ${drGrade}`;

      // 06 — Lesion Candidate Analysis (SVG boxes + register)
      const computedArea = candidates.reduce((acc, c) => acc + (Number.isFinite(Number(c.area)) ? Math.round(Number(c.area)) : 0), 0);
      const totalArea = Number.isFinite(Number(loc.total_area_px)) && Number(loc.total_area_px) >= 0
        ? Math.round(Number(loc.total_area_px))
        : computedArea;
      const otsuText = Number.isFinite(Number(loc.otsu_cutoff)) ? Number(loc.otsu_cutoff).toFixed(4) : '—';

      if (repLesionCount) repLesionCount.textContent = String(candCount);
      if (repLesionArea) repLesionArea.textContent = totalArea.toLocaleString();
      if (repLesionOtsu) repLesionOtsu.textContent = otsuText;

      if (lesionBase) {
        if (imgs.original && candidates.length > 0) {
          lesionBase.src = imgs.original;
          if (lesionHm) {
            lesionHm.src = imgs.fused_cam_heatmap || '';
            lesionHm.style.display = imgs.fused_cam_heatmap ? 'block' : 'none';
          }
          renderCandidateSvg(candidates, res.w, res.h);
          lesionBase.onload = () => {
            if (!res.w || !res.h) {
              renderCandidateSvg(candidates, lesionBase.naturalWidth, lesionBase.naturalHeight);
            }
          };
        } else {
          lesionBase.src = imgs.lesion_detections || imgs.original || '';
          if (lesionHm) lesionHm.style.display = 'none';
          if (lesionSvg) lesionSvg.innerHTML = '';
        }
      }

      if (repCandidatesTable) {
        if (candidates.length === 0) {
          repCandidatesTable.innerHTML = '<tr><td colspan="4" style="color:#647082;">No activation-derived candidate regions exceeded the extraction threshold.</td></tr>';
        } else {
          repCandidatesTable.innerHTML = candidates.map((c, idx) => {
            const id = c.lesion_id != null ? Number(c.lesion_id) : idx + 1;
            const area = Number.isFinite(Number(c.area)) ? Math.round(Number(c.area)).toLocaleString() : '—';
            const peak = Number.isFinite(Number(c.max_activation)) ? `${(Number(c.max_activation) * 100).toFixed(1)}%` : '—';
            const est = c.name ? String(c.name) : 'Activation Region';
            const tier = getActivationTier(c);
            return `
              <tr>
                <td class="rx-rep-td-mono"><span style="display:inline-flex;align-items:center;gap:0.35rem;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${tier.stroke};flex-shrink:0;"></span>#${id}</span></td>
                <td class="rx-rep-td-num">${area}</td>
                <td class="rx-rep-td-num" style="color:${tier.badge};font-weight:700;">${peak}</td>
                <td>${est}</td>
              </tr>`;
          }).join('');
        }
      }

      // Report Document Footer (NO sessionId!)
      if (repAuditAnalysisId) repAuditAnalysisId.textContent = state.analysisId || 'N/A';

    } catch (err) {
      console.error('[Report] Error loading report state:', err);
      if (reportEmpty) reportEmpty.classList.add('is-visible');
      if (reportSheet) reportSheet.classList.remove('is-visible');
    }
  }

  // --------------------------------------------------------------------------
  // Export JSON (omits sessionId & base64 images)
  // --------------------------------------------------------------------------
  function handleExportJson() {
    if (!activeReportState) return;
    const state = activeReportState;
    const meta = state.image_metadata || {};
    const diag = state.diagnosis || {};
    const triage = state.triage || {};
    const loc = state.lesion_localization || {};
    const res = parseResolution(meta);
    const policy = getPolicyDetails(triage.policy);
    const isDmeDetected = Number(diag.dme_status) === 1;

    const exportData = {
      exportVersion: platformVersion || '2.4.0',
      exportedAt: new Date().toISOString(),
      analysisId: state.analysisId || null,
      case_id: state.case_id || null,
      examination_metadata: {
        resolution: res.text,
        file_format: detectFormat(meta, state.images && state.images.original),
        is_valid_fundus: meta.is_valid_fundus !== false,
        screening_policy: policy.label,
        applied_thresholds: {
          dr_referral_threshold: policy.drThreshold,
          dme_risk_threshold: policy.dmeThreshold
        },
        analysis_timestamp: state.createdAt ? new Date(state.createdAt).toISOString() : null
      },
      diagnosis: {
        dr_grade: diag.dr_grade,
        dr_label: diag.dr_label,
        dr_predicted_probability_pct: diag.dr_confidence,
        dr_distribution: diag.dr_distribution,
        dme_risk_detected: isDmeDetected,
        dme_classification: isDmeDetected ? 'DME Risk Detected' : 'No DME Risk Detected',
        dme_risk_score_pct: diag.dme_probability,
        referral_risk_pct: diag.referral_risk
      },
      clinical_guidance: {
        risk_level: triage.risk_level || null,
        suggested_screening_priority: triage.urgency || null,
        interpretation: buildSafeInterpretation(diag, isDmeDetected, Number(diag.dme_probability ?? 0)),
        uncertainty_note: buildUncertaintyNote(diag.dr_distribution, Number(diag.dr_grade ?? 0)),
        recommendations: buildSafeRecommendations(triage, isDmeDetected, Number(diag.dr_grade ?? 0))
      },
      lesion_localization: {
        num_candidates: loc.num_lesions ?? 0,
        otsu_cutoff: loc.otsu_cutoff ?? null,
        total_area_px: loc.total_area_px ?? 0,
        extraction_methodology: {
          attention_source: 'multi-scale DR Grad-CAM++',
          layer_weights: [0.20, 0.30, 0.50],
          tissue_mask_erosion_pct: 3.5,
          min_threshold_floor: 0.25,
          min_area_px: 20,
          max_area_ratio: 0.15,
          morphological_labels_verified: false
        },
        candidates: Array.isArray(loc.candidates) ? loc.candidates : []
      },
      model_specifications: {
        architecture: 'MultiTaskEfficientNet-B3',
        checkpoint: 'best_model.pth (Epoch 9/10)',
        input_resolution: '224 x 224',
        preprocessing: 'Ben Graham illumination normalization + CLAHE visualization',
        attribution_method: 'Grad-CAM (backbone.conv_head)',
        dataset_source: 'IDRiD-derived grading mirror (1,239 train / 309 test files)',
        recorded_309_image_metrics: {
          dr_accuracy: 0.524272,
          dr_qwk: 0.645201,
          dme_accuracy: 0.857605,
          dme_f1: 0.870588,
          dme_precision: 0.891566,
          dme_recall: 0.850575,
          dme_auc: 0.924393
        },
        original_size_only_metrics: null
      },
      disclaimer: 'Experimental AI-generated research report only. Not clinically validated or cleared for diagnosis. All clinical decisions require qualified clinician verification.'
    };

    const blob = new Blob([JSON.stringify(exportData, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `RetinaXAI_Report_${state.case_id || 'Analysis'}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  // --------------------------------------------------------------------------
  // Model Information Modal & Header Actions
  // --------------------------------------------------------------------------
  function openModelModal(trigger) {
    if (!modelInfoModal) return;
    lastModalTrigger = trigger || document.activeElement;
    modelInfoModal.classList.add('is-open');
    modelInfoModal.setAttribute('aria-hidden', 'false');
    if (modelInfoClose) modelInfoClose.focus();
  }

  function closeModelModal() {
    if (!modelInfoModal) return;
    modelInfoModal.classList.remove('is-open');
    modelInfoModal.setAttribute('aria-hidden', 'true');
    if (lastModalTrigger && typeof lastModalTrigger.focus === 'function') lastModalTrigger.focus();
  }

  async function initStatus() {
    try {
      const status = await ApiClient.getStatus();
      if (status && status.status === 'online') {
        platformVersion = status.version || null;
        if (modelVersionEl && activeReportState && platformVersion) {
          modelVersionEl.textContent = `Platform Version: ${platformVersion}`;
        }
        if (modalModel) modalModel.textContent = status.model || 'MultiTaskEfficientNet-B3';
        if (modalDevice) modalDevice.textContent = status.device || 'CPU';
        if (modalCheckpoint) modalCheckpoint.textContent = status.checkpoint_loaded ? 'Loaded' : 'Not loaded';
      }
    } catch (_) {
      if (modalDevice) modalDevice.textContent = 'Unavailable';
      if (modalCheckpoint) modalCheckpoint.textContent = 'Unavailable';
    }
  }

  // Event Wiring
  if (exportJsonBtn) exportJsonBtn.addEventListener('click', handleExportJson);
  if (printBtn) printBtn.addEventListener('click', () => window.print());
  if (newAnalysisBtn) {
    newAnalysisBtn.addEventListener('click', async () => {
      await AnalysisState.clear();
      window.location.href = '/workspace';
    });
  }
  if (modelInfoBtn) modelInfoBtn.addEventListener('click', () => openModelModal(modelInfoBtn));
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

  window.addEventListener('rx:analysis-updated', loadReportData);
  window.addEventListener('rx:analysis-cleared', loadReportData);

  document.addEventListener('DOMContentLoaded', () => {
    initStatus();
    loadReportData();
  });

})(window);
