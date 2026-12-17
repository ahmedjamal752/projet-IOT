/* ==========================================================================
   ThermoPulse IoT — Interactive Telemetry, Charts & Hardware Controller
   Guided by ui-ux-pro-max + iot-dashboard-design (zero backend logic changes)
   ========================================================================== */

(function () {
    'use strict';

    /* ----------------------------------------------------------------------
       1. Helpers: CSRF, CSS Tokens, A11y Announcer, Toast Stack
       ---------------------------------------------------------------------- */
    function getCookie(name) {
        if (!document.cookie) return null;
        const parts = document.cookie.split(';');
        for (let i = 0; i < parts.length; i++) {
            const c = parts[i].trim();
            if (c.startsWith(name + '=')) {
                return decodeURIComponent(c.substring(name.length + 1));
            }
        }
        return null;
    }

    function getCsrfToken() {
        const cookieToken = getCookie('csrftoken');
        if (cookieToken) return cookieToken;
        const hidden = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return hidden ? hidden.value : '';
    }

    function cssVar(name, fallback) {
        const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        return val || fallback;
    }

    function announceStatus(text) {
        const el = document.getElementById('tpA11yStatus');
        if (!el) return;
        el.textContent = '';
        window.requestAnimationFrame(() => {
            el.textContent = text;
        });
    }

    function showToast(message, type) {
        const stack = document.getElementById('tpToastStack');
        if (!stack) return;

        const kind = type || 'info';
        const iconMap = {
            success: 'fa-circle-check text-success',
            danger: 'fa-circle-exclamation text-danger',
            info: 'fa-circle-info text-info'
        };

        const toast = document.createElement('div');
        toast.className = `tp-toast is-${kind}`;
        toast.setAttribute('role', 'status');

        const icon = document.createElement('i');
        icon.className = `fa-solid ${iconMap[kind] || iconMap.info} mt-1`;
        icon.setAttribute('aria-hidden', 'true');

        const body = document.createElement('div');
        body.className = 'flex-grow-1';
        body.textContent = message;

        const closeBtn = document.createElement('button');
        closeBtn.type = 'button';
        closeBtn.className = 'btn-close btn-close-white btn-sm';
        closeBtn.setAttribute('aria-label', 'Fermer');
        closeBtn.addEventListener('click', () => toast.remove());

        toast.append(icon, body, closeBtn);
        stack.appendChild(toast);

        window.setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(6px)';
            toast.style.transition = 'all 180ms ease';
            window.setTimeout(() => toast.remove(), 200);
        }, 4000);
    }

    window.tpShowToast = showToast;

    /* ----------------------------------------------------------------------
       2. Dark / Light Theme Switcher (persisted in localStorage)
       ---------------------------------------------------------------------- */
    const themeListeners = [];

    function applyThemeUI(theme) {
        const icon = document.getElementById('tpThemeIcon');
        const label = document.getElementById('tpThemeLabel');
        const isDark = theme === 'dark';
        if (icon) {
            icon.className = isDark ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
        }
        if (label) {
            label.textContent = isDark ? 'Clair' : 'Sombre';
        }
    }

    function initThemeToggle() {
        const btn = document.getElementById('tpThemeToggle');
        const current = document.documentElement.getAttribute('data-theme') || 'dark';
        applyThemeUI(current);

        if (!btn) return;
        btn.addEventListener('click', () => {
            const active = document.documentElement.getAttribute('data-theme') || 'dark';
            const next = active === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', next);
            try {
                localStorage.setItem('tp-theme', next);
            } catch (_) {}
            applyThemeUI(next);
            themeListeners.forEach((fn) => fn(next));
            announceStatus(next === 'dark' ? 'Thème sombre activé' : 'Thème clair activé');
        });
    }

    /* ----------------------------------------------------------------------
       3. Responsive Sidebar Drawer & Refresh Button
       ---------------------------------------------------------------------- */
    function initSidebarDrawer() {
        const sidebar = document.getElementById('tpSidebar');
        const backdrop = document.getElementById('tpSidebarBackdrop');
        const toggleBtn = document.getElementById('tpMenuToggle');
        const closeBtn = document.getElementById('tpSidebarClose');
        const refreshBtn = document.getElementById('tpRefreshBtn');

        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => window.location.reload());
        }

        if (!sidebar) return;

        function closeDrawer() {
            sidebar.classList.remove('open');
            if (backdrop) backdrop.classList.remove('show');
            if (toggleBtn) toggleBtn.setAttribute('aria-expanded', 'false');
        }

        function openDrawer() {
            sidebar.classList.add('open');
            if (backdrop) backdrop.classList.add('show');
            if (toggleBtn) toggleBtn.setAttribute('aria-expanded', 'true');
        }

        if (toggleBtn) toggleBtn.addEventListener('click', openDrawer);
        if (closeBtn) closeBtn.addEventListener('click', closeDrawer);
        if (backdrop) backdrop.addEventListener('click', closeDrawer);

        sidebar.querySelectorAll('a[href^="#"]').forEach((link) => {
            link.addEventListener('click', () => {
                if (window.innerWidth < 992) closeDrawer();
            });
        });

        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeDrawer();
        });
    }

    /* ----------------------------------------------------------------------
       4. One-Click Copy for MQTT Broker & Topics
       ---------------------------------------------------------------------- */
    function initCopyButtons() {
        document.querySelectorAll('[data-copy-text]').forEach((btn) => {
            btn.addEventListener('click', async () => {
                const text = btn.getAttribute('data-copy-text') || '';
                if (!text) return;
                try {
                    await navigator.clipboard.writeText(text);
                    const icon = btn.querySelector('i');
                    if (icon) {
                        const prev = icon.className;
                        icon.className = 'fa-solid fa-check text-success';
                        window.setTimeout(() => { icon.className = prev; }, 1400);
                    }
                    showToast(`Copié : ${text}`, 'info');
                } catch (_) {
                    showToast('Copie impossible dans ce navigateur.', 'danger');
                }
            });
        });
    }

    /* ----------------------------------------------------------------------
       5. Precision Thermal Range Gauge & Humidity Bar
       ---------------------------------------------------------------------- */
    function updateThermalGauge(temp, min, max) {
        const needle = document.getElementById('tpGaugeNeedle');
        if (!needle || Number.isNaN(temp) || Number.isNaN(min) || Number.isNaN(max)) return;

        const span = Math.max(1, max - min);
        const lowBound = min - span * 0.65;
        const highBound = max + span * 0.65;
        let pct = ((temp - lowBound) / (highBound - lowBound)) * 100;
        pct = Math.max(3, Math.min(97, pct));
        needle.style.left = pct.toFixed(1) + '%';
    }

    function updateHumidityBar(hum) {
        const fill = document.getElementById('tpHumBarFill');
        if (!fill || Number.isNaN(hum)) return;
        const pct = Math.max(0, Math.min(100, hum));
        fill.style.width = pct.toFixed(1) + '%';
    }

    function initInstrumentGauges() {
        const tempEl = document.getElementById('kpiTempValue');
        const humEl = document.getElementById('kpiHumValue');

        if (tempEl) {
            const temp = parseFloat(String(tempEl.dataset.temp || '').replace(',', '.'));
            const min = parseFloat(String(tempEl.dataset.min || '').replace(',', '.'));
            const max = parseFloat(String(tempEl.dataset.max || '').replace(',', '.'));
            if (!Number.isNaN(temp)) updateThermalGauge(temp, min, max);
        }
        if (humEl) {
            const hum = parseFloat(String(humEl.dataset.hum || '').replace(',', '.'));
            if (!Number.isNaN(hum)) updateHumidityBar(hum);
        }
    }

    /* ----------------------------------------------------------------------
       6. Tactile MQTT LED Actuator Control
       ---------------------------------------------------------------------- */
    function updateLedUI(state) {
        const isOn = state === 'ON';
        const lamp = document.getElementById('ledIconWrapper');
        const badge = document.getElementById('ledStateBadge');
        const btnOn = document.getElementById('btnLedOn');
        const btnOff = document.getElementById('btnLedOff');

        if (lamp) {
            lamp.classList.toggle('is-on', isOn);
            lamp.classList.toggle('is-off', !isOn);
        }
        if (badge) {
            badge.className = isOn ? 'tp-chip solid-warn' : 'tp-chip neutral';
            badge.innerHTML = isOn
                ? '<i class="fa-solid fa-bolt" aria-hidden="true"></i> ALLUMÉE (ON)'
                : '<i class="fa-regular fa-circle" aria-hidden="true"></i> ÉTEINTE (OFF)';
        }
        if (btnOn) {
            btnOn.classList.toggle('is-active', isOn);
            btnOn.setAttribute('aria-pressed', String(isOn));
        }
        if (btnOff) {
            btnOff.classList.toggle('is-active', !isOn);
            btnOff.setAttribute('aria-pressed', String(!isOn));
        }
    }

    window.sendLedCommand = async function (state) {
        const btnOn = document.getElementById('btnLedOn');
        const btnOff = document.getElementById('btnLedOff');
        const feedback = document.getElementById('ledFeedback');
        const panel = document.getElementById('ledControlPanel');
        const deviceId = panel ? (panel.dataset.deviceId || 'esp8266-001') : 'esp8266-001';

        const activeBtn = state === 'ON' ? btnOn : btnOff;
        const originalHtml = activeBtn ? activeBtn.innerHTML : '';

        if (btnOn) btnOn.disabled = true;
        if (btnOff) btnOff.disabled = true;
        if (activeBtn) {
            activeBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Envoi...';
        }

        try {
            const res = await fetch('/api/led/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken(),
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json'
                },
                body: JSON.stringify({ state: state, device_id: deviceId })
            });

            const data = await res.json();
            if (res.ok && data.ok) {
                updateLedUI(data.state);
                if (feedback) {
                    feedback.className = 'small mt-2 fw-medium';
                    feedback.style.color = 'var(--signal-ok-text)';
                    feedback.textContent = data.message;
                }
                showToast(data.message, 'success');
                announceStatus(`LED ${data.state}`);
            } else {
                const msg = data.message || 'Échec de publication MQTT.';
                if (feedback) {
                    feedback.className = 'small mt-2 fw-medium';
                    feedback.style.color = 'var(--signal-alert-text)';
                    feedback.textContent = msg;
                }
                showToast(msg, 'danger');
            }
        } catch (err) {
            const msg = 'Erreur réseau : ' + err.message;
            if (feedback) {
                feedback.className = 'small mt-2 fw-medium';
                feedback.style.color = 'var(--signal-alert-text)';
                feedback.textContent = msg;
            }
            showToast(msg, 'danger');
        } finally {
            if (activeBtn) activeBtn.innerHTML = originalHtml;
            if (btnOn) btnOn.disabled = false;
            if (btnOff) btnOff.disabled = false;
        }
    };

    function initLedButtons() {
        document.querySelectorAll('[data-led-cmd]').forEach((btn) => {
            btn.addEventListener('click', () => {
                const cmd = btn.getAttribute('data-led-cmd');
                if (cmd) window.sendLedCommand(cmd);
            });
        });
    }

    /* ----------------------------------------------------------------------
       7. Theme-Aware & Live-Streaming Chart.js Engine (Anomaly Markers)
       ---------------------------------------------------------------------- */
    const chartState = {
        labels: [],
        temps: [],
        hums: [],
        tempMin: 20,
        tempMax: 30,
        selectedDate: '',
        windowSize: 'all',
        tempChart: null,
        humChart: null,
        lastLiveIso: null
    };

    function getWindowSlice() {
        const len = chartState.labels.length;
        if (chartState.windowSize === 'all') {
            return {
                labels: chartState.labels.slice(),
                temps: chartState.temps.slice(),
                hums: chartState.hums.slice()
            };
        }
        const n = parseInt(chartState.windowSize, 10) || len;
        const start = Math.max(0, len - n);
        return {
            labels: chartState.labels.slice(start),
            temps: chartState.temps.slice(start),
            hums: chartState.hums.slice(start)
        };
    }

    function updateEmptyChartOverlays() {
        const empty = chartState.labels.length === 0;
        const tEmpty = document.getElementById('tempChartEmpty');
        const hEmpty = document.getElementById('humChartEmpty');
        if (tEmpty) tEmpty.classList.toggle('d-none', !empty);
        if (hEmpty) hEmpty.classList.toggle('d-none', !empty);
    }

    function buildChartColors() {
        return {
            grid: cssVar('--chart-grid', 'rgba(148, 163, 184, 0.14)'),
            tick: cssVar('--chart-tick', '#94a3b8'),
            tooltipBg: cssVar('--chart-tooltip-bg', '#0b1120'),
            tooltipText: cssVar('--chart-tooltip-text', '#f8fafc'),
            tempLine: cssVar('--chart-temp-line', '#f97316'),
            tempFill: cssVar('--chart-temp-fill', 'rgba(249, 115, 22, 0.16)'),
            tempAnomaly: cssVar('--chart-temp-anomaly', '#ef4444'),
            humLine: cssVar('--chart-hum-line', '#38bdf8'),
            humFill: cssVar('--chart-hum-fill', 'rgba(56, 189, 248, 0.16)'),
            okLine: cssVar('--signal-ok', '#22c55e')
        };
    }

    function renderOrUpdateCharts(recreate) {
        if (typeof window.Chart === 'undefined') return;
        const tempCanvas = document.getElementById('temperatureChart');
        const humCanvas = document.getElementById('humidityChart');
        if (!tempCanvas || !humCanvas) return;

        updateEmptyChartOverlays();
        const slice = getWindowSlice();
        const colors = buildChartColors();
        const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

        // Distinct anomaly marker styling (ui-ux-pro-max Anomaly Detection rule)
        const pointColors = slice.temps.map((t) => {
            if (t === null || t === undefined) return colors.tempLine;
            return (t < chartState.tempMin || t > chartState.tempMax) ? colors.tempAnomaly : colors.tempLine;
        });
        const pointRadii = slice.temps.map((t) => {
            if (t === null || t === undefined) return 0;
            if (t < chartState.tempMin || t > chartState.tempMax) return 5.5;
            return slice.labels.length > 40 ? 2 : 3;
        });
        const pointStyles = slice.temps.map((t) => {
            if (t === null || t === undefined) return 'circle';
            return (t < chartState.tempMin || t > chartState.tempMax) ? 'rectRot' : 'circle';
        });

        if (recreate) {
            if (chartState.tempChart) { chartState.tempChart.destroy(); chartState.tempChart = null; }
            if (chartState.humChart) { chartState.humChart.destroy(); chartState.humChart = null; }
        }

        if (chartState.tempChart && chartState.humChart) {
            const tc = chartState.tempChart;
            tc.data.labels = slice.labels;
            tc.data.datasets[0].data = slice.temps;
            tc.data.datasets[0].pointBackgroundColor = pointColors;
            tc.data.datasets[0].pointBorderColor = pointColors;
            tc.data.datasets[0].pointRadius = pointRadii;
            tc.data.datasets[0].pointStyle = pointStyles;
            tc.data.datasets[1].data = slice.labels.map(() => chartState.tempMax);
            tc.data.datasets[2].data = slice.labels.map(() => chartState.tempMin);
            tc.update(reducedMotion ? 'none' : undefined);

            const hc = chartState.humChart;
            hc.data.labels = slice.labels;
            hc.data.datasets[0].data = slice.hums;
            hc.data.datasets[0].pointRadius = slice.labels.length > 40 ? 2 : 3;
            hc.update(reducedMotion ? 'none' : undefined);
            return;
        }

        window.Chart.defaults.font.family = "'Fira Sans', -apple-system, sans-serif";
        window.Chart.defaults.color = colors.tick;

        const ctxTemp = tempCanvas.getContext('2d');
        const tempGrad = ctxTemp.createLinearGradient(0, 0, 0, 260);
        tempGrad.addColorStop(0, colors.tempFill);
        tempGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');

        chartState.tempChart = new window.Chart(ctxTemp, {
            type: 'line',
            data: {
                labels: slice.labels,
                datasets: [
                    {
                        label: 'Température (°C)',
                        data: slice.temps,
                        borderColor: colors.tempLine,
                        backgroundColor: tempGrad,
                        tension: 0.32,
                        borderWidth: 2.2,
                        pointRadius: pointRadii,
                        pointHoverRadius: 6.5,
                        pointBackgroundColor: pointColors,
                        pointBorderColor: pointColors,
                        pointStyle: pointStyles,
                        fill: true
                    },
                    {
                        label: `Seuil Max (${chartState.tempMax}°C)`,
                        data: slice.labels.map(() => chartState.tempMax),
                        borderColor: 'rgba(239, 68, 68, 0.55)',
                        borderDash: [5, 5],
                        borderWidth: 1.3,
                        pointRadius: 0,
                        fill: false
                    },
                    {
                        label: `Seuil Min (${chartState.tempMin}°C)`,
                        data: slice.labels.map(() => chartState.tempMin),
                        borderColor: 'rgba(56, 189, 248, 0.55)',
                        borderDash: [5, 5],
                        borderWidth: 1.3,
                        pointRadius: 0,
                        fill: false
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: reducedMotion ? false : { duration: 280 },
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: {
                        position: 'top',
                        align: 'end',
                        labels: { boxWidth: 10, usePointStyle: true, color: colors.tick, font: { size: 11, weight: '600' } }
                    },
                    tooltip: {
                        backgroundColor: colors.tooltipBg,
                        titleColor: colors.tooltipText,
                        bodyColor: colors.tooltipText,
                        borderColor: colors.grid,
                        borderWidth: 1,
                        padding: 10,
                        cornerRadius: 8,
                        titleFont: { family: "'Fira Code', monospace" },
                        bodyFont: { family: "'Fira Code', monospace" }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { maxTicksLimit: 8, color: colors.tick, font: { family: "'Fira Code', monospace", size: 10 } }
                    },
                    y: {
                        grid: { color: colors.grid },
                        ticks: { color: colors.tick, font: { family: "'Fira Code', monospace", size: 10 } }
                    }
                }
            }
        });

        const ctxHum = humCanvas.getContext('2d');
        const humGrad = ctxHum.createLinearGradient(0, 0, 0, 260);
        humGrad.addColorStop(0, colors.humFill);
        humGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');

        chartState.humChart = new window.Chart(ctxHum, {
            type: 'line',
            data: {
                labels: slice.labels,
                datasets: [{
                    label: 'Humidité (%)',
                    data: slice.hums,
                    borderColor: colors.humLine,
                    backgroundColor: humGrad,
                    tension: 0.32,
                    borderWidth: 2.2,
                    pointRadius: slice.labels.length > 40 ? 2 : 3,
                    pointHoverRadius: 6,
                    pointBackgroundColor: colors.humLine,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: reducedMotion ? false : { duration: 280 },
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: {
                        position: 'top',
                        align: 'end',
                        labels: { boxWidth: 10, usePointStyle: true, color: colors.tick, font: { size: 11, weight: '600' } }
                    },
                    tooltip: {
                        backgroundColor: colors.tooltipBg,
                        titleColor: colors.tooltipText,
                        bodyColor: colors.tooltipText,
                        borderColor: colors.grid,
                        borderWidth: 1,
                        padding: 10,
                        cornerRadius: 8,
                        titleFont: { family: "'Fira Code', monospace" },
                        bodyFont: { family: "'Fira Code', monospace" }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { maxTicksLimit: 8, color: colors.tick, font: { family: "'Fira Code', monospace", size: 10 } }
                    },
                    y: {
                        min: 0,
                        max: 100,
                        grid: { color: colors.grid },
                        ticks: { color: colors.tick, font: { family: "'Fira Code', monospace", size: 10 } }
                    }
                }
            }
        });
    }

    function initCharts() {
        const payloadEl = document.getElementById('tpChartPayload');
        if (!payloadEl) return;

        try {
            const payload = JSON.parse(payloadEl.textContent);
            chartState.labels = Array.isArray(payload.labels) ? payload.labels : [];
            chartState.temps = Array.isArray(payload.temps) ? payload.temps : [];
            chartState.hums = Array.isArray(payload.hums) ? payload.hums : [];
            chartState.tempMin = parseFloat(String(payload.tempMin).replace(',', '.')) || 20;
            chartState.tempMax = parseFloat(String(payload.tempMax).replace(',', '.')) || 30;
            chartState.selectedDate = payload.selectedDate || '';
        } catch (_) {
            return;
        }

        renderOrUpdateCharts(true);

        themeListeners.push(() => {
            renderOrUpdateCharts(true);
        });

        const winGroup = document.querySelector('[data-chart-window]');
        if (winGroup) {
            const buttons = winGroup.querySelectorAll('[data-window]');
            buttons.forEach((btn) => {
                btn.addEventListener('click', () => {
                    buttons.forEach((b) => b.classList.remove('active'));
                    btn.classList.add('active');
                    chartState.windowSize = btn.getAttribute('data-window') || 'all';
                    renderOrUpdateCharts(false);
                });
            });
        }
    }

    function appendLiveChartPoint(data) {
        if (!data || !data.dt || data.temp === null || data.temp === undefined) return;
        if (chartState.lastLiveIso === data.dt) return;

        const dtObj = new Date(data.dt);
        if (Number.isNaN(dtObj.getTime())) return;

        // Si une nouvelle mesure arrive pour une date plus récente (ex: aujourd'hui), bascule le graphique en direct
        const apiDateUtc = dtObj.toISOString().slice(0, 10);
        if (chartState.selectedDate && apiDateUtc > chartState.selectedDate) {
            chartState.selectedDate = apiDateUtc;
            chartState.labels = [];
            chartState.temps = [];
            chartState.hums = [];
        } else if (chartState.selectedDate && apiDateUtc !== chartState.selectedDate) {
            return;
        }

        const hh = String(dtObj.getUTCHours()).padStart(2, '0');
        const mm = String(dtObj.getUTCMinutes()).padStart(2, '0');
        const ss = String(dtObj.getUTCSeconds()).padStart(2, '0');
        const label = `${hh}:${mm}:${ss}`;

        chartState.lastLiveIso = data.dt;
        if (chartState.labels[chartState.labels.length - 1] === label) return;

        chartState.labels.push(label);
        chartState.temps.push(Number(Number(data.temp).toFixed(1)));
        chartState.hums.push(data.hum !== null && data.hum !== undefined ? Number(Number(data.hum).toFixed(1)) : null);

        if (chartState.labels.length > 120) {
            chartState.labels.shift();
            chartState.temps.shift();
            chartState.hums.shift();
        }
        renderOrUpdateCharts(false);
    }

    /* ----------------------------------------------------------------------
       8. Live Telemetry Sync (/api/dashboard-data/)
       ---------------------------------------------------------------------- */
    function updateSignalAndIncidentUI(data) {
        const isDelayed = Boolean(data.is_delayed);
        const signalDot = document.getElementById('signalStatusDot');
        const signalText = document.getElementById('signalStatusText');
        const freshnessText = document.getElementById('freshnessText');
        const sideDot = document.getElementById('sidebarNodeDot');
        const sideText = document.getElementById('sidebarNodeText');
        const sideBadge = document.getElementById('sidebarNodeBadge');

        if (signalDot) signalDot.className = `tp-status-dot ${isDelayed ? 'delayed' : 'online'}`;
        if (sideDot) sideDot.className = `tp-status-dot ${isDelayed ? 'delayed' : 'online'}`;
        if (sideText) sideText.textContent = isDelayed ? 'RETARD' : 'EN LIGNE';
        if (sideBadge) sideBadge.className = `tp-node-status-text ${isDelayed ? 'is-delayed' : 'is-online'}`;

        if (signalText) {
            if (isDelayed && data.minutes_since !== null) {
                signalText.textContent = `Retard signal (${data.minutes_since} min)`;
            } else if (data.dt) {
                const t = new Date(data.dt);
                const hh = String(t.getUTCHours()).padStart(2, '0');
                const mm = String(t.getUTCMinutes()).padStart(2, '0');
                const ss = String(t.getUTCSeconds()).padStart(2, '0');
                signalText.textContent = `Signal actif · ${hh}:${mm}:${ss}`;
            }
        }

        if (freshnessText && data.minutes_since !== null && data.minutes_since !== undefined) {
            freshnessText.textContent = isDelayed
                ? `Retard critique : dernière donnée reçue il y a ${data.minutes_since} min (> 20 min max)`
                : `Donnée conforme reçue il y a ${data.minutes_since} min`;
        }

        // Active Incident Banner, KPI Card & Sidebar Counter
        const inc = data.active_incident;
        const banner = document.getElementById('liveIncidentBanner');
        const bannerTitle = document.getElementById('bannerIncidentTitle');
        const bannerMeta = document.getElementById('bannerIncidentMeta');
        const sideCount = document.getElementById('sidebarIncidentCount');
        const kpiCard = document.getElementById('kpiIncidentCard');
        const kpiVal = document.getElementById('kpiIncidentValue');
        const kpiNote = document.getElementById('kpiIncidentNote');

        const openCount = typeof data.open_incidents_count === 'number' ? data.open_incidents_count : (inc ? 1 : 0);
        if (inc) {
            if (banner) banner.classList.remove('d-none');
            if (bannerTitle) bannerTitle.textContent = `Incident #${inc.id} — ${inc.compteur_alertes} alerte(s)`;
            if (bannerMeta) bannerMeta.textContent = `Max ${Number(inc.temp_max).toFixed(1)}°C · Durée ${inc.duree}`;
            if (sideCount) {
                sideCount.textContent = String(openCount);
                sideCount.classList.remove('d-none');
            }
            if (kpiCard) kpiCard.classList.add('is-incident');
            if (kpiVal) {
                kpiVal.textContent = String(openCount);
                kpiVal.style.color = 'var(--signal-alert-text)';
            }
            if (kpiNote) {
                kpiNote.innerHTML = `<span>Incident #${inc.id} en cours</span><a href="/incidents/" class="fw-semibold text-decoration-none" style="color: var(--signal-alert-text);">Acquitter &rarr;</a>`;
            }
        } else {
            if (banner) banner.classList.add('d-none');
            if (sideCount) sideCount.classList.add('d-none');
            if (kpiCard) kpiCard.classList.remove('is-incident');
            if (kpiVal) {
                kpiVal.textContent = '0';
                kpiVal.style.color = 'var(--signal-ok-text)';
            }
            if (kpiNote) {
                kpiNote.innerHTML = '<span>Aucune anomalie en cours</span>';
            }
        }
    }

    function initLiveTelemetry() {
        const liveToggle = document.getElementById('tpLiveToggle');
        const liveLabel = document.getElementById('tpLiveLabel');
        const tempEl = document.getElementById('kpiTempValue');
        const humEl = document.getElementById('kpiHumValue');
        const tempBadge = document.getElementById('kpiTempBadge');
        const lastSyncEl = document.getElementById('tpLastSyncTime');

        if (!tempEl && !humEl) return;

        let isLive = true;

        if (liveToggle) {
            liveToggle.addEventListener('click', () => {
                isLive = !isLive;
                liveToggle.classList.toggle('paused', !isLive);
                liveToggle.setAttribute('aria-pressed', String(isLive));
                if (liveLabel) liveLabel.textContent = isLive ? 'LIVE · 10s' : 'PAUSE';
                showToast(
                    isLive ? 'Télémétrie temps réel activée (10s).' : 'Télémétrie temps réel mise en pause.',
                    'info'
                );
                announceStatus(isLive ? 'Télémétrie en direct activée' : 'Télémétrie en pause');
            });
        }

        async function poll() {
            if (!isLive || document.hidden) return;
            try {
                const res = await fetch('/api/dashboard-data/', { headers: { 'Accept': 'application/json' } });
                if (!res.ok) return;
                const data = await res.json();

                if (data.led_state) updateLedUI(data.led_state);
                updateSignalAndIncidentUI(data);

                if (data.temp !== null && data.temp !== undefined && tempEl) {
                    const numTemp = Number(data.temp);
                    const formatted = numTemp.toFixed(1);
                    const isNormal = Boolean(data.is_normal);
                    if (tempEl.textContent.trim() !== formatted) {
                        tempEl.textContent = formatted;
                        tempEl.classList.remove('tp-flash-update');
                        void tempEl.offsetWidth;
                        tempEl.classList.add('tp-flash-update');
                    }
                    tempEl.className = `tp-big-number ${isNormal ? 'is-ok' : 'is-alert'}`;
                    const min = parseFloat(String(tempEl.dataset.min || '').replace(',', '.'));
                    const max = parseFloat(String(tempEl.dataset.max || '').replace(',', '.'));
                    updateThermalGauge(numTemp, min, max);

                    if (tempBadge) {
                        tempBadge.className = isNormal ? 'tp-chip ok' : 'tp-chip alert';
                        tempBadge.innerHTML = isNormal
                            ? '<i class="fa-solid fa-check" aria-hidden="true"></i> Conforme'
                            : '<i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> Hors norme';
                    }
                }

                if (data.hum !== null && data.hum !== undefined && humEl) {
                    const numHum = Number(data.hum);
                    const formattedHum = numHum.toFixed(1);
                    if (humEl.textContent.trim() !== formattedHum) {
                        humEl.textContent = formattedHum;
                        humEl.classList.remove('tp-flash-update');
                        void humEl.offsetWidth;
                        humEl.classList.add('tp-flash-update');
                    }
                    updateHumidityBar(numHum);
                }

                appendLiveChartPoint(data);

                if (lastSyncEl) {
                    lastSyncEl.textContent = new Date().toLocaleTimeString('fr-FR');
                }
            } catch (_) {
                // Silent retry on next polling cycle
            }
        }

        if (lastSyncEl) {
            lastSyncEl.textContent = new Date().toLocaleTimeString('fr-FR');
        }
        window.setInterval(poll, 10000);
    }

    /* ----------------------------------------------------------------------
       9. Unified Table Filtering (Status + Search + Interactive 24h Heatmap)
       ---------------------------------------------------------------------- */
    function initFiltersAndHeatmap() {
        // Generic segmented filter (works for both #readingsTable and #incidentsTable)
        document.querySelectorAll('[data-filter-target]').forEach((group) => {
            const selector = group.getAttribute('data-filter-target');
            if (selector === '#readingsTable') return; // handled by combined filter below
            const rows = document.querySelectorAll(selector + ' tbody tr[data-status]');
            const btns = group.querySelectorAll('[data-filter]');

            btns.forEach((btn) => {
                btn.addEventListener('click', () => {
                    const val = btn.getAttribute('data-filter');
                    btns.forEach((b) => b.classList.remove('active'));
                    btn.classList.add('active');
                    rows.forEach((row) => {
                        row.style.display = (val === 'all' || row.getAttribute('data-status') === val) ? '' : 'none';
                    });
                });
            });
        });

        // Combined Readings Table filter (Status + Hour Heatmap + Text Search)
        const table = document.getElementById('readingsTable');
        if (!table) return;

        const rows = Array.from(table.querySelectorAll('tbody tr[data-status]'));
        const statusGroup = document.querySelector('[data-filter-target="#readingsTable"]');
        const statusBtns = statusGroup ? statusGroup.querySelectorAll('[data-filter]') : [];
        const searchInput = document.getElementById('readingsSearch');
        const hourBtns = document.querySelectorAll('[data-hour-filter]');
        const hourBadge = document.getElementById('activeHourBadge');
        const hourLabel = document.getElementById('activeHourLabel');
        const clearHourBtn = document.getElementById('clearHourFilter');
        const visibleCountEl = document.getElementById('visibleRowsCount');

        const state = { status: 'all', hour: null, query: '' };

        function applyReadingsFilter() {
            let visible = 0;
            rows.forEach((row) => {
                const matchStatus = state.status === 'all' || row.getAttribute('data-status') === state.status;
                const matchHour = !state.hour || row.getAttribute('data-hour') === state.hour;
                const matchQuery = !state.query || row.textContent.toLowerCase().includes(state.query);
                const show = matchStatus && matchHour && matchQuery;
                row.style.display = show ? '' : 'none';
                if (show) visible++;
            });

            if (visibleCountEl) visibleCountEl.textContent = String(visible);
        }

        statusBtns.forEach((btn) => {
            btn.addEventListener('click', () => {
                state.status = btn.getAttribute('data-filter') || 'all';
                statusBtns.forEach((b) => b.classList.remove('active'));
                btn.classList.add('active');
                applyReadingsFilter();
            });
        });

        if (searchInput) {
            searchInput.addEventListener('input', () => {
                state.query = searchInput.value.trim().toLowerCase();
                applyReadingsFilter();
            });
        }

        function setHourFilter(hour) {
            state.hour = state.hour === hour ? null : hour;
            hourBtns.forEach((b) => {
                const selected = b.getAttribute('data-hour-filter') === state.hour;
                b.classList.toggle('is-selected', selected);
                b.setAttribute('aria-pressed', String(selected));
            });

            if (hourBadge && hourLabel) {
                if (state.hour) {
                    const nextH = String(Number(state.hour) + 1).padStart(2, '0');
                    hourLabel.textContent = `Créneau ${state.hour}h–${nextH}h`;
                    hourBadge.classList.remove('d-none');
                } else {
                    hourBadge.classList.add('d-none');
                }
            }
            applyReadingsFilter();
        }

        hourBtns.forEach((btn) => {
            btn.addEventListener('click', () => {
                setHourFilter(btn.getAttribute('data-hour-filter'));
                const logSection = document.getElementById('logSection');
                if (state.hour && logSection) {
                    logSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            });
        });

        if (clearHourBtn) {
            clearHourBtn.addEventListener('click', () => setHourFilter(null));
        }
    }

    /* ----------------------------------------------------------------------
       10. Dynamic Deviations, Chat Modals & Form Loading Feedback
       ---------------------------------------------------------------------- */
    function initDeviations() {
        document.querySelectorAll('[data-temp-deviation]').forEach((el) => {
            const temp = parseFloat(String(el.dataset.temp || '').replace(',', '.'));
            const min = parseFloat(String(el.dataset.min || '').replace(',', '.'));
            const max = parseFloat(String(el.dataset.max || '').replace(',', '.'));
            if (Number.isNaN(temp) || Number.isNaN(min) || Number.isNaN(max)) return;

            if (temp > max) {
                el.textContent = `+${(temp - max).toFixed(1)} °C`;
                el.style.color = 'var(--signal-alert-text)';
                el.style.fontWeight = '600';
            } else if (temp < min) {
                el.textContent = `${(temp - min).toFixed(1)} °C`;
                el.style.color = 'var(--signal-hum-text)';
                el.style.fontWeight = '600';
            } else {
                el.textContent = '0.0 °C';
                el.style.color = 'var(--ink-faint)';
            }
        });
    }

    function initChatModals() {
        document.querySelectorAll('.modal').forEach((modalEl) => {
            modalEl.addEventListener('shown.bs.modal', () => {
                const thread = modalEl.querySelector('.tp-thread');
                if (thread) thread.scrollTop = thread.scrollHeight;
            });
        });
    }

    function initFormLoadingStates() {
        document.querySelectorAll('form[data-loading-form]').forEach((form) => {
            form.addEventListener('submit', () => {
                const btn = form.querySelector('button[type="submit"]');
                if (btn && !btn.disabled) {
                    btn.disabled = true;
                    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Traitement...';
                }
            });
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        initThemeToggle();
        initSidebarDrawer();
        initCopyButtons();
        initInstrumentGauges();
        initLedButtons();
        initCharts();
        initLiveTelemetry();
        initFiltersAndHeatmap();
        initDeviations();
        initChatModals();
        initFormLoadingStates();
    });
})();
