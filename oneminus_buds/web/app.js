import { createBuds3DStage } from '/buds3d.js?v=2.1.1';

(() => {
  const STUDIO_CURVES = [
    { name: 'Flat', gains: [0, 0, 0, 0, 0, 0] },
    { name: 'Focus', gains: [-2, 0, 2, 3, 1, -1] },
    { name: 'V-Shape', gains: [4, 2, -1, 1, 3, 4] },
    { name: 'Vocal', gains: [-3, -1, 3, 4, 2, 0] },
    { name: 'Warm', gains: [2, 3, 1, -1, -2, -3] }
  ];

  const prefs = loadPrefs();
  let state = null;
  let editorGains = [0, 0, 0, 0, 0, 0];
  let editingCustomId = 0;
  let awaitingCreate = false;
  let editorDirty = false;
  let pausedLog = false;
  let bassMin = -10;
  let bassMax = 10;
  let bassLevel = 0;
  const seenPacketIds = new Set();
  const motionStage = createBuds3DStage(prefs);

  const $ = (id) => document.getElementById(id);

  function loadPrefs() {
    const base = { colorMode: 'light', colorway: 'starry_black', activeTab: 'overview' };
    try {
      const raw = localStorage.getItem('oneMinusBudsLinuxPrefs_v3');
      if (raw) return { ...base, ...JSON.parse(raw) };
    } catch { }
    return base;
  }

  function savePrefs() {
    localStorage.setItem('oneMinusBudsLinuxPrefs_v3', JSON.stringify(prefs));
  }

  function applyPrefs() {
    const mode = prefs.colorMode === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-color-mode', mode);
    if ($('colorModeLabel')) {
      $('colorModeLabel').textContent = mode === 'dark' ? 'Rag Paper' : 'Dark Ink';
    }
    motionStage?.setColorMode(mode);
    motionStage?.setColorway(prefs.colorway || 'starry_black');
    document.querySelectorAll('[data-colorway]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.colorway === (prefs.colorway || 'starry_black'));
    });
    switchTab(prefs.activeTab || 'overview', false);
  }

  function switchTab(tabKey, persist = true) {
    const valid = ['overview', 'equalizer', 'controls', 'splitter', 'advanced'];
    const target = valid.includes(tabKey) ? tabKey : 'overview';
    if (persist) {
      prefs.activeTab = target;
      savePrefs();
    }
    document.querySelectorAll('.index-tab[data-tab]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.tab === target);
    });
    document.querySelectorAll('.tab-panel').forEach(panel => {
      panel.classList.toggle('active', panel.id === `tab-${target}`);
    });
    if (target === 'overview') {
      requestAnimationFrame(() => motionStage?.resizeIfNeeded());
    } else if (target === 'splitter') {
      loadAudioSessions(true);
    } else if (target === 'advanced') {
      loadBluetoothDevices();
    }
  }

  async function apiPost(url, body) {
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body || {})
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast(data.message || `Request failed (${res.status})`, true);
        return null;
      }
      if (data.message) toast(data.message, false);
      return data;
    } catch (err) {
      toast(err.message, true);
      return null;
    }
  }

  function toast(msg, isErr = false) {
    const stack = $('toastStack');
    const el = document.createElement('div');
    el.className = `toast ${isErr ? 'err' : 'ok'}`;
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  function setBar(el, pct) {
    if (!el) return;
    el.style.width = pct == null ? '0%' : `${Math.max(0, Math.min(100, pct))}%`;
  }

  /* ---- Interactive Rotary Dial for BassWave ---- */
  function initRotaryKnob() {
    const ticksGroup = $('quickKnobTicks');
    if (ticksGroup) {
      ticksGroup.innerHTML = '';
      for (let i = 0; i <= 20; i++) {
        const frac = i / 20;
        const deg = -135 + frac * 270;
        const rad = ((deg - 90) * Math.PI) / 180;
        const major = i === 0 || i === 10 || i === 20;
        const r1 = major ? 36 : 38;
        const r2 = 43;
        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        line.setAttribute('x1', (56 + Math.cos(rad) * r1).toFixed(2));
        line.setAttribute('y1', (56 + Math.sin(rad) * r1).toFixed(2));
        line.setAttribute('x2', (56 + Math.cos(rad) * r2).toFixed(2));
        line.setAttribute('y2', (56 + Math.sin(rad) * r2).toFixed(2));
        line.setAttribute('class', 'knob-tick');
        line.dataset.tickVal = String(-10 + i);
        ticksGroup.appendChild(line);
      }
    }

    const knob = $('quickBassKnob');
    if (!knob) return;
    let dragging = false;
    let startY = 0;
    let startVal = 0;

    const commitBass = (nextVal) => {
      const clamped = Math.max(bassMin, Math.min(bassMax, Math.round(nextVal)));
      if (clamped !== bassLevel) {
        updateBassVisuals(clamped);
        apiPost('/api/basswave', { level: clamped });
      }
    };

    knob.addEventListener('pointerdown', (e) => {
      dragging = true;
      startY = e.clientY;
      startVal = bassLevel;
      knob.setPointerCapture(e.pointerId);
    });
    knob.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      const delta = Math.round((startY - e.clientY) / 7);
      const preview = Math.max(bassMin, Math.min(bassMax, startVal + delta));
      updateBassVisuals(preview);
    });
    knob.addEventListener('pointerup', (e) => {
      if (!dragging) return;
      dragging = false;
      const delta = Math.round((startY - e.clientY) / 7);
      commitBass(startVal + delta);
    });
    knob.addEventListener('wheel', (e) => {
      e.preventDefault();
      commitBass(bassLevel + (e.deltaY < 0 ? 1 : -1));
    }, { passive: false });
    knob.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowUp' || e.key === 'ArrowRight') { e.preventDefault(); commitBass(bassLevel + 1); }
      else if (e.key === 'ArrowDown' || e.key === 'ArrowLeft') { e.preventDefault(); commitBass(bassLevel - 1); }
    });

    $('quickBassMinus')?.addEventListener('click', () => commitBass(bassLevel - 1));
    $('quickBassPlus')?.addEventListener('click', () => commitBass(bassLevel + 1));
  }

  function updateBassVisuals(level) {
    bassLevel = level;
    const label = level > 0 ? `+${level}` : `${level}`;
    if ($('quickBassVal')) $('quickBassVal').textContent = label;
    if ($('bassWaveVal')) $('bassWaveVal').textContent = label;
    if ($('bassWaveSlider')) $('bassWaveSlider').value = String(level);

    const span = Math.max(1, bassMax - bassMin);
    const frac = (level - bassMin) / span;
    const deg = -135 + frac * 270;
    const rotor = $('quickKnobRotor');
    if (rotor) rotor.setAttribute('transform', `rotate(${deg.toFixed(1)} 56 56)`);

    document.querySelectorAll('#quickKnobTicks .knob-tick').forEach(t => {
      const tv = Number(t.dataset.tickVal);
      const active = (level >= 0 && tv >= 0 && tv <= level) || (level < 0 && tv <= 0 && tv >= level);
      t.classList.toggle('active', active);
    });
  }

  function renderState(s) {
    state = s;
    $('deviceNameHeading').textContent = s.deviceName || 'OneMinus + Buds';
    $('modelBadge').textContent = s.productId || 'OPOv1';
    if (s.connected) {
      $('connectionSubtitle').textContent = s.firmware ? `Connected · FW ${s.firmware}` : 'Connected';
    } else if (s.connecting) {
      $('connectionSubtitle').textContent = 'Connecting...';
    } else {
      $('connectionSubtitle').textContent = s.statusText || 'Disconnected';
    }

    const dot = $('connDot');
    dot.classList.remove('connected', 'disconnected');
    if (s.connected) {
      dot.classList.add('connected');
      $('btnConnectToggle').textContent = 'Disconnect';
    } else if (s.connecting) {
      $('btnConnectToggle').textContent = 'Disconnect';
    } else {
      dot.classList.add('disconnected');
      $('btnConnectToggle').textContent = 'Connect';
    }

    const banner = $('alertBanner');
    if (s.errorText) {
      $('alertText').textContent = s.errorText;
      banner.classList.remove('hidden');
    } else {
      banner.classList.add('hidden');
    }

    const bat = s.battery || {};
    const lPct = bat.left?.level ?? null;
    const rPct = bat.right?.level ?? null;
    const cPct = bat.case?.level ?? s.lastKnownCasePercent ?? null;

    $('batLeft').textContent = lPct != null ? `${lPct}%` : '--%';
    $('batRight').textContent = rPct != null ? `${rPct}%` : '--%';
    $('batCase').textContent = cPct != null ? `${cPct}%` : '--%';
    setBar($('barLeft'), lPct);
    setBar($('barRight'), rPct);
    setBar($('barCase'), cPct);

    $('chgLeft').classList.toggle('hidden', !bat.left?.charging);
    $('chgRight').classList.toggle('hidden', !bat.right?.charging);
    $('chgCase').classList.toggle('hidden', !bat.case?.charging);

    $('wearLeft').textContent = s.leftWearLabel || 'Unknown';
    $('wearRight').textContent = s.rightWearLabel || 'Unknown';
    $('wearCase').textContent = bat.case ? (s.caseWearLabel || 'Open') : 'Lid closed';

    $('hwMac').textContent = s.deviceMac || '--';
    $('hwFw').textContent = s.firmware || '--';
    $('devPid').textContent = s.productId || '--';
    $('devRfcomm').textContent = s.rfcommChannel ? `Channel ${s.rfcommChannel}` : 'Standby';
    const cmdCount = Array.isArray(s.supportedCommands) ? s.supportedCommands.length : 0;
    $('devBitmap').textContent = `${cmdCount} commands`;
    const w = s.wear || {};
    $('devRawWear').textContent = `L:${w.left ?? '-'} R:${w.right ?? '-'} C:${w.case ?? '-'}`;

    const findBtn = $('btnFindBuds');
    findBtn.classList.toggle('ringing', !!s.findRingActive);
    if ($('findLabel')) $('findLabel').textContent = s.findRingActive ? 'Stop Ring' : 'Find Buds';

    const ancLabels = {
      off: 'OFF',
      transparency: 'TRANSPARENCY',
      anc_smart: 'ANC · AUTO',
      anc_deep: 'ANC · DEEP',
      anc_medium: 'ANC · MODERATE',
      anc_light: 'ANC · MILD'
    };
    const ancMode = s.ancMode || '';
    $('ancCurrentBadge').textContent = ancLabels[ancMode] || '--';
    const isAncGroup = ancMode.startsWith('anc_');
    $('ancTopBar').querySelectorAll('.mech-key').forEach(b => {
      const target = b.dataset.anc;
      b.classList.toggle('active', (target === 'anc_deep' && isAncGroup) || target === ancMode);
    });
    $('ancDepthPills').querySelectorAll('.detent-btn').forEach(b => {
      b.classList.toggle('active', b.dataset.anc === ancMode);
    });

    const holdModes = s.ancHoldModes || [];
    $('holdCycleChecks').querySelectorAll('input[type="checkbox"]').forEach(cb => {
      cb.checked = holdModes.includes(cb.value);
    });

    $('fitTestStatus').textContent = s.fitTestSummary || 'Checks acoustic seal while wearing both buds';

    document.querySelectorAll('#builtInEqPills [data-eq-id], #quickEqPills [data-eq-id]').forEach(b => {
      b.classList.toggle('active', Number(b.dataset.eqId) === s.activeEqId);
    });

    const bw = s.bassWave || { min: -10, max: 10, level: 0 };
    bassMin = bw.min;
    bassMax = bw.max;
    $('bassWaveSlider').min = bw.min;
    $('bassWaveSlider').max = bw.max;
    $('toggleBassWaveOn').checked = !!s.features?.bassWave;
    updateBassVisuals(bw.level);

    $('quickGameToggle').checked = !!s.features?.gameMode;
    $('quickDualToggle').checked = !!s.features?.dualConnection;

    renderCustomEqs(s);
    renderGestures(s);
    renderFeatures(s);
    renderPairedDevices(s);
    renderPacketHistory(s.recentPackets || []);
    motionStage?.syncFromSnapshot(s);
  }

  function renderCustomEqs(s) {
    const list = s.customEqs || [];
    if (awaitingCreate) {
      const created = list.find(p => p.selected || p.id === s.activeEqId);
      if (created) {
        editingCustomId = created.id;
        awaitingCreate = false;
      }
    } else if (editingCustomId !== 0 && !list.some(p => p.id === editingCustomId)) {
      editingCustomId = 0;
    } else if (!editorDirty && editingCustomId === 0) {
      const activeCustom = list.find(p => p.selected || p.id === s.activeEqId);
      if (activeCustom) {
        editingCustomId = activeCustom.id;
        $('eqEditName').value = activeCustom.name;
        const gains = (activeCustom.bands || []).map(b => b.gain);
        if (gains.length === 6) {
          editorGains = gains;
          renderEqEditor();
        }
      }
    }

    $('customEqCount').textContent = `(${list.length}/3)`;
    const host = $('hardwareCustomEqList');
    host.innerHTML = '';

    if (list.length === 0) {
      host.innerHTML = '<div class="row-desc">No custom slots saved yet.</div>';
    } else {
      list.forEach(p => {
        const item = document.createElement('div');
        item.className = `custom-eq-item ${p.id === s.activeEqId || p.selected ? 'active' : ''}`;
        item.innerHTML = `<span>${escapeHtml(p.name)}</span><span class="row-desc mono">Slot ${p.id}</span>`;
        item.addEventListener('click', () => {
          editorDirty = false;
          editingCustomId = p.id;
          $('eqEditName').value = p.name;
          editorGains = (p.bands || []).map(b => b.gain);
          if (editorGains.length !== 6) editorGains = [0, 0, 0, 0, 0, 0];
          $('btnDeleteCustomEq').classList.remove('hidden');
          renderEqEditor();
          apiPost('/api/eq/custom', { action: 'save', id: p.id, name: p.name, gains: editorGains });
        });
        host.appendChild(item);
      });
    }

    $('btnDeleteCustomEq').classList.toggle('hidden', editingCustomId === 0);
  }

  /* ---- Custom Analog Console Faders for 6-Band EQ ---- */
  function initEqEditor() {
    const labels = ['62Hz', '250Hz', '1kHz', '4kHz', '8kHz', '16kHz'];
    const grid = $('eqSlidersGrid');
    grid.innerHTML = '';

    labels.forEach((lblText, idx) => {
      const col = document.createElement('div');
      col.className = 'fader-ch';

      const db = document.createElement('div');
      db.className = 'fader-db';
      db.id = `eqDb_${idx}`;
      db.textContent = '0 dB';

      const trackWrap = document.createElement('div');
      trackWrap.className = 'fader-track-wrap';
      trackWrap.tabIndex = 0;
      trackWrap.setAttribute('role', 'slider');
      trackWrap.setAttribute('aria-label', `${lblText} band`);
      trackWrap.setAttribute('aria-valuemin', '-6');
      trackWrap.setAttribute('aria-valuemax', '6');

      const ticks = document.createElement('div');
      ticks.className = 'fader-ticks';
      const groove = document.createElement('div');
      groove.className = 'fader-groove';
      const zero = document.createElement('div');
      zero.className = 'fader-zero';
      const cap = document.createElement('div');
      cap.className = 'fader-cap';
      cap.id = `eqCap_${idx}`;
      trackWrap.append(ticks, groove, zero, cap);

      const updateFromClientY = (clientY) => {
        const rect = trackWrap.getBoundingClientRect();
        const pad = 7;
        const frac = 1 - Math.max(0, Math.min(1, (clientY - rect.top - pad) / Math.max(1, rect.height - pad * 2)));
        const nextGain = Math.round(-6 + frac * 12);
        if (nextGain !== editorGains[idx]) {
          editorDirty = true;
          editorGains[idx] = nextGain;
          renderEqEditor();
        }
      };

      let dragging = false;
      trackWrap.addEventListener('pointerdown', (e) => {
        dragging = true;
        trackWrap.setPointerCapture(e.pointerId);
        updateFromClientY(e.clientY);
      });
      trackWrap.addEventListener('pointermove', (e) => {
        if (dragging) updateFromClientY(e.clientY);
      });
      trackWrap.addEventListener('pointerup', () => { dragging = false; });
      trackWrap.addEventListener('wheel', (e) => {
        e.preventDefault();
        const next = Math.max(-6, Math.min(6, editorGains[idx] + (e.deltaY < 0 ? 1 : -1)));
        if (next !== editorGains[idx]) {
          editorDirty = true;
          editorGains[idx] = next;
          renderEqEditor();
        }
      }, { passive: false });
      trackWrap.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowUp' || e.key === 'ArrowRight') {
          e.preventDefault();
          editorDirty = true;
          editorGains[idx] = Math.min(6, editorGains[idx] + 1);
          renderEqEditor();
        } else if (e.key === 'ArrowDown' || e.key === 'ArrowLeft') {
          e.preventDefault();
          editorDirty = true;
          editorGains[idx] = Math.max(-6, editorGains[idx] - 1);
          renderEqEditor();
        }
      });

      const fq = document.createElement('div');
      fq.className = 'fader-freq';
      fq.textContent = lblText;

      col.append(db, trackWrap, fq);
      grid.appendChild(col);
    });

    const curvesHost = $('studioCurvesList');
    curvesHost.innerHTML = '';
    STUDIO_CURVES.forEach(c => {
      const btn = document.createElement('button');
      btn.className = 'detent-btn';
      btn.textContent = c.name;
      btn.addEventListener('click', () => {
        editorDirty = true;
        editorGains = [...c.gains];
        if (editingCustomId === 0) $('eqEditName').value = c.name;
        renderEqEditor();
      });
      curvesHost.appendChild(btn);
    });

    renderEqEditor();
  }

  function renderEqEditor() {
    editorGains.forEach((g, idx) => {
      const lbl = $(`eqDb_${idx}`);
      const cap = $(`eqCap_${idx}`);
      if (lbl) lbl.textContent = `${g > 0 ? '+' : ''}${g} dB`;
      if (cap) {
        const pctFromTop = ((6 - g) / 12) * 84 + 8;
        cap.style.top = `${pctFromTop}%`;
      }
    });

    const svg = $('eqCurveSvg');
    const w = 540, h = 140, padX = 38, padY = 20;
    const xs = editorGains.map((_, i) => padX + (i * (w - padX * 2)) / 5);
    const ys = editorGains.map(g => padY + ((6 - g) / 12) * (h - padY * 2));

    let path = `M ${xs[0]} ${ys[0]}`;
    for (let i = 0; i < xs.length - 1; i++) {
      const mx = (xs[i] + xs[i + 1]) / 2;
      path += ` C ${mx} ${ys[i]}, ${mx} ${ys[i + 1]}, ${xs[i + 1]} ${ys[i + 1]}`;
    }
    const area = `${path} L ${xs[xs.length - 1]} ${h} L ${xs[0]} ${h} Z`;
    const vGuides = xs.map(x => `<line x1="${x}" y1="8" x2="${x}" y2="${h - 8}" stroke="var(--rule)" stroke-dasharray="2 3"/>`).join('');
    const dots = xs.map((x, i) => `<circle cx="${x}" cy="${ys[i]}" r="4.8" fill="var(--accent)" stroke="var(--paper-card)" stroke-width="1.7"/>`).join('');
    svg.innerHTML = `
      ${vGuides}
      <line x1="28" y1="${padY}" x2="${w - 8}" y2="${padY}" stroke="var(--rule)" stroke-dasharray="2 4"/>
      <line x1="28" y1="${h / 2}" x2="${w - 8}" y2="${h / 2}" stroke="var(--rule-strong)" stroke-dasharray="4 4"/>
      <line x1="28" y1="${h - padY}" x2="${w - 8}" y2="${h - padY}" stroke="var(--rule)" stroke-dasharray="2 4"/>
      <text x="6" y="${padY + 3}" class="eq-axis-txt">+6</text>
      <text x="12" y="${h / 2 + 3}" class="eq-axis-txt">0</text>
      <text x="6" y="${h - padY + 3}" class="eq-axis-txt">-6</text>
      <path d="${area}" fill="var(--accent-soft)"/>
      <path d="${path}" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linecap="round"/>
      ${dots}
    `;
  }

  function renderGestures(s) {
    const rows = s.profileMeta?.primaryGestures || [];
    const bindings = s.gestures || [];
    renderSideGestures($('gesturesLeft'), 1, rows, bindings);
    renderSideGestures($('gesturesRight'), 2, rows, bindings);
  }

  function renderSideGestures(host, dev, rows, bindings) {
    host.innerHTML = '';
    rows.forEach(r => {
      const current = bindings.find(b => b.dev === dev && b.act === r.act && b.button !== 6);
      const wrap = document.createElement('div');
      wrap.className = 'gesture-row';
      const lbl = document.createElement('label');
      lbl.textContent = r.label;
      const sel = document.createElement('select');
      sel.className = 'paper-input';
      (r.options || []).forEach(opt => {
        const o = document.createElement('option');
        o.value = opt.func;
        o.textContent = opt.label;
        if (current && current.func === opt.func) o.selected = true;
        sel.appendChild(o);
      });
      sel.disabled = !current;
      sel.addEventListener('change', () => {
        apiPost('/api/gestures', { dev, act: r.act, func: Number(sel.value) });
      });
      wrap.append(lbl, sel);
      host.appendChild(wrap);
    });
  }

  function renderFeatures(s) {
    const host = $('featureSwitchesList');
    host.innerHTML = '';
    const metas = s.profileMeta?.features || [];
    metas.forEach(m => {
      if (m.key === 'bassWave') return;
      const row = document.createElement('label');
      row.className = 'dip-row';
      const left = document.createElement('div');
      left.innerHTML = `<div class="row-title">${escapeHtml(m.title)}</div>
                        <div class="row-desc">${escapeHtml(m.description)}</div>`;
      const sw = document.createElement('span');
      sw.className = 'slide-switch';
      const inp = document.createElement('input');
      inp.type = 'checkbox';
      inp.checked = !!s.features?.[m.key];
      inp.addEventListener('change', () => {
        apiPost('/api/feature', { id: m.idNum, on: inp.checked });
      });
      sw.appendChild(inp);
      sw.insertAdjacentHTML('beforeend', '<span class="slide-track"></span>');
      row.append(left, sw);
      host.appendChild(row);
    });
  }

  function renderPairedDevices(s) {
    const host = $('pairedDevicesList');
    host.innerHTML = '';
    const devs = s.pairedDevices || [];
    const canSwitch = (s.supportedCommands || []).includes('0x0429');
    $('dualHint').textContent = canSwitch ? 'Click to switch' : 'Stored in earbuds';

    if (devs.length === 0) {
      host.innerHTML = '<div class="row-desc">Waiting for paired device list...</div>';
      return;
    }

    devs.forEach(d => {
      const row = document.createElement('div');
      row.className = 'paired-row';
      row.innerHTML = `
        <div>
          <strong>${escapeHtml(d.name || d.mac)}</strong>${d.thisHost ? '<span class="host-tag mono">THIS PC</span>' : ''}
          <div class="row-desc mono">${escapeHtml(d.mac)}</div>
        </div>
      `;
      const right = document.createElement('div');
      right.className = 'inline-row';
      const badge = document.createElement('span');
      badge.className = `paired-status mono ${d.connected ? 'on' : 'off'}`;
      badge.textContent = d.connected ? 'ACTIVE' : 'STANDBY';
      right.appendChild(badge);
      if (canSwitch && !d.thisHost) {
        const btn = document.createElement('button');
        btn.className = 'paper-btn btn-sm';
        btn.textContent = d.connected ? 'Disconnect' : 'Connect';
        btn.addEventListener('click', () => apiPost('/api/dual/connect', { mac: d.mac, connect: !d.connected }));
        right.appendChild(btn);
      }
      row.appendChild(right);
      host.appendChild(row);
    });
  }

  async function loadAudioSessions(quiet = true) {
    try {
      const res = await fetch('/api/audio/sessions');
      if (!res.ok) return;
      const data = await res.json();
      renderAudioSessions(data);
    } catch (err) {
      if (!quiet) toast(err.message, true);
    }
  }

  function renderAudioSessions(resp) {
    if (!resp) return;
    if ($('audioEndpointBadge')) $('audioEndpointBadge').textContent = resp.deviceName || 'Default Output';

    const leftLane = $('earLeftApps');
    const bothLane = $('earBothApps');
    const rightLane = $('earRightApps');
    const listHost = $('audioSessionsList');
    const splitBadge = $('splitterActiveBadge');
    const sessions = resp.sessions || [];

    const splitCount = sessions.filter(s => s.channelMode !== 'both').length;
    if (splitBadge) {
      splitBadge.textContent = String(splitCount);
      splitBadge.classList.toggle('hidden', splitCount === 0);
    }

    const fillLane = (el, items, emptyText) => {
      el.innerHTML = '';
      if (items.length === 0) {
        el.innerHTML = `<span class="row-desc">${escapeHtml(emptyText)}</span>`;
        return;
      }
      items.forEach(s => {
        const chip = document.createElement('span');
        chip.className = 'ear-chip';
        chip.textContent = s.displayTitle;
        el.appendChild(chip);
      });
    };

    fillLane(leftLane, sessions.filter(s => s.channelMode === 'left'), 'None');
    fillLane(bothLane, sessions.filter(s => s.channelMode === 'both'), 'None');
    fillLane(rightLane, sessions.filter(s => s.channelMode === 'right'), 'None');

    listHost.innerHTML = '';
    if (!resp.supported) {
      listHost.innerHTML = `<div class="row-desc">${escapeHtml(resp.error || 'PipeWire / PulseAudio mixer unavailable.')}</div>`;
      return;
    }
    if (sessions.length === 0) {
      listHost.innerHTML = '<div class="row-desc">No active audio apps detected. Start playback in Firefox, Spotify, mpv, or scrcpy and click Refresh Apps.</div>';
      return;
    }

    sessions.forEach(s => {
      const row = document.createElement('div');
      row.className = 'splitter-row';

      const info = document.createElement('div');
      const showMedia = s.mediaTitle &&
        s.mediaTitle.toLowerCase() !== s.processName.toLowerCase() &&
        s.mediaTitle.toLowerCase() !== s.displayTitle.toLowerCase();
      const mediaSuffix = showMedia ? ` · ${s.mediaTitle.slice(0, 42)}` : '';
      info.innerHTML = `
        <div class="splitter-app-name">${escapeHtml(s.displayTitle)}</div>
        <div class="splitter-app-meta">
          <span class="paired-status mono ${s.state === 'Active' ? 'on' : 'off'}">${escapeHtml(s.state.toUpperCase())}</span>
          <span class="mono">${escapeHtml(s.processName)} · L ${Math.round((s.leftVolume ?? 1) * 100)}% / R ${Math.round((s.rightVolume ?? 1) * 100)}%${escapeHtml(mediaSuffix)}</span>
        </div>
      `;

      const seg = document.createElement('div');
      seg.className = 'split-seg';
      [
        { mode: 'left', label: 'Left' },
        { mode: 'both', label: 'Both' },
        { mode: 'right', label: 'Right' }
      ].forEach(opt => {
        const btn = document.createElement('button');
        btn.className = 'split-btn';
        if (s.channelMode === opt.mode) {
          btn.classList.add(opt.mode === 'left' ? 'active-left' : opt.mode === 'right' ? 'active-right' : 'active-both');
        }
        btn.textContent = opt.label;
        btn.addEventListener('click', async () => {
          const r = await apiPost('/api/audio/split', {
            key: s.key,
            pid: s.processId,
            processName: s.processName,
            mode: opt.mode
          });
          if (r?.data) renderAudioSessions(r.data);
          else loadAudioSessions(true);
        });
        seg.appendChild(btn);
      });

      row.append(info, seg);
      listHost.appendChild(row);
    });
  }

  function renderPacketHistory(packets) {
    if (pausedLog) return;
    const host = $('packetLogStream');
    packets.forEach(p => {
      if (seenPacketIds.has(p.id)) return;
      seenPacketIds.add(p.id);
      appendPacketLine(host, p);
    });
    while (host.children.length > 100) host.removeChild(host.firstChild);
    host.scrollTop = host.scrollHeight;
  }

  function appendPacketLine(host, p) {
    const line = document.createElement('div');
    line.className = 'pkt-line';
    line.innerHTML = `
      <span>${escapeHtml(p.timestamp)}</span>
      <span class="${p.dir === 'TX' ? 'pkt-tx' : 'pkt-rx'}">${escapeHtml(p.dir)}</span>
      <span>${escapeHtml(p.command)}</span>
      <span class="pkt-sum">${escapeHtml(p.summary)}</span>
      <span class="pkt-hex">${escapeHtml(p.hex)}</span>
    `;
    host.appendChild(line);
  }

  async function loadBluetoothDevices() {
    try {
      const res = await fetch('/api/devices');
      const devs = await res.json();
      const sel = $('btDeviceSelect');
      sel.innerHTML = '';
      devs.forEach(d => {
        const o = document.createElement('option');
        o.value = d.mac;
        o.textContent = `${d.name} (${d.mac})${d.connected ? ' • Connected' : ''}`;
        if (state?.deviceMac === d.mac || (!state?.deviceMac && d.hasVendorService)) o.selected = true;
        sel.appendChild(o);
      });
    } catch { }
  }

  function wireEvents() {
    document.querySelectorAll('.index-tab[data-tab]').forEach(btn => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });
    document.querySelectorAll('[data-jump-tab]').forEach(btn => {
      btn.addEventListener('click', () => switchTab(btn.dataset.jumpTab));
    });

    $('btnColorMode').addEventListener('click', () => {
      prefs.colorMode = prefs.colorMode === 'dark' ? 'light' : 'dark';
      savePrefs();
      applyPrefs();
    });

    document.querySelectorAll('[data-colorway]').forEach(btn => {
      btn.addEventListener('click', () => {
        prefs.colorway = btn.dataset.colorway;
        savePrefs();
        applyPrefs();
      });
    });

    $('btnRefresh').addEventListener('click', () => apiPost('/api/refresh'));
    $('btnConnectToggle').addEventListener('click', () => {
      apiPost(state?.connected || state?.connecting ? '/api/disconnect' : '/api/connect');
    });
    $('btnDismissAlert').addEventListener('click', () => $('alertBanner').classList.add('hidden'));

    $('btnFindBuds').addEventListener('click', () => {
      const next = !state?.findRingActive;
      if (next && (state?.leftWearLabel === 'In Ear' || state?.rightWearLabel === 'In Ear')) {
        if (!confirm('An earbud appears to be in your ear. Ringing is loud — continue?')) return;
      }
      apiPost('/api/find', { on: next });
    });

    $('btnFitTest').addEventListener('click', () => apiPost('/api/fit-test', { on: true }));

    document.querySelectorAll('[data-anc]').forEach(btn => {
      btn.addEventListener('click', () => apiPost('/api/anc', { mode: btn.dataset.anc }));
    });

    $('holdCycleChecks').addEventListener('change', () => {
      const checked = Array.from($('holdCycleChecks').querySelectorAll('input:checked')).map(i => i.value);
      if (checked.length < 2) {
        toast('Select at least 2 modes for Touch & Hold.', true);
        renderState(state);
        return;
      }
      apiPost('/api/anc-hold', { modes: checked });
    });

    document.querySelectorAll('[data-eq-id]').forEach(btn => {
      btn.addEventListener('click', () => apiPost('/api/eq/preset', { id: Number(btn.dataset.eqId) }));
    });

    const bwSlider = $('bassWaveSlider');
    bwSlider.addEventListener('input', () => updateBassVisuals(Number(bwSlider.value)));
    bwSlider.addEventListener('change', () => apiPost('/api/basswave', { level: Number(bwSlider.value) }));
    $('toggleBassWaveOn').addEventListener('change', (e) => apiPost('/api/feature', { id: 0x1D, on: e.target.checked }));

    $('quickGameToggle').addEventListener('change', (e) => apiPost('/api/feature', { id: 0x06, on: e.target.checked }));
    $('quickDualToggle').addEventListener('change', (e) => apiPost('/api/feature', { id: 0x11, on: e.target.checked }));

    $('btnNewCustomEq').addEventListener('click', () => {
      editorDirty = true;
      editingCustomId = 0;
      $('eqEditName').value = `Custom ${(state?.customEqs?.length || 0) + 1}`;
      editorGains = [0, 0, 0, 0, 0, 0];
      $('btnDeleteCustomEq').classList.add('hidden');
      renderEqEditor();
    });
    $('btnResetEqFlat').addEventListener('click', () => {
      editorDirty = true;
      editorGains = [0, 0, 0, 0, 0, 0];
      renderEqEditor();
    });
    $('btnApplyCustomEq').addEventListener('click', () => {
      editorDirty = false;
      const name = $('eqEditName').value.trim() || 'Custom';
      const action = editingCustomId === 0 ? 'create' : 'save';
      if (action === 'create') awaitingCreate = true;
      apiPost('/api/eq/custom', { action, id: editingCustomId, name, gains: editorGains });
    });
    $('btnDeleteCustomEq').addEventListener('click', () => {
      if (editingCustomId === 0) return;
      editorDirty = false;
      apiPost('/api/eq/custom', { action: 'delete', id: editingCustomId, name: $('eqEditName').value.trim() || 'Custom', gains: editorGains });
      editingCustomId = 0;
    });

    $('btnSwitchTarget').addEventListener('click', () => {
      const mac = $('btDeviceSelect').value;
      if (mac) apiPost('/api/connect', { mac });
    });

    document.querySelectorAll('[data-stage-mode]').forEach(btn => {
      btn.addEventListener('click', () => {
        motionStage?.setMode(btn.dataset.stageMode);
        switchTab('overview');
      });
    });

    $('btnRefreshAudio').addEventListener('click', () => loadAudioSessions(false));
    $('btnResetAudioSplit').addEventListener('click', async () => {
      const r = await apiPost('/api/audio/reset', {});
      if (r?.data) renderAudioSessions(r.data);
      else loadAudioSessions(true);
    });

    $('chkPauseLog').addEventListener('change', (e) => { pausedLog = e.target.checked; });
    $('btnClearLog').addEventListener('click', () => { $('packetLogStream').innerHTML = ''; });
    document.querySelectorAll('[data-raw-cmd]').forEach(btn => {
      btn.addEventListener('click', () => apiPost('/api/raw', { cmd: btn.dataset.rawCmd, payloadHex: btn.dataset.rawPay }));
    });
    $('rawSendForm').addEventListener('submit', (e) => {
      e.preventDefault();
      apiPost('/api/raw', { cmd: $('rawCmdInput').value, payloadHex: $('rawPayloadInput').value });
    });

    document.addEventListener('keydown', (e) => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
      if (e.key === '1') apiPost('/api/anc', { mode: 'anc_deep' });
      else if (e.key === '2') apiPost('/api/anc', { mode: 'transparency' });
      else if (e.key === '3') apiPost('/api/anc', { mode: 'off' });
      else if (e.key.toLowerCase() === 'g' && state) apiPost('/api/feature', { id: 0x06, on: !state.features?.gameMode });
      else if (e.key.toLowerCase() === 'r') apiPost('/api/refresh');
    });
  }

  function connectWebSocket() {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}/ws`);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'state') renderState(msg.data);
        else if (msg.type === 'packet' && !pausedLog) {
          if (!seenPacketIds.has(msg.data.id)) {
            seenPacketIds.add(msg.data.id);
            const host = $('packetLogStream');
            appendPacketLine(host, msg.data);
            while (host.children.length > 100) host.removeChild(host.firstChild);
            host.scrollTop = host.scrollHeight;
          }
        }
      } catch { }
    };
    ws.onclose = () => setTimeout(connectWebSocket, 1500);
  }

  function escapeHtml(str) {
    return String(str ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  initRotaryKnob();
  initEqEditor();
  applyPrefs();
  wireEvents();
  connectWebSocket();
  loadAudioSessions(true);
  setInterval(() => {
    if (!document.hidden && prefs.activeTab === 'splitter') {
      loadAudioSessions(true);
    }
  }, 5000);
})();
