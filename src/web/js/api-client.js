/**
 * RetinaXAI — Shared API Client
 * Centralized interface for Flask backend endpoints.
 * Preserves exact existing API response contracts.
 */

(function (window) {
  'use strict';

  let activeAbortController = null;

  const ApiClient = {
    /**
     * Get system readiness and model device info.
     */
    async getStatus() {
      try {
        const res = await fetch('/api/status');
        if (!res.ok) throw new Error(`HTTP Error ${res.status}`);
        return await res.json();
      } catch (err) {
        console.warn('[ApiClient] Failed to fetch system status:', err);
        return { status: 'offline', model: 'MultiTaskEfficientNet-B3', device: 'Unknown' };
      }
    },

    /**
     * Get curated IDRiD test samples with ground truth annotations.
     */
    async getSamples() {
      try {
        const res = await fetch('/api/samples');
        if (!res.ok) throw new Error(`HTTP Error ${res.status}`);
        const data = await res.json();
        return data.samples || [];
      } catch (err) {
        console.warn('[ApiClient] Failed to fetch sample cases:', err);
        return [];
      }
    },

    /**
     * Generate URL for sample image file.
     */
    getSampleImageUrl(filename) {
      return `/api/sample-image/${encodeURIComponent(filename)}`;
    },

    /**
     * Read newline-delimited JSON progress stream if returned by backend,
     * otherwise parse standard JSON response cleanly.
     */
    async _readAnalyzeResponse(res, onStage) {
      const contentType = (res.headers.get('content-type') || '').toLowerCase();
      if (!contentType.includes('application/x-ndjson') || !res.body) {
        return await res.json();
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let finalResult = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line) continue;
          const event = JSON.parse(line);
          if (event.type === 'stage' && typeof onStage === 'function') {
            onStage(event.stage, event.status);
          } else if (event.type === 'error') {
            throw new Error(event.error || 'Analysis failed on server.');
          } else if (event.type === 'result') {
            finalResult = event.data;
          }
        }
      }

      if (buffer.trim()) {
        const event = JSON.parse(buffer.trim());
        if (event.type === 'stage' && typeof onStage === 'function') {
          onStage(event.stage, event.status);
        } else if (event.type === 'error') {
          throw new Error(event.error || 'Analysis failed on server.');
        } else if (event.type === 'result') {
          finalResult = event.data;
        }
      }

      if (!finalResult) {
        throw new Error('Analysis ended without returning results.');
      }
      return finalResult;
    },

    /**
     * Analyze uploaded file via multipart/form-data.
     * Optionally streams real backend stage updates when options.onStage is provided.
     */
    async analyzeFile(file, triagePolicy = 'screening', options = {}) {
      if (activeAbortController) {
        activeAbortController.abort();
      }
      activeAbortController = new AbortController();

      const formData = new FormData();
      formData.append('file', file);
      formData.append('triage_policy', triagePolicy);

      const headers = typeof options.onStage === 'function' ? { 'X-RetinaXAI-Stream': '1' } : {};

      const res = await fetch('/api/analyze', {
        method: 'POST',
        headers,
        body: formData,
        signal: activeAbortController.signal
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.error || `Analysis request failed with status ${res.status}`);
      }

      return await this._readAnalyzeResponse(res, options.onStage);
    },

    /**
     * Analyze a curated sample file by filename via JSON payload.
     * Optionally streams real backend stage updates when options.onStage is provided.
     */
    async analyzeSample(sampleFilename, triagePolicy = 'screening', options = {}) {
      if (activeAbortController) {
        activeAbortController.abort();
      }
      activeAbortController = new AbortController();

      const headers = { 'Content-Type': 'application/json' };
      if (typeof options.onStage === 'function') {
        headers['X-RetinaXAI-Stream'] = '1';
      }

      const res = await fetch('/api/analyze', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          sample_file: sampleFilename,
          triage_policy: triagePolicy
        }),
        signal: activeAbortController.signal
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.error || `Sample analysis failed with status ${res.status}`);
      }

      return await this._readAnalyzeResponse(res, options.onStage);
    },

    /**
     * Cancel any active in-flight request.
     */
    cancelActiveRequest() {
      if (activeAbortController) {
        activeAbortController.abort();
        activeAbortController = null;
      }
    }
  };

  window.ApiClient = ApiClient;

})(window);
