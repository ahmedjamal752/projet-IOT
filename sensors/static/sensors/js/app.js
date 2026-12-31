(function () {
    'use strict';

    function getCookie(name) {
        if (!document.cookie) return null;
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const c = cookies[i].trim();
            if (c.startsWith(name + '=')) {
                return decodeURIComponent(c.substring(name.length + 1));
            }
        }
        return null;
    }

    function getCsrfToken() {
        const fromCookie = getCookie('csrftoken');
        if (fromCookie) return fromCookie;
        const hidden = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return hidden ? hidden.value : '';
    }

    function showToast(message, tone) {
        const host = document.getElementById('ccToasts');
        if (!host) return;

        const el = document.createElement('div');
        el.className = 'cc-toast' + (tone ? ' is-' + tone : '');
        el.setAttribute('role', 'status');
        el.textContent = message;
        host.appendChild(el);

        window.setTimeout(() => {
            el.style.opacity = '0';
            el.style.transition = 'opacity 160ms ease';
            window.setTimeout(() => el.remove(), 180);
        }, 3600);
    }

    /* ----------------------------------------------------------------------
       0. Theme Switcher (Vert Glacé Light <-> Deep Obsidian Dark)
       ---------------------------------------------------------------------- */
    function isDarkTheme() {
        return document.documentElement.getAttribute('data-theme') === 'dark';
    }

    function applyTheme(theme, persist) {
        const next = theme === 'dark' ? 'dark' : 'light';
        document.documentElement.setAttribute('data-theme', next);
        if (persist) {
            try { localStorage.setItem('cc-theme', next); } catch (_) {}
        }
        document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
            const isDark = next === 'dark';
            btn.setAttribute('aria-pressed', String(isDark));
            btn.setAttribute('title', isDark ? 'Passer en mode clair' : 'Passer en mode sombre');
            const lbl = btn.querySelector('[data-theme-label]');
            if (lbl) lbl.textContent = isDark ? 'Clair' : 'Sombre';
        });
        syncChartsTheme();
    }

    function initThemeToggle() {
        const current = isDarkTheme() ? 'dark' : 'light';
        applyTheme(current, false);
        document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
            btn.addEventListener('click', () => {
                applyTheme(isDarkTheme() ? 'light' : 'dark', true);
            });
        });
    }

    function getChartPalette() {
        const dark = isDarkTheme();
        return {
            text: dark ? '#839b95' : '#5a726c',
            grid: dark ? '#182421' : '#ebf4f1',
            tooltipBg: dark ? '#111a18' : '#0e1d1a',
            tooltipBorder: dark ? '#2a3e39' : '#0e1d1a',
            okPt: dark ? '#4ae0b8' : '#087458',
            errPt: dark ? '#f97066' : '#b42318',
            tempLine: dark ? '#f97066' : '#b42318',
            tempFill: dark ? 'rgba(249, 112, 102, 0.10)' : 'rgba(180, 35, 24, 0.06)',
            maxLine: dark ? 'rgba(249, 112, 102, 0.45)' : 'rgba(180, 35, 24, 0.45)',
            minLine: dark ? 'rgba(83, 197, 232, 0.50)' : 'rgba(11, 110, 138, 0.45)',
            humLine: dark ? '#2ec4ac' : '#0e8f7b',
            humFill: dark ? 'rgba(46, 196, 172, 0.12)' : 'rgba(14, 143, 123, 0.08)'
        };
    }

    function syncChartsTheme() {
        const p = getChartPalette();
        if (typeof Chart !== 'undefined') {
            Chart.defaults.color = p.text;
        }
        if (chartState.tempChart) {
            const c = chartState.tempChart;
            const slice = getSlice();
            const ptColors = slice.temps.map((t) =>
                t !== null && (t < chartState.tempMin || t > chartState.tempMax) ? p.errPt : p.okPt
            );
            c.data.datasets[0].borderColor = p.tempLine;
            c.data.datasets[0].backgroundColor = p.tempFill;
            c.data.datasets[0].pointBackgroundColor = ptColors;
            c.data.datasets[0].pointBorderColor = ptColors;
            c.data.datasets[1].borderColor = p.maxLine;
            c.data.datasets[2].borderColor = p.minLine;
            if (c.data.datasets[3]) {
                c.data.datasets[3].borderColor = p.humLine;
                c.data.datasets[3].pointBackgroundColor = p.humLine;
            }
            c.options.scales.y.grid.color = p.grid;
            c.options.scales.x.ticks.color = p.text;
            c.options.scales.y.ticks.color = p.text;
            c.options.plugins.legend.labels.color = p.text;
            c.options.plugins.tooltip.backgroundColor = p.tooltipBg;
            c.options.plugins.tooltip.borderColor = p.tooltipBorder;
            c.update('none');
        }
        if (chartState.humChart) {
            const c = chartState.humChart;
            c.data.datasets[0].borderColor = p.humLine;
            c.data.datasets[0].backgroundColor = p.humFill;
            c.data.datasets[0].pointBackgroundColor = p.humLine;
            c.options.scales.y.grid.color = p.grid;
            c.options.scales.x.ticks.color = p.text;
            c.options.scales.y.ticks.color = p.text;
            c.options.plugins.legend.labels.color = p.text;
            c.options.plugins.tooltip.backgroundColor = p.tooltipBg;
            c.options.plugins.tooltip.borderColor = p.tooltipBorder;
            c.update('none');
        }
    }

    /* ----------------------------------------------------------------------
       1. Mobile Sidebar Drawer
       ---------------------------------------------------------------------- */
    function initSidebar() {
        const sidebar = document.getElementById('ccSidebar');
        const backdrop = document.getElementById('ccBackdrop');
        const openBtn = document.getElementById('ccMenuBtn');
        const closeBtn = document.getElementById('ccSidebarClose');
        if (!sidebar) return;

        function open() {
            sidebar.classList.add('open');
            if (backdrop) backdrop.classList.add('show');
        }
        function close() {
            sidebar.classList.remove('open');
            if (backdrop) backdrop.classList.remove('show');
        }

        if (openBtn) openBtn.addEventListener('click', open);
        if (closeBtn) closeBtn.addEventListener('click', close);
        if (backdrop) backdrop.addEventListener('click', close);
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') close();
        });
    }

    /* ----------------------------------------------------------------------
       2. Ethical Confirmation Modal for Irreversible / Consequential Forms
       ---------------------------------------------------------------------- */
    function initConfirmForms() {
        const modalEl = document.getElementById('ccConfirmModal');
        const titleEl = document.getElementById('ccConfirmTitle');
        const bodyEl = document.getElementById('ccConfirmBody');
        const okBtn = document.getElementById('ccConfirmOk');
        if (!modalEl || !okBtn || typeof bootstrap === 'undefined') return;

        const modal = new bootstrap.Modal(modalEl);
        let pendingForm = null;

        document.querySelectorAll('form[data-confirm-message]').forEach((form) => {
            form.addEventListener('submit', (e) => {
                if (form.dataset.confirmed === 'true') {
                    const submitBtn = form.querySelector('button[type="submit"]');
                    if (submitBtn && !submitBtn.disabled) {
                        submitBtn.disabled = true;
                        submitBtn.textContent = 'Enregistrement...';
                    }
                    return;
                }
                if (!form.checkValidity()) {
                    form.reportValidity();
                    e.preventDefault();
                    return;
                }
                e.preventDefault();
                pendingForm = form;
                if (titleEl) titleEl.textContent = form.dataset.confirmTitle || 'Confirmer cette action';
                if (bodyEl) bodyEl.textContent = form.dataset.confirmMessage;
                okBtn.textContent = form.dataset.confirmAction || 'Confirmer';
                okBtn.className = form.dataset.confirmTone === 'danger'
                    ? 'cc-btn cc-btn-danger'
                    : 'cc-btn cc-btn-primary';
                modal.show();
            });
        });

        okBtn.addEventListener('click', () => {
            if (!pendingForm) return;
            pendingForm.dataset.confirmed = 'true';
            modal.hide();
            pendingForm.requestSubmit ? pendingForm.requestSubmit() : pendingForm.submit();
            pendingForm = null;
        });
    }

    /* ----------------------------------------------------------------------
       3. Thermal Range Needle
       ---------------------------------------------------------------------- */
    function updateRangeNeedle(temp, min, max) {
        const needle = document.getElementById('ccRangeNeedle');
        if (!needle || Number.isNaN(temp) || Number.isNaN(min) || Number.isNaN(max)) return;
        const span = Math.max(1, max - min);
        const low = min - span * 0.5;
        const high = max + span * 0.5;
        const pct = Math.max(4, Math.min(96, ((temp - low) / (high - low)) * 100));
        needle.style.left = pct.toFixed(1) + '%';
        const isOk = temp >= min && temp <= max;
        needle.classList.toggle('is-ok', isOk);
        needle.classList.toggle('is-err', !isOk);
    }

    /* ----------------------------------------------------------------------
       4. AI Temperature Prediction (+15 min) Live DOM Updater
       ---------------------------------------------------------------------- */
    function updateAiPredictionUI(pred) {
        if (!pred || !pred.available) return;
        const tempEl = document.getElementById('aiPredTemp');
        const badgeEl = document.getElementById('aiPredBadge');
        const deltaEl = document.getElementById('aiPredDelta');
        const detailEl = document.getElementById('aiPredDetail');
        const horizonEl = document.getElementById('aiHorizonTime');
        const rfEl = document.getElementById('aiPredRf');
        const lrEl = document.getElementById('aiPredLr');

        if (tempEl) {
            tempEl.textContent = Number(pred.predicted_temp).toFixed(1);
            const tone = pred.status_code === 'incident' ? 'is-err' : (pred.status_code === 'preventive' ? 'is-warn' : 'is-ok');
            tempEl.className = 'cc-ai-temp mono ' + tone;
        }
        if (badgeEl) {
            const cls = pred.status_code === 'incident' ? 'err' : (pred.status_code === 'preventive' ? 'warn' : 'ok');
            badgeEl.className = 'cc-badge ' + cls;
            badgeEl.textContent = pred.status_label;
        }
        if (deltaEl) {
            const cls = pred.trend_code === 'up' ? 'warn' : (pred.trend_code === 'down' ? 'info' : 'neutral');
            deltaEl.className = 'cc-badge ' + cls + ' mono';
            deltaEl.textContent = `${pred.delta_str} · ${pred.trend_label}`;
        }
        if (detailEl) detailEl.textContent = pred.status_detail;
        if (horizonEl && pred.horizon_time) horizonEl.textContent = pred.horizon_time;
        if (rfEl) rfEl.textContent = Number(pred.pred_rf).toFixed(1) + ' °C';
        if (lrEl) lrEl.textContent = Number(pred.pred_lr).toFixed(1) + ' °C';

        if (pred.features) {
            const setTxt = (id, val, unit) => {
                const node = document.getElementById(id);
                if (node && val !== undefined) node.textContent = `${Number(val).toFixed(1)} ${unit}`;
            };
            setTxt('aiFeatT0', pred.features.t0, '°C');
            setTxt('aiFeatHum', pred.features.hum, '%');
            setTxt('aiFeatT5', pred.features.t5, '°C');
            setTxt('aiFeatT10', pred.features.t10, '°C');
            setTxt('aiFeatT15', pred.features.t15, '°C');
        }
        chartState.aiPrediction = pred;
    }

    /* ----------------------------------------------------------------------
       5. Charts (Temperature & Humidity with Window Selector)
       ---------------------------------------------------------------------- */
    const chartState = {
        labels: [],
        temps: [],
        hums: [],
        aiPrediction: null,
        tempMin: 10,
        tempMax: 20,
        selectedDate: '',
        windowSize: 'all',
        lastDt: null,
        tempChart: null,
        humChart: null
    };

    function getSlice() {
        if (chartState.windowSize === 'all') {
            return { labels: chartState.labels, temps: chartState.temps, hums: chartState.hums };
        }
        const n = parseInt(chartState.windowSize, 10) || chartState.labels.length;
        return {
            labels: chartState.labels.slice(-n),
            temps: chartState.temps.slice(-n),
            hums: chartState.hums.slice(-n)
        };
    }

    function renderCharts() {
        const tempCanvas = document.getElementById('temperatureChart');
        const humCanvas = document.getElementById('humidityChart');
        const tempEmpty = document.getElementById('tempChartEmpty');
        const humEmpty = document.getElementById('humChartEmpty');
        if (!tempCanvas || !humCanvas || typeof Chart === 'undefined') return;

        const hasData = chartState.labels.length > 0;
        if (tempEmpty) tempEmpty.classList.toggle('d-none', hasData);
        if (humEmpty) humEmpty.classList.toggle('d-none', hasData);
        if (!hasData) return;

        const slice = getSlice();
        const ptRadius = slice.labels.length > 45 ? 1.5 : 3;
        const p = getChartPalette();
        const hasAi = Boolean(chartState.aiPrediction && chartState.aiPrediction.available);
        const tempLabels = hasAi ? [...slice.labels, `+15m (${chartState.aiPrediction.horizon_time})`] : slice.labels;
        const tempActual = hasAi ? [...slice.temps, null] : slice.temps;
        const aiForecast = hasAi
            ? [...slice.temps.map((_, i) => (i === slice.temps.length - 1 ? slice.temps[i] : null)), Number(chartState.aiPrediction.predicted_temp)]
            : [];
        const pointColors = tempActual.map((t) =>
            t !== null && (t < chartState.tempMin || t > chartState.tempMax) ? p.errPt : p.okPt
        );

        if (chartState.tempChart) {
            chartState.tempChart.data.labels = tempLabels;
            chartState.tempChart.data.datasets[0].data = tempActual;
            chartState.tempChart.data.datasets[0].pointRadius = ptRadius;
            chartState.tempChart.data.datasets[0].pointBackgroundColor = pointColors;
            chartState.tempChart.data.datasets[0].pointBorderColor = pointColors;
            chartState.tempChart.data.datasets[1].data = tempLabels.map(() => chartState.tempMax);
            chartState.tempChart.data.datasets[2].data = tempLabels.map(() => chartState.tempMin);
            if (chartState.tempChart.data.datasets[3]) {
                chartState.tempChart.data.datasets[3].data = aiForecast;
            }
            chartState.tempChart.update('none');

            chartState.humChart.data.labels = slice.labels;
            chartState.humChart.data.datasets[0].data = slice.hums;
            chartState.humChart.data.datasets[0].pointRadius = ptRadius;
            chartState.humChart.update('none');
            return;
        }

        Chart.defaults.font.family = "'Inter', -apple-system, BlinkMacSystemFont, sans-serif";
        Chart.defaults.color = p.text;

        const baseOpts = {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: {
                    position: 'top',
                    align: 'end',
                    labels: { boxWidth: 10, usePointStyle: true, color: p.text, font: { size: 11 } }
                },
                tooltip: {
                    backgroundColor: p.tooltipBg,
                    borderColor: p.tooltipBorder,
                    borderWidth: 1,
                    titleFont: { family: "'JetBrains Mono', monospace", size: 11 },
                    bodyFont: { family: "'JetBrains Mono', monospace", size: 12 },
                    padding: 10,
                    cornerRadius: 6
                }
            },
            scales: {
                x: {
                    grid: { display: false },
                    ticks: { maxTicksLimit: 8, color: p.text, font: { family: "'JetBrains Mono', monospace", size: 10 } }
                },
                y: {
                    grid: { color: p.grid },
                    ticks: { color: p.text, font: { family: "'JetBrains Mono', monospace", size: 10 } }
                }
            }
        };

        const tempDatasets = [
            {
                label: 'Température (°C)',
                data: tempActual,
                borderColor: p.tempLine,
                backgroundColor: p.tempFill,
                borderWidth: 2,
                tension: 0.25,
                pointRadius: ptRadius,
                pointBackgroundColor: pointColors,
                pointBorderColor: pointColors,
                fill: true
            },
            {
                label: `Seuil max (${chartState.tempMax}°C)`,
                data: tempLabels.map(() => chartState.tempMax),
                borderColor: p.maxLine,
                borderDash: [4, 4],
                borderWidth: 1,
                pointRadius: 0,
                fill: false
            },
            {
                label: `Seuil min (${chartState.tempMin}°C)`,
                data: tempLabels.map(() => chartState.tempMin),
                borderColor: p.minLine,
                borderDash: [4, 4],
                borderWidth: 1,
                pointRadius: 0,
                fill: false
            }
        ];

        if (hasAi) {
            tempDatasets.push({
                label: 'Prévision IA (+15 min)',
                data: aiForecast,
                borderColor: p.humLine,
                borderDash: [6, 4],
                borderWidth: 2,
                pointRadius: 5,
                pointBackgroundColor: p.humLine,
                pointBorderColor: '#ffffff',
                pointBorderWidth: 1.5,
                fill: false,
                spanGaps: true
            });
        }

        chartState.tempChart = new Chart(tempCanvas.getContext('2d'), {
            type: 'line',
            data: {
                labels: tempLabels,
                datasets: tempDatasets
            },
            options: baseOpts
        });

        chartState.humChart = new Chart(humCanvas.getContext('2d'), {
            type: 'line',
            data: {
                labels: slice.labels,
                datasets: [{
                    label: 'Humidité (%)',
                    data: slice.hums,
                    borderColor: p.humLine,
                    backgroundColor: p.humFill,
                    borderWidth: 2,
                    tension: 0.25,
                    pointRadius: ptRadius,
                    pointBackgroundColor: p.humLine,
                    fill: true
                }]
            },
            options: {
                ...baseOpts,
                scales: {
                    ...baseOpts.scales,
                    y: { ...baseOpts.scales.y, min: 0, max: 100 }
                }
            }
        });
    }

    function initCharts() {
        const el = document.getElementById('chartPayload');
        if (!el) return;
        try {
            const p = JSON.parse(el.textContent);
            chartState.labels = Array.isArray(p.labels) ? p.labels : [];
            chartState.temps = Array.isArray(p.temps) ? p.temps : [];
            chartState.hums = Array.isArray(p.hums) ? p.hums : [];
            chartState.aiPrediction = p.aiPrediction || null;
            chartState.tempMin = parseFloat(String(p.tempMin).replace(',', '.')) || 10;
            chartState.tempMax = parseFloat(String(p.tempMax).replace(',', '.')) || 20;
            chartState.selectedDate = p.selectedDate || '';
        } catch (_) {
            return;
        }
        renderCharts();

        document.querySelectorAll('[data-chart-window] [data-window]').forEach((btn) => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('[data-chart-window] [data-window]').forEach((b) => b.classList.remove('active'));
                btn.classList.add('active');
                chartState.windowSize = btn.dataset.window || 'all';
                renderCharts();
            });
        });
    }

    /* ----------------------------------------------------------------------
       6. Live Telemetry Sync (3s · No-Cache · Local Morocco Time)
       ---------------------------------------------------------------------- */
    function initLiveSync() {
        const toggle = document.getElementById('ccLiveToggle');
        const label = document.getElementById('ccLiveLabel');
        const dot = document.getElementById('ccLiveDot');
        const tempEl = document.getElementById('kpiTempValue');
        const humEl = document.getElementById('kpiHumValue');
        const tempBadge = document.getElementById('kpiTempBadge');
        const freshnessDot = document.getElementById('freshnessDot');
        const freshnessText = document.getElementById('freshnessText');
        const openEl = document.getElementById('kpiOpenIncidents');
        const closedEl = document.getElementById('kpiClosedIncidents');
        const syncTimeEl = document.getElementById('lastSyncTime');
        const readingsTbody = document.querySelector('#readingsTable tbody');

        if (!tempEl && !humEl) return;

        let active = true;
        let lastReadingId = null;
        if (readingsTbody) {
            const firstIdCell = readingsTbody.querySelector('tr td:first-child');
            if (firstIdCell) {
                const parsed = parseInt((firstIdCell.textContent || '').replace('#', '').trim(), 10);
                if (!Number.isNaN(parsed)) lastReadingId = parsed;
            }
        }

        if (tempEl) {
            updateRangeNeedle(
                parseFloat(tempEl.dataset.temp),
                parseFloat(tempEl.dataset.min),
                parseFloat(tempEl.dataset.max)
            );
        }

        if (toggle) {
            toggle.addEventListener('click', () => {
                active = !active;
                if (label) label.textContent = active ? 'Auto 3s' : 'En pause';
                if (dot) dot.className = 'cc-dot ' + (active ? 'ok' : 'muted');
            });
        }

        function prependReadingRow(data) {
            if (!readingsTbody || !data.id || data.temp === null || data.temp === undefined) return;
            if (lastReadingId !== null && data.id <= lastReadingId) return;
            lastReadingId = data.id;

            const t = Number(data.temp);
            const h = data.hum !== null && data.hum !== undefined ? Number(data.hum) : null;
            const minT = chartState.tempMin;
            const maxT = chartState.tempMax;
            const isOk = t >= minT && t <= maxT;
            const badgeHtml = isOk
                ? '<span class="cc-badge ok">Conforme</span>'
                : (t > maxT ? '<span class="cc-badge err">Trop chaud</span>' : '<span class="cc-badge info">Trop froid</span>');
            let devText = '0.0 °C';
            let devColor = 'var(--cc-ink-3)';
            if (t > maxT) {
                devText = `+${(t - maxT).toFixed(1)} °C`;
                devColor = 'var(--cc-err)';
            } else if (t < minT) {
                devText = `${(t - minT).toFixed(1)} °C`;
                devColor = 'var(--cc-info)';
            }

            const tr = document.createElement('tr');
            tr.dataset.status = isOk ? 'conforme' : 'alerte';
            tr.innerHTML = `
                <td class="mono" style="color: var(--cc-ink-3);">#${data.id}</td>
                <td class="mono" style="font-size: 12px;">${escapeHtml(data.device_id || 'esp8266-001')}</td>
                <td class="mono" style="color: var(--cc-ink-2);">${escapeHtml(data.dt_display || '')}</td>
                <td class="mono fw-semibold" style="color: ${isOk ? 'var(--cc-ok)' : 'var(--cc-err)'};">${t.toFixed(1)} °C</td>
                <td class="mono" style="color: var(--cc-info);">${h !== null ? h.toFixed(1) + ' %' : '—'}</td>
                <td>${badgeHtml}</td>
                <td><span class="mono" style="color: ${devColor}; font-weight: ${isOk ? '400' : '600'};">${devText}</span></td>
            `;
            readingsTbody.insertBefore(tr, readingsTbody.firstChild);
        }

        async function poll() {
            if (!active || document.hidden) return;
            try {
                const res = await fetch('/api/dashboard-data/?_=' + Date.now(), {
                    cache: 'no-store',
                    headers: { 'Accept': 'application/json', 'Cache-Control': 'no-cache' }
                });
                if (!res.ok) return;
                const data = await res.json();

                if (data.ai_prediction) updateAiPredictionUI(data.ai_prediction);

                if (freshnessText && data.freshness_status) {
                    freshnessText.textContent = data.freshness_status;
                }
                if (freshnessDot) {
                    freshnessDot.className = 'cc-dot ' + (data.is_delayed ? 'err' : 'ok');
                }

                if (data.temp !== null && data.temp !== undefined && tempEl) {
                    const num = Number(data.temp);
                    tempEl.textContent = num.toFixed(1);
                    tempEl.className = 'cc-temp-big ' + (data.is_normal ? 'is-ok' : 'is-alert');
                    updateRangeNeedle(num, parseFloat(tempEl.dataset.min), parseFloat(tempEl.dataset.max));
                    if (tempBadge) {
                        tempBadge.className = data.is_normal ? 'cc-badge ok' : 'cc-badge err';
                        tempBadge.textContent = data.is_normal ? 'Conforme' : 'Hors plage';
                    }
                }

                if (data.hum !== null && data.hum !== undefined && humEl) {
                    humEl.textContent = Number(data.hum).toFixed(1);
                }

                if (typeof data.open_incidents_count === 'number' && openEl) {
                    openEl.textContent = String(data.open_incidents_count);
                }
                if (typeof data.closed_incidents_count === 'number' && closedEl) {
                    closedEl.textContent = String(data.closed_incidents_count);
                }

                if (data.dt && data.dt !== chartState.lastDt && data.temp !== null) {
                    const apiDate = data.dt_date || '';
                    const lbl = data.dt_time || '';
                    if (apiDate && lbl) {
                        if (chartState.selectedDate && apiDate > chartState.selectedDate) {
                            chartState.selectedDate = apiDate;
                            chartState.labels = [];
                            chartState.temps = [];
                            chartState.hums = [];
                        }
                        if (!chartState.selectedDate || apiDate === chartState.selectedDate) {
                            if (chartState.labels[chartState.labels.length - 1] !== lbl) {
                                chartState.labels.push(lbl);
                                chartState.temps.push(Number(data.temp));
                                chartState.hums.push(data.hum !== null ? Number(data.hum) : null);
                                if (chartState.labels.length > 100) {
                                    chartState.labels.shift();
                                    chartState.temps.shift();
                                    chartState.hums.shift();
                                }
                                renderCharts();
                            }
                        }
                        prependReadingRow(data);
                        chartState.lastDt = data.dt;
                    }
                }

                if (syncTimeEl) syncTimeEl.textContent = new Date().toLocaleTimeString('fr-FR');
            } catch (_) {}
        }

        window.setTimeout(poll, 800);
        window.setInterval(poll, 3000);
    }

    /* ----------------------------------------------------------------------
       7. Dense Table Filters, Search, Load More Pagination & Deviations
       ---------------------------------------------------------------------- */
    function initTableTools() {
        const readingsTable = document.getElementById('readingsTable');
        if (readingsTable) {
            const allRows = Array.from(readingsTable.querySelectorAll('tbody tr[data-status]'));
            const searchInput = document.getElementById('readingsSearch');
            const loadMoreBtn = document.getElementById('readingsLoadMore');
            const countLabel = document.getElementById('readingsVisibleCount');
            let currentFilter = 'all';
            let limit = 15;

            function applyReadingsView() {
                const q = searchInput ? searchInput.value.trim().toLowerCase() : '';
                const matched = allRows.filter((row) => {
                    const okFilter = currentFilter === 'all' || row.dataset.status === currentFilter;
                    const okQuery = !q || row.textContent.toLowerCase().includes(q);
                    return okFilter && okQuery;
                });

                allRows.forEach((row) => { row.style.display = 'none'; });
                const shown = matched.slice(0, limit);
                shown.forEach((row) => { row.style.display = ''; });

                if (countLabel) {
                    countLabel.textContent = `${shown.length} sur ${matched.length}`;
                }
                if (loadMoreBtn) {
                    const remaining = matched.length - shown.length;
                    loadMoreBtn.classList.toggle('d-none', remaining <= 0);
                    loadMoreBtn.textContent = `Afficher plus (${remaining} restantes)`;
                }
            }

            document.querySelectorAll('[data-filter-target="#readingsTable"] [data-filter]').forEach((btn) => {
                btn.addEventListener('click', () => {
                    document.querySelectorAll('[data-filter-target="#readingsTable"] [data-filter]').forEach((b) => b.classList.remove('active'));
                    btn.classList.add('active');
                    currentFilter = btn.dataset.filter || 'all';
                    limit = 15;
                    applyReadingsView();
                });
            });

            if (searchInput) {
                searchInput.addEventListener('input', () => {
                    limit = 15;
                    applyReadingsView();
                });
            }

            if (loadMoreBtn) {
                loadMoreBtn.addEventListener('click', () => {
                    limit += 20;
                    applyReadingsView();
                });
            }

            applyReadingsView();
        }

        // Incidents table filter
        document.querySelectorAll('[data-filter-target="#incidentsTable"]').forEach((group) => {
            const rows = document.querySelectorAll('#incidentsTable tbody tr[data-status]');
            const buttons = group.querySelectorAll('[data-filter]');
            buttons.forEach((btn) => {
                btn.addEventListener('click', () => {
                    const f = btn.dataset.filter;
                    buttons.forEach((b) => b.classList.remove('active'));
                    btn.classList.add('active');
                    rows.forEach((row) => {
                        row.style.display = (f === 'all' || row.dataset.status === f) ? '' : 'none';
                    });
                });
            });
        });

        // Users table search + category/status filter (Admin console)
        const usersTable = document.getElementById('usersTable');
        if (usersTable) {
            const rows = Array.from(usersTable.querySelectorAll('tbody tr[data-category]'));
            const searchInput = document.getElementById('usersSearch');
            const filterBtns = document.querySelectorAll('[data-filter-target="#usersTable"] [data-filter]');
            let currentFilter = 'all';

            function applyUsersFilter() {
                const q = searchInput ? searchInput.value.trim().toLowerCase() : '';
                rows.forEach((row) => {
                    const cat = row.dataset.category || '';
                    const activeState = row.dataset.active || 'active';
                    let matchFilter = true;
                    if (currentFilter === 'operator') {
                        matchFilter = cat === 'operator';
                    } else if (currentFilter === 'admin') {
                        matchFilter = cat === 'admin';
                    } else if (currentFilter === 'inactive') {
                        matchFilter = activeState === 'inactive';
                    }
                    const matchQuery = !q || row.textContent.toLowerCase().includes(q);
                    row.style.display = (matchFilter && matchQuery) ? '' : 'none';
                });
            }

            filterBtns.forEach((btn) => {
                btn.addEventListener('click', () => {
                    filterBtns.forEach((b) => b.classList.remove('active'));
                    btn.classList.add('active');
                    currentFilter = btn.dataset.filter || 'all';
                    applyUsersFilter();
                });
            });

            if (searchInput) {
                searchInput.addEventListener('input', applyUsersFilter);
            }
        }

        // Loading state on modal forms without confirmation interception
        document.querySelectorAll('.modal form:not([data-confirm-message])').forEach((form) => {
            form.addEventListener('submit', () => {
                if (!form.checkValidity()) return;
                const btn = form.querySelector('button[type="submit"]');
                if (btn && !btn.disabled) {
                    btn.disabled = true;
                    btn.textContent = 'Enregistrement...';
                }
            });
        });

        // Exact deviation values
        document.querySelectorAll('[data-temp-deviation]').forEach((el) => {
            const temp = parseFloat(el.dataset.temp);
            const min = parseFloat(el.dataset.min);
            const max = parseFloat(el.dataset.max);
            if (Number.isNaN(temp) || Number.isNaN(min) || Number.isNaN(max)) return;
            if (temp > max) {
                el.textContent = `+${(temp - max).toFixed(1)} °C`;
                el.style.color = 'var(--cc-err)';
                el.style.fontWeight = '600';
            } else if (temp < min) {
                el.textContent = `${(temp - min).toFixed(1)} °C`;
                el.style.color = 'var(--cc-info)';
                el.style.fontWeight = '600';
            } else {
                el.textContent = '0.0 °C';
                el.style.color = 'var(--cc-ink-3)';
            }
        });

        // Chat modal auto-scroll
        document.querySelectorAll('.modal').forEach((m) => {
            m.addEventListener('shown.bs.modal', () => {
                const thread = m.querySelector('.cc-thread');
                if (thread) thread.scrollTop = thread.scrollHeight;
            });
        });
    }

    /* ----------------------------------------------------------------------
       8. Microsoft Teams-Style Live Team Chat (/chat/)
       ---------------------------------------------------------------------- */
    function escapeHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function initTeamsChat() {
        const feed = document.getElementById('teamsFeed');
        const channelList = document.getElementById('chatChannelList');

        // Channel search & open/closed filter
        if (channelList) {
            const items = Array.from(channelList.querySelectorAll('.cc-teams-channel'));
            const search = document.getElementById('chatChannelSearch');
            const filterBtns = document.querySelectorAll('[data-chat-channel-filter] [data-filter]');
            let activeFilter = 'all';

            function applyChannels() {
                const q = search ? search.value.trim().toLowerCase() : '';
                items.forEach((el) => {
                    const st = el.dataset.state || '';
                    const hay = (el.dataset.search || el.textContent || '').toLowerCase();
                    const okF = activeFilter === 'all' || st === activeFilter;
                    const okQ = !q || hay.includes(q);
                    el.style.display = (okF && okQ) ? '' : 'none';
                });
            }

            filterBtns.forEach((btn) => {
                btn.addEventListener('click', () => {
                    filterBtns.forEach((b) => b.classList.remove('active'));
                    btn.classList.add('active');
                    activeFilter = btn.dataset.filter || 'all';
                    applyChannels();
                });
            });
            if (search) search.addEventListener('input', applyChannels);
        }

        if (!feed) return;

        feed.scrollTop = feed.scrollHeight;
        let lastId = parseInt(feed.dataset.lastId || '0', 10) || 0;
        const pollUrl = feed.dataset.pollUrl;
        const postUrl = feed.dataset.postUrl;
        const form = document.getElementById('teamsChatForm');
        const input = document.getElementById('teamsChatInput');
        const sendBtn = document.getElementById('teamsChatSend');
        const syncLbl = document.getElementById('teamsSyncStatus');

        function appendMessage(m) {
            if (!m || !m.id || feed.querySelector(`[data-msg-id="${m.id}"]`)) return;
            const empty = document.getElementById('teamsEmptyState');
            if (empty) empty.remove();

            let html = '';
            if (m.is_system) {
                html = `
                    <div class="cc-teams-sys" data-msg-id="${m.id}">
                        <span class="cc-teams-sys-icon" aria-hidden="true">
                            <svg class="cc-icon cc-icon-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>
                        </span>
                        <div class="flex-grow-1">
                            <div class="d-flex align-items-center justify-content-between gap-2">
                                <strong style="font-size: 12px;">Système ColdChain</strong>
                                <span class="mono" style="font-size: 11px; opacity: 0.78;">${escapeHtml(m.full_dt)}</span>
                            </div>
                            <div style="font-size: 12.5px; margin-top: 2px;">${escapeHtml(m.message)}</div>
                        </div>
                    </div>`;
            } else {
                const roleLower = escapeHtml((m.role_code || 'operator').toLowerCase());
                const ackTag = m.is_ack ? '<span class="cc-badge ok" style="font-size: 10.5px; padding: 1px 6px;">Acquittement officiel</span>' : '';
                html = `
                    <article class="cc-teams-msg ${m.is_mine ? 'is-mine' : ''} ${m.is_ack ? 'is-ack' : ''}" data-msg-id="${m.id}">
                        <span class="cc-teams-avatar role-${roleLower}" aria-hidden="true">${escapeHtml(m.initials)}</span>
                        <div class="cc-teams-bubble">
                            <div class="cc-teams-meta">
                                <strong class="cc-teams-author">${escapeHtml(m.auteur)}</strong>
                                <span class="cc-role-tag role-${roleLower} mono">${escapeHtml(m.role_code)}</span>
                                ${ackTag}
                                <span class="cc-teams-time mono">${escapeHtml(m.date_str)} · ${escapeHtml(m.time_str)}</span>
                            </div>
                            <div class="cc-teams-body">${escapeHtml(m.message)}</div>
                        </div>
                    </article>`;
            }

            feed.insertAdjacentHTML('beforeend', html);
            feed.scrollTop = feed.scrollHeight;
            if (m.id > lastId) lastId = m.id;
        }

        // Quick-reply chips
        document.querySelectorAll('[data-quick-msg]').forEach((chip) => {
            chip.addEventListener('click', () => {
                if (!input) return;
                input.value = chip.dataset.quickMsg || '';
                input.focus();
                input.style.height = 'auto';
                input.style.height = Math.min(input.scrollHeight, 110) + 'px';
            });
        });

        if (input) {
            input.addEventListener('input', () => {
                input.style.height = 'auto';
                input.style.height = Math.min(input.scrollHeight, 110) + 'px';
            });
            input.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    if (form) form.requestSubmit ? form.requestSubmit() : form.submit();
                }
            });
        }

        if (form && postUrl) {
            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                const text = input ? input.value.trim() : '';
                if (!text) return;

                if (sendBtn) sendBtn.disabled = true;
                try {
                    const res = await fetch(postUrl, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCsrfToken(),
                            'X-Requested-With': 'XMLHttpRequest',
                            'Accept': 'application/json'
                        },
                        body: JSON.stringify({ message: text })
                    });
                    const data = await res.json();
                    if (res.ok && data.ok && data.message) {
                        appendMessage(data.message);
                        if (input) {
                            input.value = '';
                            input.style.height = 'auto';
                            input.focus();
                        }
                    } else {
                        showToast(data.error || "Erreur lors de l'envoi du message.", 'err');
                    }
                } catch (err) {
                    showToast('Connexion interrompue : ' + err.message, 'err');
                } finally {
                    if (sendBtn) sendBtn.disabled = false;
                }
            });
        }

        // Live 5s polling for team messages
        if (pollUrl) {
            window.setInterval(async () => {
                if (document.hidden) return;
                try {
                    const res = await fetch(`${pollUrl}?after_id=${lastId}`, { headers: { 'Accept': 'application/json' } });
                    if (!res.ok) return;
                    const data = await res.json();
                    if (data.ok && Array.isArray(data.messages)) {
                        data.messages.forEach(appendMessage);
                    }
                    if (syncLbl) syncLbl.textContent = 'Synchro ' + new Date().toLocaleTimeString('fr-FR');
                } catch (_) {}
            }, 5000);
        }
    }

    document.addEventListener('DOMContentLoaded', () => {
        initThemeToggle();
        initSidebar();
        initConfirmForms();
        initCharts();
        initLiveSync();
        initTableTools();
        initTeamsChat();
    });
})();
