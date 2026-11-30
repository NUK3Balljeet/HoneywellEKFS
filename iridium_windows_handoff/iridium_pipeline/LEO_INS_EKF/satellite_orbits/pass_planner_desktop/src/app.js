(function () {
  'use strict';

  const P = window.IridiumPassPlanner;
  const desktopApi = window.desktopApi || null;
  const TZ = 'America/Chicago';

  const SAT_COLORS = [
    '#0b6e99',
    '#0d8a5f',
    '#d97706',
    '#dc2626',
    '#2563eb',
    '#0891b2',
    '#65a30d',
    '#ea580c',
  ];

  const state = {
    rawText: null,
    sourceName: '',
    plan: null,
    activeTab: '3plus',
    selectedWindow: null, // { tab, window }
    cursorUtcSec: 0,
    tracks: [],
    masks: [], // [{ startDeg, endDeg, fullCircle, label }]
    worker: null,
    runSeq: 0,
    playing: false,
    playTimer: null,
    playRange: null, // [start, end]
  };

  const el = (id) => document.getElementById(id);

  function setStatus(text, level, sourceText) {
    const bar = el('status-bar');
    bar.className = 'status-bar' + (level ? ' ' + level : '');
    el('status-text').textContent = text;
    if (sourceText !== undefined) {
      el('status-source').textContent = sourceText;
    }
  }

  function setProgress(active, fraction) {
    const track = el('progress-track');
    const fill = el('progress-fill');
    track.classList.toggle('active', !!active);
    fill.style.width = `${Math.round(Math.max(0, Math.min(1, fraction || 0)) * 100)}%`;
  }

  function initWorker() {
    if (typeof Worker === 'undefined') return null;
    try {
      const w = new Worker('./worker.js');
      w.onmessage = (ev) => {
        const msg = ev.data;
        if (msg.id !== state.runSeq) return;
        if (msg.type === 'progress') {
          setProgress(true, msg.fraction);
          setStatus(msg.message, '');
        } else if (msg.type === 'result') {
          setProgress(false, 1);
          onPlanReady(msg.result);
        } else if (msg.type === 'error') {
          setProgress(false, 0);
          setStatus('Propagation error: ' + msg.error, 'error');
        }
      };
      w.onerror = () => {
        state.worker = null;
      };
      return w;
    } catch (_) {
      return null;
    }
  }

  function getConfigFromUi(catalogHint) {
    const startMode = el('inp-start-mode').value;
    let startUtcSec = Math.floor(Date.now() / 1000);
    if (startMode === 'epoch' && catalogHint && catalogHint.length > 0) {
      let maxEpoch = -Infinity;
      for (const s of catalogHint) {
        if (s.epochUtcSec > maxEpoch) maxEpoch = s.epochUtcSec;
      }
      startUtcSec = Math.ceil(maxEpoch / 3600) * 3600;
    } else if (startMode === 'custom') {
      const txt = el('inp-start-utc').value.trim();
      if (txt) {
        const ms = Date.parse(/[zZ]|[+-]\d{2}:?\d{2}$/.test(txt) ? txt : txt + 'Z');
        if (!Number.isFinite(ms)) throw new Error('Invalid custom UTC timestamp: ' + txt);
        startUtcSec = Math.floor(ms / 1000);
      }
    }

    const preferRaw = el('inp-prefer').value.trim();
    const preferredNorads = preferRaw
      ? preferRaw.split(/[\s,;]+/).filter(Boolean)
      : ['43570'];

    const excludeRaw = el('inp-exclude-norad').value.trim();
    const excludedNorads = excludeRaw
      ? excludeRaw.split(/[\s,;]+/).filter(Boolean)
      : [];

    return {
      latitudeDeg: Number(el('inp-lat').value),
      longitudeDeg: Number(el('inp-lon').value),
      altitudeM: Number(el('inp-alt').value),
      startUtcSec,
      spanHours: Number(el('inp-span').value),
      stepS: Math.max(1, Math.round(Number(el('inp-step').value) || 1)),
      minElevationDeg: Number(el('inp-min-el').value),
      periodCenterMin: Number(el('inp-period-center').value),
      periodToleranceMin: Number(el('inp-period-tol').value),
      includeSpares: el('inp-include-spares').checked,
      colocatedThresholdKm: Number(el('inp-coloc-km').value),
      preferredNorads,
      excludedNorads,
      excludedAzimuths: state.masks.map((m) => ({
        startDeg: m.startDeg,
        endDeg: m.endDeg,
        fullCircle: m.fullCircle,
      })),
      timeZone: TZ,
    };
  }

  function runForecast() {
    if (!state.rawText) {
      setStatus('Load a TLE/CSV file or click Download CelesTrak first.', 'warn');
      return;
    }
    stopPlayback();

    let catalog;
    let config;
    try {
      catalog = P.parseCatalogText(state.rawText, state.sourceName);
      config = getConfigFromUi(catalog);
    } catch (err) {
      setStatus(err.message || String(err), 'error');
      return;
    }

    state.runSeq += 1;
    const seq = state.runSeq;
    setProgress(true, 0.05);
    setStatus(`Running SGP4 (${config.spanHours} h @ ${config.stepS} s step)…`, '');

    if (state.worker) {
      state.worker.postMessage({
        id: seq,
        rawText: state.rawText,
        sourceName: state.sourceName,
        config,
      });
    } else {
      setTimeout(() => {
        try {
          const result = P.planPasses(catalog, config);
          if (seq !== state.runSeq) return;
          setProgress(false, 1);
          onPlanReady(result);
        } catch (err) {
          setProgress(false, 0);
          setStatus('Propagation error: ' + err.message, 'error');
        }
      }, 15);
    }
  }

  function onPlanReady(result) {
    state.plan = result;
    state.selectedWindow = null;

    // Auto-select longest 3+ window, else longest 2+ window, else start
    if (result.windows3Plus.length > 0) {
      const longest = result.windows3Plus.reduce((a, b) => (b.durationS > a.durationS ? b : a));
      state.selectedWindow = { tab: '3plus', window: longest };
      state.cursorUtcSec = Math.floor((longest.startUtcSec + longest.endUtcSec) / 2);
      state.playRange = [longest.startUtcSec, longest.endUtcSec];
    } else if (result.windows2Sat.length > 0) {
      const longest2 = result.windows2Sat.reduce((a, b) => (b.durationS > a.durationS ? b : a));
      state.selectedWindow = { tab: '2sat', window: longest2 };
      state.cursorUtcSec = Math.floor((longest2.startUtcSec + longest2.endUtcSec) / 2);
      state.playRange = [longest2.startUtcSec, longest2.endUtcSec];
    } else {
      state.cursorUtcSec = result.startUtcSec;
      state.playRange = [result.startUtcSec, result.endUtcSec];
    }

    const staleMsg = result.elementsStale
      ? ` WARNING: Elements are ${result.maxElementAgeDays.toFixed(1)} days old (>3 d) — download fresh TLEs.`
      : '';
    setStatus(
      `Forecast ready: ${result.workingSatellitesCount}/${result.totalCatalogObjects} working slots, ${result.windows3Plus.length} 3+ windows, ${result.windows2Sat.length} 2+ windows.${staleMsg}`,
      result.elementsStale ? 'warn' : '',
      `${state.sourceName} · ${P.formatLocalShort(result.startUtcSec, TZ)} → ${P.formatLocalShort(result.endUtcSec, TZ)}`
    );

    renderKpis();
    renderTables();
    syncScrubberRange();
    updateTracksForSelection();
    drawTimeline();
    drawSkyPlot();
  }

  function renderKpis() {
    const r = state.plan;
    if (!r) return;
    el('kpi-working').textContent = `${r.workingSatellitesCount} / ${r.totalCatalogObjects}`;
    el('kpi-working-sub').textContent = `${r.passes.length} individual passes`;

    el('kpi-3plus').textContent = String(r.windows3Plus.length);
    if (r.windows3Plus.length > 0) {
      const maxDur = Math.max(...r.windows3Plus.map((w) => w.durationS));
      const total3 = r.windows3Plus.reduce((s, w) => s + w.durationS, 0);
      el('kpi-3plus-sub').textContent = `Longest ${P.formatDuration(maxDur)} · Total ${P.formatDuration(total3)}`;
    } else {
      el('kpi-3plus-sub').textContent = `None at ≥${r.config.minElevationDeg}° (try 10°)`;
    }

    el('kpi-2sat').textContent = String(r.windows2Sat.length);
    const total2 = r.windows2Sat.reduce((s, w) => s + w.durationS, 0);
    el('kpi-2sat-sub').textContent = `Total ${P.formatDuration(total2)}`;

    const totalExcl =
      r.excludedSpares.length + r.excludedColocated.length + r.excludedManual.length;
    el('kpi-excluded').textContent = String(totalExcl);
    el('kpi-excluded-sub').textContent = `${r.excludedSpares.length} spares · ${r.excludedColocated.length} co-located`;

    const ageEl = el('kpi-age');
    ageEl.textContent = `${r.maxElementAgeDays.toFixed(1)} d`;
    ageEl.className = 'kpi-value' + (r.elementsStale ? ' danger' : '');
    el('kpi-age-sub').textContent = r.elementsStale
      ? 'Stale (>3 days)'
      : `Min ${r.minElementAgeDays.toFixed(1)} d · Fresh`;

    el('count-3plus').textContent = String(r.windows3Plus.length);
    el('count-2sat').textContent = String(r.windows2Sat.length);
    el('count-excluded').textContent = String(totalExcl);
  }

  function renderWindowRows(tbodyId, windows, tabKey) {
    const tbody = el(tbodyId);
    const query = el('table-search').value.trim().toLowerCase();
    const filtered = query
      ? windows.filter((w) => {
          const text =
            P.formatLocalTime(w.startUtcSec, TZ) +
            ' ' +
            w.satellites.map((s) => `${s.name} ${s.noradId} ${s.colocatedNoradIds.join(' ')}`).join(' ');
          return text.toLowerCase().includes(query);
        })
      : windows;

    if (filtered.length === 0) {
      const hint =
        tabKey === '3plus' && state.plan && state.plan.config.minElevationDeg >= 15
          ? 'No 3+ working-satellite windows at this elevation. Lower Min El to 10° to inspect lower-horizon overlaps.'
          : 'No matching windows found.';
      tbody.innerHTML = `<tr><td colspan="6" class="empty-state">${hint}</td></tr>`;
      return;
    }

    // Highlight top 3 longest windows in 3+ tab
    const topIds = new Set();
    if (tabKey === '3plus') {
      windows
        .slice()
        .sort((a, b) => b.durationS - a.durationS)
        .slice(0, 3)
        .forEach((w) => topIds.add(w.windowId));
    }

    const frag = document.createDocumentFragment();
    for (const w of filtered) {
      const tr = document.createElement('tr');
      tr.className = 'clickable';
      if (
        state.selectedWindow &&
        state.selectedWindow.tab === tabKey &&
        state.selectedWindow.window.windowId === w.windowId
      ) {
        tr.classList.add('selected');
      }

      const satHtml = w.satellites
        .map(
          (s) =>
            `<div><strong>${escapeHtml(s.label)}</strong> <span style="color:var(--text-muted)">max ${s.maxElevationDeg.toFixed(1)}° · az ${s.azStartDeg.toFixed(0)}°–${s.azEndDeg.toFixed(0)}°</span></div>`
        )
        .join('');

      const longestBadge = topIds.has(w.windowId)
        ? ' <span class="badge badge-emerald">Longest</span>'
        : '';

      const peakClass = w.peakSatellites >= 3 ? 'badge-emerald' : 'badge-amber';

      tr.innerHTML = `
        <td class="td-mono">${w.windowId}</td>
        <td class="td-mono">${escapeHtml(P.formatLocalTime(w.startUtcSec, TZ))}</td>
        <td class="td-mono">${escapeHtml(P.formatLocalTime(w.endUtcSec, TZ))}</td>
        <td class="td-mono">${P.formatDuration(w.durationS)}${longestBadge}</td>
        <td><span class="badge ${peakClass}">${w.peakSatellites}</span></td>
        <td>${satHtml}</td>
      `;

      tr.addEventListener('click', () => {
        stopPlayback();
        state.selectedWindow = { tab: tabKey, window: w };
        state.cursorUtcSec = Math.floor((w.startUtcSec + w.endUtcSec) / 2);
        state.playRange = [w.startUtcSec, w.endUtcSec];
        renderTables();
        syncScrubberRange();
        updateTracksForSelection();
        drawTimeline();
        drawSkyPlot();
      });

      frag.appendChild(tr);
    }
    tbody.innerHTML = '';
    tbody.appendChild(frag);
  }

  function renderTables() {
    if (!state.plan) return;
    renderWindowRows('tbody-3plus', state.plan.windows3Plus, '3plus');
    renderWindowRows('tbody-2sat', state.plan.windows2Sat, '2sat');

    const colocBody = el('tbody-coloc');
    if (state.plan.excludedColocated.length === 0) {
      colocBody.innerHTML = '<tr><td colspan="5" class="empty-state">No co-located satellite pairs merged.</td></tr>';
    } else {
      colocBody.innerHTML = state.plan.excludedColocated
        .map(
          (c) => `
          <tr>
            <td class="td-mono">${escapeHtml(c.noradId)}</td>
            <td>${escapeHtml(c.name)}</td>
            <td class="td-mono">${escapeHtml(c.keptName)} (${escapeHtml(c.keptNoradId)})</td>
            <td class="td-mono">${c.minSepKm.toFixed(1)}–${c.maxSepKm.toFixed(1)} km</td>
            <td>${escapeHtml(c.reason)}</td>
          </tr>`
        )
        .join('');
    }

    const sparesAll = [...state.plan.excludedSpares, ...state.plan.excludedManual];
    const sparesBody = el('tbody-spares');
    if (sparesAll.length === 0) {
      sparesBody.innerHTML = '<tr><td colspan="5" class="empty-state">No parked spares or manual exclusions.</td></tr>';
    } else {
      sparesBody.innerHTML = sparesAll
        .map(
          (s) => `
          <tr>
            <td class="td-mono">${escapeHtml(s.noradId)}</td>
            <td>${escapeHtml(s.name)}</td>
            <td class="td-mono">${s.periodMin.toFixed(4)}</td>
            <td class="td-mono">${s.inclinationDeg.toFixed(2)}°</td>
            <td>${escapeHtml(s.reason)}</td>
          </tr>`
        )
        .join('');
    }
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function syncScrubberRange() {
    const r = state.plan;
    if (!r) return;
    const scrubber = el('time-scrubber');
    scrubber.min = String(r.startUtcSec);
    scrubber.max = String(r.endUtcSec);
    scrubber.value = String(Math.max(r.startUtcSec, Math.min(r.endUtcSec, state.cursorUtcSec)));
    el('scrubber-readout').textContent = P.formatLocalTime(state.cursorUtcSec, TZ);
  }

  function updateTracksForSelection() {
    const r = state.plan;
    if (!r) return;
    if (state.selectedWindow) {
      const w = state.selectedWindow.window;
      const ids = new Set(w.satellites.map((s) => s.noradId));
      // Pad +/- 3 minutes around window so user sees rise/set arcs cleanly
      const t0 = Math.max(r.startUtcSec, w.startUtcSec - 180);
      const t1 = Math.min(r.endUtcSec, w.endUtcSec + 180);
      state.tracks = P.computeSkyTracks(r.workingSlots, r.config, t0, t1, ids);
      el('sky-title-badge').textContent =
        `${state.selectedWindow.tab === '3plus' ? '3+ Win' : '2+ Win'} #${w.windowId} (${P.formatDuration(w.durationS)})`;
    } else {
      const snap = P.computeSkySnapshot(r.workingSlots, r.config, state.cursorUtcSec);
      const ids = new Set(snap.aboveHorizon.map((s) => s.noradId));
      const t0 = Math.max(r.startUtcSec, state.cursorUtcSec - 240);
      const t1 = Math.min(r.endUtcSec, state.cursorUtcSec + 240);
      state.tracks = P.computeSkyTracks(r.workingSlots, r.config, t0, t1, ids);
      el('sky-title-badge').textContent = `${snap.visible.length} visible now`;
    }
  }

  function getThemeColors() {
    const cs = getComputedStyle(document.documentElement);
    const get = (v) => cs.getPropertyValue(v).trim();
    return {
      surface: get('--surface'),
      subtle: get('--surface-subtle'),
      border: get('--border'),
      borderStrong: get('--border-strong'),
      text: get('--text'),
      muted: get('--text-muted'),
      primary: get('--primary'),
      primarySoft: get('--primary-soft'),
      sat1: get('--sat-1'),
      sat2: get('--sat-2'),
      sat3: get('--sat-3'),
      danger: get('--danger'),
      dangerSoft: get('--danger-soft'),
    };
  }

  function drawTimeline() {
    const canvas = el('timeline-canvas');
    const r = state.plan;
    const dpr = window.devicePixelRatio || 1;
    const width = canvas.parentElement.clientWidth || 600;
    const height = 230;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    canvas.style.width = width + 'px';
    canvas.style.height = height + 'px';

    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const c = getThemeColors();
    ctx.fillStyle = c.subtle;
    ctx.fillRect(0, 0, width, height);

    const padL = 34;
    const padR = 14;
    const padT = 18;
    const padB = 34;
    const plotW = Math.max(40, width - padL - padR);
    const plotH = Math.max(40, height - padT - padB);

    if (!r) {
      ctx.fillStyle = c.muted;
      ctx.font = '13px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('Download or load TLEs to plot 48-hour satellite visibility', width / 2, height / 2);
      return;
    }

    const maxY = Math.max(4, ...r.timelineMaxCount);

    // Horizontal gridlines
    ctx.strokeStyle = c.border;
    ctx.lineWidth = 1;
    ctx.font = '11px monospace';
    ctx.fillStyle = c.muted;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (let yv = 0; yv <= maxY; yv++) {
      const y = padT + plotH - (yv / maxY) * plotH;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.fillText(String(yv), padL - 7, y);
    }

    // Highlight selected window band
    const spanS = Math.max(1, r.endUtcSec - r.startUtcSec);
    if (state.selectedWindow) {
      const w = state.selectedWindow.window;
      const x0 = padL + ((w.startUtcSec - r.startUtcSec) / spanS) * plotW;
      const x1 = padL + ((w.endUtcSec - r.startUtcSec) / spanS) * plotW;
      ctx.fillStyle = c.primarySoft;
      ctx.fillRect(x0 - 2, padT, Math.max(5, x1 - x0 + 4), plotH);
    }

    // Bars per timeline bin
    const bins = r.timelineMaxCount;
    const nBins = bins.length;
    const barW = Math.max(1, plotW / nBins);
    for (let i = 0; i < nBins; i++) {
      const cnt = bins[i];
      if (cnt === 0) continue;
      const x = padL + (i / nBins) * plotW;
      const h = (cnt / maxY) * plotH;
      ctx.fillStyle = cnt >= 3 ? c.sat3 : cnt === 2 ? c.sat2 : c.sat1;
      ctx.fillRect(x, padT + plotH - h, Math.ceil(barW), h);
    }

    // Time axis ticks (every 6 hours or 12 hours depending on width)
    const tickHours = plotW < 450 ? 12 : 6;
    const tickS = tickHours * 3600;
    const firstTick = Math.ceil(r.startUtcSec / tickS) * tickS;
    ctx.fillStyle = c.muted;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.font = '11px monospace';
    for (let t = firstTick; t <= r.endUtcSec; t += tickS) {
      const x = padL + ((t - r.startUtcSec) / spanS) * plotW;
      ctx.strokeStyle = c.border;
      ctx.beginPath();
      ctx.moveTo(x, padT + plotH);
      ctx.lineTo(x, padT + plotH + 5);
      ctx.stroke();
      const lbl = P.formatLocalShort(t, TZ).replace(/:\d{2}$/, '');
      ctx.fillText(lbl, x, padT + plotH + 8);
    }

    // Cursor line
    const cx = padL + ((state.cursorUtcSec - r.startUtcSec) / spanS) * plotW;
    ctx.strokeStyle = c.primary;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx, padT - 4);
    ctx.lineTo(cx, padT + plotH);
    ctx.stroke();

    ctx.fillStyle = c.primary;
    ctx.beginPath();
    ctx.arc(cx, padT - 4, 4, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawSkyPlot() {
    const canvas = el('sky-canvas');
    const r = state.plan;
    const dpr = window.devicePixelRatio || 1;
    const size = Math.min(340, canvas.parentElement.clientWidth || 320);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    canvas.style.width = size + 'px';
    canvas.style.height = size + 'px';

    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const c = getThemeColors();
    ctx.clearRect(0, 0, size, size);

    const cx = size / 2;
    const cy = size / 2;
    const radius = size / 2 - 26;

    const project = (elDeg, azDeg) => {
      const frac = Math.max(0, Math.min(1, (90 - elDeg) / 90));
      const rad = (azDeg - 90) * (Math.PI / 180);
      return [cx + radius * frac * Math.cos(rad), cy + radius * frac * Math.sin(rad)];
    };

    // Sky circle fill
    ctx.fillStyle = c.subtle;
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.fill();

    // Blocked azimuth wedges
    const masks = r ? r.config.excludedAzimuths : state.masks;
    if (masks && masks.length > 0) {
      ctx.save();
      ctx.fillStyle = c.dangerSoft;
      for (const m of masks) {
        const a0 = (m.startDeg - 90) * (Math.PI / 180);
        const a1 = (m.endDeg - 90) * (Math.PI / 180);
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        if (m.fullCircle) {
          ctx.arc(cx, cy, radius, 0, Math.PI * 2);
        } else {
          ctx.arc(cx, cy, radius, a0, a1, false);
        }
        ctx.closePath();
        ctx.fill();
      }
      ctx.restore();
    }

    // Elevation rings: 0, 30, 60 deg
    ctx.strokeStyle = c.border;
    ctx.lineWidth = 1;
    [0, 30, 60].forEach((elRing) => {
      const rr = radius * ((90 - elRing) / 90);
      ctx.beginPath();
      ctx.arc(cx, cy, rr, 0, Math.PI * 2);
      ctx.stroke();
    });

    // Crosshairs N-S, E-W
    ctx.beginPath();
    ctx.moveTo(cx, cy - radius);
    ctx.lineTo(cx, cy + radius);
    ctx.moveTo(cx - radius, cy);
    ctx.lineTo(cx + radius, cy);
    ctx.stroke();

    // Min elevation dashed circle
    const minEl = r ? r.config.minElevationDeg : Number(el('inp-min-el').value) || 15;
    if (minEl > 0 && minEl < 90) {
      const rr = radius * ((90 - minEl) / 90);
      ctx.save();
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = c.primary;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.arc(cx, cy, rr, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // Cardinal labels
    ctx.fillStyle = c.muted;
    ctx.font = 'bold 12px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('N', cx, cy - radius - 13);
    ctx.fillText('S', cx, cy + radius + 13);
    ctx.fillText('E', cx + radius + 13, cy);
    ctx.fillText('W', cx - radius - 13, cy);

    // Ring degree labels
    ctx.font = '10px monospace';
    ctx.fillStyle = c.muted;
    ctx.textAlign = 'left';
    [30, 60].forEach((deg) => {
      const y = cy - radius * ((90 - deg) / 90);
      ctx.fillText(`${deg}°`, cx + 4, y + 8);
    });

    if (!r) {
      el('sky-sat-list').innerHTML = '';
      return;
    }

    // Color map per NORAD
    const colorFor = (noradId, idx) => SAT_COLORS[idx % SAT_COLORS.length];
    const noradColors = new Map();
    state.tracks.forEach((tr, i) => noradColors.set(tr.noradId, colorFor(tr.noradId, i)));

    // Draw tracks
    for (let i = 0; i < state.tracks.length; i++) {
      const tr = state.tracks[i];
      const col = noradColors.get(tr.noradId);
      ctx.strokeStyle = col;
      ctx.lineWidth = 2;
      ctx.globalAlpha = 0.65;
      ctx.beginPath();
      tr.points.forEach((pt, idx) => {
        const [x, y] = project(pt.elDeg, pt.azDeg);
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    // Draw live positions at cursorUtcSec
    const snap = P.computeSkySnapshot(r.workingSlots, r.config, state.cursorUtcSec);
    const listHtml = [];

    snap.aboveHorizon.forEach((sat, idx) => {
      const [x, y] = project(sat.elDeg, sat.azDeg);
      const col = noradColors.get(sat.noradId) || SAT_COLORS[idx % SAT_COLORS.length];
      ctx.beginPath();
      ctx.arc(x, y, sat.isVisible ? 6 : 4, 0, Math.PI * 2);
      ctx.fillStyle = sat.isVisible ? col : c.muted;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = c.surface;
      ctx.stroke();

      if (sat.isVisible || noradColors.has(sat.noradId)) {
        ctx.font = 'bold 11px monospace';
        ctx.fillStyle = c.text;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        const shortName = sat.name.replace(/^IRIDIUM\s+/i, 'IR-');
        ctx.fillText(shortName, x + 8, y - 6);
      }

      if (sat.isVisible) {
        listHtml.push(
          `<span class="sat-badge"><span class="legend-dot" style="background:${col}"></span>${escapeHtml(sat.name.replace(/^IRIDIUM\s+/i, 'IR-'))} (${sat.noradId}) · el ${sat.elDeg.toFixed(1)}° az ${sat.azDeg.toFixed(0)}°</span>`
        );
      }
    });

    el('sky-sat-list').innerHTML =
      listHtml.length > 0
        ? listHtml.join('')
        : '<span style="font-size:12px;color:var(--text-muted)">No working satellites above min elevation at selected time.</span>';
  }

  function stopPlayback() {
    state.playing = false;
    if (state.playTimer) {
      clearInterval(state.playTimer);
      state.playTimer = null;
    }
    el('btn-play').textContent = 'Play';
  }

  function togglePlayback() {
    if (!state.plan) return;
    if (state.playing) {
      stopPlayback();
      return;
    }
    state.playing = true;
    el('btn-play').textContent = 'Pause';
    const [r0, r1] = state.playRange || [state.plan.startUtcSec, state.plan.endUtcSec];
    const stepSec = r1 - r0 <= 1200 ? 2 : 30;
    if (state.cursorUtcSec < r0 || state.cursorUtcSec >= r1) {
      state.cursorUtcSec = r0;
    }
    state.playTimer = setInterval(() => {
      state.cursorUtcSec += stepSec;
      if (state.cursorUtcSec > r1) state.cursorUtcSec = r0;
      syncScrubberRange();
      drawTimeline();
      drawSkyPlot();
    }, 120);
  }

  function renderMaskChips() {
    const wrap = el('mask-chips');
    wrap.innerHTML = '';
    state.masks.forEach((m, idx) => {
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.innerHTML = `${m.label} <button type="button" aria-label="Remove mask">&times;</button>`;
      chip.querySelector('button').addEventListener('click', () => {
        state.masks.splice(idx, 1);
        renderMaskChips();
        if (state.rawText) runForecast();
      });
      wrap.appendChild(chip);
    });
  }

  function addMask(startDeg, endDeg) {
    try {
      const parsed = P.parseAzimuthMask(`${startDeg}:${endDeg}`);
      const label = `${parsed.startDeg}°–${parsed.endDeg}°`;
      if (!state.masks.some((m) => m.label === label)) {
        state.masks.push({ ...parsed, label });
        renderMaskChips();
        if (state.rawText) runForecast();
      }
    } catch (err) {
      setStatus(err.message, 'error');
    }
  }

  async function saveCsv(filename, content) {
    if (desktopApi && desktopApi.saveCsvFile) {
      const res = await desktopApi.saveCsvFile(filename, content);
      if (!res.canceled) {
        setStatus(`Exported CSV to ${res.filePath}`, '');
      }
      return;
    }
    const blob = new Blob([content], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setStatus(`Downloaded ${filename}`, '');
  }

  async function handleDownloadCelesTrak() {
    el('btn-download').disabled = true;
    setStatus('Downloading fresh Iridium NEXT TLEs from CelesTrak…', '');
    try {
      if (desktopApi && desktopApi.downloadCelesTrak) {
        const res = await desktopApi.downloadCelesTrak();
        if (!res.ok) throw new Error(res.error);
        state.rawText = res.text;
        state.sourceName = res.source;
        el('inp-start-mode').value = 'now';
        el('custom-utc-wrap').style.display = 'none';
        runForecast();
        return;
      }

      // Browser fallback fetch
      const urls = [
        'https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-NEXT&FORMAT=tle',
        'https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-NEXT&FORMAT=csv',
      ];
      let lastErr = null;
      for (const u of urls) {
        try {
          const resp = await fetch(u, { cache: 'no-store' });
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
          const text = await resp.text();
          P.parseCatalogText(text, 'CelesTrak');
          state.rawText = text;
          state.sourceName = 'CelesTrak iridium-NEXT';
          el('inp-start-mode').value = 'now';
          el('custom-utc-wrap').style.display = 'none';
          runForecast();
          return;
        } catch (e) {
          lastErr = e;
        }
      }
      throw lastErr || new Error('Download failed');
    } catch (err) {
      setStatus(
        `CelesTrak download failed (${err.message}). Use "Load TLE / CSV File" or "Bundled Snapshot".`,
        'error'
      );
    } finally {
      el('btn-download').disabled = false;
    }
  }

  async function handleLoadFile() {
    if (desktopApi && desktopApi.openTleFile) {
      const res = await desktopApi.openTleFile();
      if (res.canceled) return;
      state.rawText = res.text;
      state.sourceName = res.source;
      runForecast();
      return;
    }
    el('file-input-fallback').click();
  }

  async function handleLoadBundled() {
    if (desktopApi && desktopApi.loadBundledTle) {
      const res = await desktopApi.loadBundledTle();
      if (!res.ok) {
        setStatus(res.error || 'Bundled snapshot unavailable', 'error');
        return;
      }
      state.rawText = res.text;
      state.sourceName = res.source;
      el('inp-start-mode').value = 'epoch';
      el('custom-utc-wrap').style.display = 'none';
      runForecast();
    } else {
      setStatus('Use "Load TLE / CSV File" to select a local TLE or GP CSV file.', 'warn');
    }
  }

  function wireEvents() {
    el('btn-download').addEventListener('click', handleDownloadCelesTrak);
    el('btn-load-file').addEventListener('click', handleLoadFile);
    el('btn-bundled').addEventListener('click', handleLoadBundled);
    el('btn-run').addEventListener('click', runForecast);
    el('btn-play').addEventListener('click', togglePlayback);

    el('file-input-fallback').addEventListener('change', (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        state.rawText = String(reader.result || '');
        state.sourceName = file.name;
        runForecast();
      };
      reader.readAsText(file);
      ev.target.value = '';
    });

    el('btn-theme').addEventListener('click', () => {
      const dark = document.documentElement.getAttribute('data-theme') === 'dark';
      document.documentElement.setAttribute('data-theme', dark ? 'light' : 'dark');
      el('btn-theme').textContent = dark ? 'Dark Mode' : 'Light Mode';
      drawTimeline();
      drawSkyPlot();
    });

    el('inp-start-mode').addEventListener('change', () => {
      const isCustom = el('inp-start-mode').value === 'custom';
      el('custom-utc-wrap').style.display = isCustom ? 'flex' : 'none';
      if (isCustom && !el('inp-start-utc').value) {
        el('inp-start-utc').value = P.formatUtcIso(Math.floor(Date.now() / 1000));
      }
    });

    document.querySelectorAll('[data-el]').forEach((btn) => {
      btn.addEventListener('click', () => {
        el('inp-min-el').value = btn.getAttribute('data-el');
        document.querySelectorAll('[data-el]').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        if (state.rawText) runForecast();
      });
    });

    el('inp-min-el').addEventListener('input', () => {
      const v = el('inp-min-el').value;
      document.querySelectorAll('[data-el]').forEach((b) => {
        b.classList.toggle('active', b.getAttribute('data-el') === v);
      });
    });

    el('btn-add-mask').addEventListener('click', () => {
      const a = el('inp-mask-start').value;
      const b = el('inp-mask-end').value;
      if (a === '' || b === '') {
        setStatus('Enter both Start Az and End Az degrees (e.g. 45 and 135).', 'warn');
        return;
      }
      addMask(a, b);
      el('inp-mask-start').value = '';
      el('inp-mask-end').value = '';
    });

    el('btn-east-mask').addEventListener('click', () => {
      const idx = state.masks.findIndex((m) => m.startDeg === 45 && m.endDeg === 135);
      if (idx >= 0) {
        state.masks.splice(idx, 1);
        renderMaskChips();
        if (state.rawText) runForecast();
      } else {
        addMask(45, 135);
      }
    });

    document.querySelectorAll('.tab-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.activeTab = btn.getAttribute('data-tab');
        document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        el('pane-3plus').style.display = state.activeTab === '3plus' ? 'block' : 'none';
        el('pane-2sat').style.display = state.activeTab === '2sat' ? 'block' : 'none';
        el('pane-excluded').style.display = state.activeTab === 'excluded' ? 'block' : 'none';
      });
    });

    el('table-search').addEventListener('input', renderTables);

    el('btn-export-csv').addEventListener('click', () => {
      if (!state.plan) return;
      if (state.activeTab === '2sat') {
        saveCsv('windows_2sat.csv', P.formatWindowCsv(state.plan.windows2Sat, TZ));
      } else if (state.activeTab === 'excluded') {
        saveCsv('excluded_spares.csv', P.formatSparesCsv(state.plan.excludedSpares));
      } else {
        saveCsv('windows_3plus.csv', P.formatWindowCsv(state.plan.windows3Plus, TZ));
      }
    });

    el('btn-export-spares').addEventListener('click', () => {
      if (!state.plan) return;
      saveCsv('excluded_spares.csv', P.formatSparesCsv(state.plan.excludedSpares));
    });

    el('btn-export-coloc').addEventListener('click', () => {
      if (!state.plan) return;
      saveCsv('excluded_colocated.csv', P.formatColocatedCsv(state.plan.excludedColocated));
    });

    el('time-scrubber').addEventListener('input', (ev) => {
      stopPlayback();
      state.cursorUtcSec = Number(ev.target.value);
      state.selectedWindow = null;
      state.playRange = state.plan ? [state.plan.startUtcSec, state.plan.endUtcSec] : null;
      el('scrubber-readout').textContent = P.formatLocalTime(state.cursorUtcSec, TZ);
      updateTracksForSelection();
      drawTimeline();
      drawSkyPlot();
    });

    // Interactive timeline scrubbing & tooltip
    const tl = el('timeline-canvas');
    const tip = el('timeline-tooltip');
    let dragging = false;

    const scrubFromPointer = (ev, selectTime) => {
      if (!state.plan) return;
      const rect = tl.getBoundingClientRect();
      const padL = 34;
      const padR = 14;
      const plotW = Math.max(40, rect.width - padL - padR);
      const frac = Math.max(0, Math.min(1, (ev.clientX - rect.left - padL) / plotW));
      const t = Math.round(state.plan.startUtcSec + frac * (state.plan.endUtcSec - state.plan.startUtcSec));
      const binIdx = Math.min(
        state.plan.timelineMaxCount.length - 1,
        Math.floor((t - state.plan.startUtcSec) / state.plan.timelineBinS)
      );
      const cnt = state.plan.timelineMaxCount[binIdx];

      tip.style.display = 'block';
      tip.textContent = `${P.formatLocalTime(t, TZ)} · peak ${cnt} sat${cnt === 1 ? '' : 's'}`;
      const tipX = Math.min(rect.width - 230, Math.max(8, ev.clientX - rect.left + 12));
      tip.style.left = tipX + 'px';
      tip.style.top = '10px';

      if (selectTime) {
        stopPlayback();
        state.cursorUtcSec = t;
        state.selectedWindow = null;
        state.playRange = [state.plan.startUtcSec, state.plan.endUtcSec];
        syncScrubberRange();
        updateTracksForSelection();
        drawTimeline();
        drawSkyPlot();
      }
    };

    tl.addEventListener('pointerdown', (ev) => {
      dragging = true;
      tl.setPointerCapture(ev.pointerId);
      scrubFromPointer(ev, true);
    });
    tl.addEventListener('pointermove', (ev) => scrubFromPointer(ev, dragging));
    tl.addEventListener('pointerup', () => { dragging = false; });
    tl.addEventListener('pointerleave', () => {
      dragging = false;
      tip.style.display = 'none';
    });

    window.addEventListener('resize', () => {
      drawTimeline();
      drawSkyPlot();
    });
  }

  state.worker = initWorker();
  wireEvents();
  drawTimeline();
  drawSkyPlot();

  // Auto-load bundled snapshot on startup so user sees data immediately before pressing Download
  if (desktopApi && desktopApi.loadBundledTle) {
    handleLoadBundled();
  }
})();
