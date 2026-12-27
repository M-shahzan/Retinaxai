/**
 * RetinaXAI — Analysis State Manager
 * 
 * Provides robust, session-scoped shared state management across all pages.
 * - Tab-scoped session isolation with window.name and BroadcastChannel collision detection.
 * - Diagnostic metadata, triage, and parameters stored in sessionStorage.
 * - Base64 visualization images stored in IndexedDB (keyed by analysisId + sessionId).
 * - Global cleanup ONLY removes strictly expired records (2-hour TTL).
 * - Resetting an analysis removes only records belonging to the relevant session and analysis.
 * - Opening another browser tab does not invalidate an existing tab's analysis.
 * - Foreign session records cannot be restored or accessed through normal application state.
 * - Duplicated tabs and tabs opened through an opener are assigned independent session IDs.
 * - Discards out-of-order or late-arriving inference responses after reset.
 */

(function (window) {
  'use strict';

  const DB_NAME = 'RetinaXAI_AnalysisDB';
  const DB_VERSION = 1;
  const STORE_NAME = 'analysis_cache';
  const SESSION_TTL_MS = 2 * 60 * 60 * 1000; // 2 hours expiration

  // In-memory runtime instance ID (unique to this page load / JS execution context)
  const RUNTIME_INSTANCE_ID = `inst_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;

  // Generate unique ID helper
  function generateId(prefix = 'rx') {
    return `${prefix}_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
  }

  // Cross-tab presence channel for collision detection
  let presenceChannel = null;
  try {
    if (typeof window.BroadcastChannel !== 'undefined') {
      presenceChannel = new BroadcastChannel('rx_tab_presence');
    }
  } catch (_) {}

  /**
   * Tab & Session Identity Management
   * Handles sessionStorage copying on tab duplication or window.open opener.
   */
  function initTabAndSession() {
    let tabId = window.name;
    const storedTabId = sessionStorage.getItem('rx_tab_id');
    const storedSessionId = sessionStorage.getItem('rx_session_id');

    // Case 1: Fresh tab, opener tab, or tab without valid rx_tab identifier
    if (!tabId || !tabId.startsWith('rx_tab_') || tabId !== storedTabId) {
      // Assign fresh unique tab ID
      tabId = `rx_tab_${generateId('tab')}`;
      window.name = tabId;
      sessionStorage.setItem('rx_tab_id', tabId);

      // If sessionStorage was copied from another tab (duplicate or opener):
      // Assign a fresh independent session ID and clear copied analysis pointers
      const freshSessionId = generateId('sess');
      sessionStorage.setItem('rx_session_id', freshSessionId);

      if (storedSessionId && storedSessionId !== freshSessionId) {
        sessionStorage.removeItem('rx_active_analysis_id');
        sessionStorage.removeItem('rx_analysis_metadata');
        sessionStorage.removeItem('rx_fallback_original');
      }
    }

    // Set up presence listener to detect any duplicated tab where window.name was also cloned
    if (presenceChannel) {
      presenceChannel.onmessage = (e) => {
        if (!e.data) return;
        // If another tab pings with my tabId/sessionId and a different runtime instance:
        if (e.data.type === 'ping' && e.data.tabId === tabId && e.data.instanceId !== RUNTIME_INSTANCE_ID) {
          // Announce that I was already using this tabId
          presenceChannel.postMessage({
            type: 'pong_collision',
            tabId: tabId,
            claimedBy: RUNTIME_INSTANCE_ID
          });
        } else if (e.data.type === 'pong_collision' && e.data.tabId === tabId && e.data.claimedBy !== RUNTIME_INSTANCE_ID) {
          // Collision confirmed: re-initialize this tab with fresh IDs
          const newTabId = `rx_tab_${generateId('tab')}`;
          window.name = newTabId;
          sessionStorage.setItem('rx_tab_id', newTabId);
          sessionStorage.setItem('rx_session_id', generateId('sess'));
          sessionStorage.removeItem('rx_active_analysis_id');
          sessionStorage.removeItem('rx_analysis_metadata');
          sessionStorage.removeItem('rx_fallback_original');
        }
      };

      // Broadcast startup ping
      try {
        presenceChannel.postMessage({
          type: 'ping',
          tabId: tabId,
          sessionId: sessionStorage.getItem('rx_session_id'),
          instanceId: RUNTIME_INSTANCE_ID
        });
      } catch (_) {}
    }

    return sessionStorage.getItem('rx_session_id');
  }

  // Retrieve current active session ID
  function getSessionId() {
    let sid = sessionStorage.getItem('rx_session_id');
    if (!sid) {
      sid = initTabAndSession();
    }
    return sid;
  }

  // Open IndexedDB instance
  function openDB() {
    return new Promise((resolve, reject) => {
      if (!window.indexedDB) {
        reject(new Error('IndexedDB is not supported in this browser.'));
        return;
      }
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          const store = db.createObjectStore(STORE_NAME, { keyPath: 'id' });
          store.createIndex('sessionId', 'sessionId', { unique: false });
          store.createIndex('expiresAt', 'expiresAt', { unique: false });
        }
      };
      req.onsuccess = (e) => resolve(e.target.result);
      req.onerror = (e) => reject(e.target.error);
    });
  }

  /**
   * Purge strictly expired records.
   * CRITICAL: Never delete records belonging to active foreign sessions.
   * Only delete records where expiresAt < now.
   */
  async function cleanupStaleRecords() {
    try {
      const db = await openDB();
      const tx = db.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      const req = store.openCursor();
      const now = Date.now();

      req.onsuccess = (e) => {
        const cursor = e.target.result;
        if (cursor) {
          const record = cursor.value;
          // ONLY delete records that have an expiration timestamp and are strictly expired
          if (record && record.expiresAt && record.expiresAt < now) {
            cursor.delete();
          }
          cursor.continue();
        }
      };
    } catch (err) {
      console.warn('[AnalysisState] Storage cleanup warning:', err);
    }
  }

  // Active Request Token to prevent race conditions & discard superseded responses
  let activeRequestToken = 0;

  const AnalysisState = {
    // Generate new request token before invoking /api/analyze
    createRequestToken() {
      activeRequestToken = Date.now() + Math.random();
      return activeRequestToken;
    },

    // Check if a response token is still active (not cancelled or superseded)
    isRequestActive(token) {
      return token === activeRequestToken;
    },

    // Invalidate ongoing in-flight inference requests
    cancelActiveRequest() {
      activeRequestToken = 0;
    },

    // Get current session ID
    getSessionId() {
      return getSessionId();
    },

    /**
     * Save an analysis response into session-scoped storage.
     * @param {Object} data - Full response payload from /api/analyze
     * @param {number} [requestToken] - Optional token to verify request validity
     */
    async save(data, requestToken = null) {
      if (requestToken !== null && !this.isRequestActive(requestToken)) {
        console.warn('[AnalysisState] Discarded late-arriving analysis result for superseded request.');
        return null;
      }

      if (!data || typeof data !== 'object') {
        throw new Error('Invalid analysis data format.');
      }

      const sessionId = getSessionId();
      const analysisId = generateId('ana');
      const now = Date.now();
      const expiresAt = now + SESSION_TTL_MS;

      // Extract images to store in IndexedDB
      const images = data.images || {};
      const metadata = {
        analysisId: analysisId,
        sessionId: sessionId,
        createdAt: now,
        expiresAt: expiresAt,
        case_id: data.case_id || 'Unknown',
        image_metadata: data.image_metadata || null,
        ground_truth: data.ground_truth || null,
        diagnosis: data.diagnosis || null,
        triage: data.triage || null,
        lesion_localization: data.lesion_localization || null,
        hasImages: Boolean(images.original)
      };

      // 1. Save metadata to sessionStorage (synchronous)
      try {
        sessionStorage.setItem('rx_active_analysis_id', analysisId);
        sessionStorage.setItem('rx_analysis_metadata', JSON.stringify(metadata));
      } catch (err) {
        console.error('[AnalysisState] Failed to save metadata to sessionStorage:', err);
        throw err;
      }

      // 2. Save images to IndexedDB (asynchronous)
      try {
        const db = await openDB();
        const tx = db.transaction(STORE_NAME, 'readwrite');
        const store = tx.objectStore(STORE_NAME);

        await new Promise((resolve, reject) => {
          const req = store.put({
            id: analysisId,
            sessionId: sessionId,
            expiresAt: expiresAt,
            images: images
          });
          req.onsuccess = () => resolve();
          req.onerror = () => reject(req.error);
        });
      } catch (dbErr) {
        console.warn('[AnalysisState] IndexedDB image save failed, using fallback:', dbErr);
        // Fallback: save minimum essential image (original) in sessionStorage if feasible
        try {
          if (images.original && images.original.length < 2 * 1024 * 1024) {
            sessionStorage.setItem('rx_fallback_original', images.original);
          }
        } catch (_) {}
      }

      // Dispatch event to notify all listening components
      window.dispatchEvent(new CustomEvent('rx:analysis-updated', { detail: { analysisId } }));
      return analysisId;
    },

    /**
     * Retrieve active analysis.
     * Guarantees metadata and images belong to the exact same analysisId and current session.
     */
    async get() {
      const activeId = sessionStorage.getItem('rx_active_analysis_id');
      const metaRaw = sessionStorage.getItem('rx_analysis_metadata');
      const currentSessionId = getSessionId();

      if (!activeId || !metaRaw) {
        return null;
      }

      let metadata;
      try {
        metadata = JSON.parse(metaRaw);
      } catch (e) {
        console.error('[AnalysisState] Corrupted metadata JSON in sessionStorage. Clearing state.');
        this.clear();
        return null;
      }

      // Verify analysis ID match and session isolation
      if (!metadata || metadata.analysisId !== activeId || metadata.sessionId !== currentSessionId) {
        console.warn('[AnalysisState] Session mismatch or analysisId desynchronization. Clearing state.');
        this.clear();
        return null;
      }

      // Verify expiration (2-hour TTL)
      if (metadata.expiresAt && metadata.expiresAt < Date.now()) {
        console.warn('[AnalysisState] Analysis expired. Clearing state.');
        this.clear();
        return null;
      }

      // Retrieve images from IndexedDB
      let images = {};
      try {
        const db = await openDB();
        const tx = db.transaction(STORE_NAME, 'readonly');
        const store = tx.objectStore(STORE_NAME);

        const record = await new Promise((resolve) => {
          const req = store.get(activeId);
          req.onsuccess = () => resolve(req.result);
          req.onerror = () => resolve(null);
        });

        if (record) {
          // Strictly verify that the IndexedDB record belongs to this session and analysis ID
          if (record.sessionId === currentSessionId && record.id === activeId && record.images) {
            images = record.images;
          } else {
            console.warn('[AnalysisState] Mismatched or foreign session IndexedDB record ignored.');
          }
        }
      } catch (err) {
        console.warn('[AnalysisState] Could not read images from IndexedDB:', err);
      }

      // Check fallback if images empty
      if (!images.original) {
        const fallback = sessionStorage.getItem('rx_fallback_original');
        if (fallback) {
          images.original = fallback;
        }
      }

      return {
        ...metadata,
        images: images
      };
    },

    /**
     * Check synchronously if an active analysis exists in current session.
     */
    hasActiveAnalysis() {
      const activeId = sessionStorage.getItem('rx_active_analysis_id');
      const metaRaw = sessionStorage.getItem('rx_analysis_metadata');
      const currentSessionId = getSessionId();

      if (!activeId || !metaRaw) return false;
      try {
        const metadata = JSON.parse(metaRaw);
        return Boolean(
          metadata &&
          metadata.analysisId === activeId &&
          metadata.sessionId === currentSessionId &&
          (!metadata.expiresAt || metadata.expiresAt >= Date.now())
        );
      } catch (_) {
        return false;
      }
    },

    /**
     * Clear the active analysis and purge only records belonging to the relevant session and analysis.
     */
    async clear() {
      this.cancelActiveRequest();
      const activeId = sessionStorage.getItem('rx_active_analysis_id');
      const currentSessionId = getSessionId();

      sessionStorage.removeItem('rx_active_analysis_id');
      sessionStorage.removeItem('rx_analysis_metadata');
      sessionStorage.removeItem('rx_fallback_original');

      if (activeId) {
        try {
          const db = await openDB();
          const tx = db.transaction(STORE_NAME, 'readwrite');
          const store = tx.objectStore(STORE_NAME);

          // Retrieve record first to confirm it belongs to this session before deleting
          const record = await new Promise((resolve) => {
            const req = store.get(activeId);
            req.onsuccess = () => resolve(req.result);
            req.onerror = () => resolve(null);
          });

          if (record && record.sessionId === currentSessionId && record.id === activeId) {
            store.delete(activeId);
          }
        } catch (_) {}
      }

      window.dispatchEvent(new CustomEvent('rx:analysis-cleared'));
    }
  };

  // Initialize tab and session identity
  initTabAndSession();

  // Run cleanup of strictly expired records on initialization
  cleanupStaleRecords();

  window.AnalysisState = AnalysisState;

})(window);
