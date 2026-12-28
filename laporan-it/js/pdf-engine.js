// === MULTI-LABEL & FILTER MINGGUAN OTOMATIS ===
const HISTORY_LABEL_META = {
    'it_harian': { text: 'Harian', color: '#27ae60' },
    'insidentil_perusahaan': { text: 'Insidentil', color: '#d35400' },
    'cctv_mingguan': { text: 'Mingguan CCTV', color: '#8e44ad' },
    'it_kendala_mingguan': { text: 'Mingguan Perawatan Jaringan', color: '#2980b9' },
    'umum': { text: 'Umum', color: '#34495e' }
};
const HISTORY_WEEKLY_TABS = ['cctv_mingguan', 'it_kendala_mingguan'];
let activeHistoryTab = 'all';
let activeHistoryWeekAnchor = new Date();

function getEntryLabels(h) {
    if (Array.isArray(h && h.labels) && h.labels.length > 0) {
        return [...new Set(h.labels)];
    }
    if (h && h.kpiCategory && h.kpiCategory !== 'unassigned') {
        return [h.kpiCategory];
    }
    return [];
}

function entryMatchesWeek(h, weekRange) {
    const startStr = toInputDateStr(weekRange.monday);
    const endStr = toInputDateStr(weekRange.sunday);
    const dates = [];
    if (Array.isArray(h.data)) {
        h.data.forEach(it => {
            const dt = parseLocalDateOnly(it.workDate || h.date);
            if (dt) dates.push(toInputDateStr(dt));
        });
    }
    if (dates.length === 0 && h.date) {
        const dt = parseLocalDateOnly(h.date);
        if (dt) dates.push(toInputDateStr(dt));
    }
    return dates.some(d => d >= startStr && d <= endStr);
}

function setHistoryTab(tab) {
    activeHistoryTab = tab || 'all';
    document.querySelectorAll('.history-tab').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.filter === activeHistoryTab);
    });
    updateUI();
}

function shiftHistoryWeek(days) {
    const wr = getWeeklyRangeFromDate(activeHistoryWeekAnchor);
    if (days < 0) {
        activeHistoryWeekAnchor = new Date(wr.monday.getFullYear(), wr.monday.getMonth(), wr.monday.getDate() - 1);
    } else if (days > 0) {
        activeHistoryWeekAnchor = new Date(wr.sunday.getFullYear(), wr.sunday.getMonth(), wr.sunday.getDate() + 1);
    }
    updateUI();
}

function resetHistoryWeek() {
    activeHistoryWeekAnchor = new Date();
    updateUI();
}

function triggerActiveWeeklyTabPDF() {
    if (!HISTORY_WEEKLY_TABS.includes(activeHistoryTab)) return;
    const wr = getWeeklyRangeFromDate(activeHistoryWeekAnchor);
    const list = Array.isArray(window._lapdokCombinedCache) ? window._lapdokCombinedCache : [];
    const matchedIds = list
        .filter(h => getEntryLabels(h).includes(activeHistoryTab) && entryMatchesWeek(h, wr))
        .map(h => h.id);

    if (matchedIds.length === 0) {
        alert('Belum ada daftar pekerjaan berlabel ini pada periode minggu tersebut.');
        return;
    }

    sessionStorage.setItem('selected_print_ids', JSON.stringify(matchedIds));
    sessionStorage.setItem('force_weekly_mode', '1');
    sessionStorage.setItem('custom_weekly_meta', JSON.stringify({
        kpiCategory: activeHistoryTab,
        dateStart: toInputDateStr(wr.monday),
        dateEnd: toInputDateStr(wr.sunday),
        rentang: wr.rentang,
        mingguKe: wr.mingguKe,
        catatanEvaluasi: activeHistoryTab === 'cctv_mingguan'
            ? 'Seluruh pemantauan kondisi live view kamera, pemeliharaan perangkat NVR/kabel, dan pengarsipan data CCTV pada periode ini telah terdokumentasi.'
            : 'Seluruh penanganan kendala komputasi/jaringan dan administrasi teknik pada periode ini telah tertangani dengan baik.'
    }));
    Jarvis.pandu('memproses_pdf');
    window.location.href = "print-preview.html";
}
// ===============================================

async function updateUI() {
    // Ambil data baru dari IndexedDB
    let rawData = await localforage.getItem('lapdok_history');
    let data = [];
    if (typeof rawData === 'string') {
        try { data = JSON.parse(rawData); } catch(e) { data = []; }
    } else if (Array.isArray(rawData)) {
        data = rawData;
    }

    // Ambil data warisan (legacy) dari localStorage HANYA UNTUK DITAMPILKAN
    let legacyData = [];
    const oldHistory = localStorage.getItem('lapdok_history');
    if (oldHistory) {
        try {
            const parsedOld = JSON.parse(oldHistory);
            if (Array.isArray(parsedOld)) legacyData = parsedOld;
        } catch(e) {}
    }

    // Gabungkan keduanya sementara untuk UI (Mencegah duplikat ID)
    const currentIds = data.map(h => h.id);
    const uniqueLegacy = legacyData.filter(h => !currentIds.includes(h.id));
    let combinedData = [...data, ...uniqueLegacy];

    // Filter tanggal dihapus berdasarkan request pengguna (Tampilkan semua)
    
    // Urutan: Terbaru di Atas (Newest First) sesuai koreksi pengguna
    combinedData.sort((a,b) => b.id - a.id);
    window._lapdokCombinedCache = combinedData;

    // Hitung jumlah tiap tab & tampilkan navigasi minggu otomatis
    const currentWeekRange = getWeeklyRangeFromDate(activeHistoryWeekAnchor);
    const setCount = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = String(val);
    };
    setCount('tab-count-all', combinedData.length);
    setCount('tab-count-it_harian', combinedData.filter(h => getEntryLabels(h).includes('it_harian')).length);
    setCount('tab-count-insidentil_perusahaan', combinedData.filter(h => getEntryLabels(h).includes('insidentil_perusahaan')).length);
    setCount('tab-count-cctv_mingguan', combinedData.filter(h => getEntryLabels(h).includes('cctv_mingguan') && entryMatchesWeek(h, currentWeekRange)).length);
    setCount('tab-count-it_kendala_mingguan', combinedData.filter(h => getEntryLabels(h).includes('it_kendala_mingguan') && entryMatchesWeek(h, currentWeekRange)).length);

    const weekBar = document.getElementById('history-week-bar');
    const isWeeklyTab = HISTORY_WEEKLY_TABS.includes(activeHistoryTab);
    if (weekBar) {
        weekBar.style.display = isWeeklyTab ? 'block' : 'none';
        const mkEl = document.getElementById('history-week-mingguke');
        const rtEl = document.getElementById('history-week-rentang');
        if (mkEl) mkEl.textContent = currentWeekRange.mingguKe;
        if (rtEl) rtEl.textContent = currentWeekRange.rentang;
    }

    const filteredData = combinedData.filter(h => {
        if (activeHistoryTab === 'all') return true;
        const labels = getEntryLabels(h);
        if (!labels.includes(activeHistoryTab)) return false;
        if (isWeeklyTab) return entryMatchesWeek(h, currentWeekRange);
        return true;
    });

    const listDiv = document.getElementById('history-list');
    let html = '';
    
    filteredData.forEach((h, index) => {
        let thumb = null;
        let itemsList = '';
        let reportTitle = `📅 ${h.timestamp}`;
        let clickAction = `restoreToEditor(${h.id})`;

        if (h.type === 'lembur') {
            const dataArray = Array.isArray(h.data) ? h.data : [];
            const firstItem = dataArray[0] || {};
            
            // Handle legacy lembur data (single file)
            if (h.fileData && dataArray.length === 0) {
                thumb = h.fileData.startsWith('data:image') ? h.fileData : null;
                itemsList = `
                    <div class="preview-item-row">
                        <strong>FILE:</strong> ${h.fileName || 'Laporan'}
                    </div>
                    <div class="preview-item-row">
                        <strong>KET:</strong> ${h.keterangan || '-'}
                    </div>
                `;
                clickAction = `viewLembur(${h.id})`;
            } else {
                thumb = firstItem.p3 || firstItem.p2 || firstItem.p1 || null;
                itemsList = dataArray.map((item, idx) => `
                    <div class="preview-item-row">
                        <strong>LEM #${idx + 1}</strong>: ${item.desc || 'Tanpa keterangan'}
                        <br><small style="color: #d35400;">🕒 ${item.timeStart || '--:--'} s/d ${item.timeEnd || '--:--'}</small>
                    </div>
                `).join('');
                clickAction = `restoreToEditor(${h.id}, 'lembur')`;
            }
            reportTitle = `🕒 ${h.monthLabel || 'Laporan Lembur'}`;
        } else if (h.kpiCategory || h.type === 'kpi') {
            const dataArray = Array.isArray(h.data) ? h.data : [];
            const firstItem = dataArray[0] || {};
            thumb = firstItem.p3 || firstItem.p2 || firstItem.p1 || null;
            
            const entryLabels = getEntryLabels(h);
            const badgesHtml = entryLabels.map(lbl => {
                const meta = HISTORY_LABEL_META[lbl] || { text: lbl, color: '#2980b9' };
                return `<span class="kpi-label-badge" style="background:${meta.color};">${meta.text}</span>`;
            }).join(' ');
            reportTitle = `${badgesHtml || '<span class="kpi-label-badge" style="background:#64748b;">KPI</span>'} <span style="font-size:11px; color:#475569; font-weight:normal;">📅 ${h.timestamp || h.date || ''}</span>`;
            
            const metaInfo = `
                <div style="font-size:9.5px; color:#27ae60; font-weight:bold; margin-bottom:4px;">
                    Target: ${h.kpiTarget || '100%'} · Realisasi: ${h.realisasi !== undefined ? h.realisasi : 100} ${h.kpiUnit || 'Persentase'}
                </div>
            `;
            
            itemsList = metaInfo + dataArray.map((item, idx) => `
                <div class="preview-item-row">
                    <strong>#${idx + 1}</strong>: ${item.desc || 'Tanpa uraian'}
                </div>
            `).join('') + `
                <div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:6px;">
                    <button class="btn-send-presensi" onclick="sendToPresensi(event, ${h.id})">🚀 Siapkan ke Presensi</button>
                    <button class="btn-copy-keterangan" onclick="copyKeteranganItem(event, ${h.id})">📋 Salin Teks</button>
                </div>
            `;
        } else {
            const dataArray = Array.isArray(h.data) ? h.data : [];
            const firstItem = dataArray[0] || {};
            thumb = firstItem.p3 || firstItem.p2 || firstItem.p1 || null;
            
            itemsList = dataArray.map((item, idx) => `
                <div class="preview-item-row">
                    <strong>#${idx + 1}</strong>: ${item.desc || 'Tanpa keterangan'}
                </div>
            `).join('') + `
                <div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:6px;">
                    <button class="btn-send-presensi" onclick="sendToPresensi(event, ${h.id})">🚀 Siapkan ke Presensi</button>
                    <button class="btn-copy-keterangan" onclick="copyKeteranganItem(event, ${h.id})">📋 Salin Teks</button>
                </div>
            `;
        }

        html += `
        <div class="report-card-wrapper">
            <input type="checkbox" class="report-cb" value="${h.id}" onchange="updateBtn()" style="width:22px; height:22px; flex-shrink: 0;">
            <div class="report-card-preview" onclick="${clickAction}">
                <button class="btn-del" onclick="deleteItem(event, ${h.id})">Hapus</button>
                <div class="report-card-content">
                    <div class="report-thumb">
                        ${thumb ? `<img src="${thumb}">` : (h.type === 'lembur' ? `<div class="no-thumb">📄</div>` : `<div class="no-thumb">🖼️</div>`)}
                    </div>
                    <div class="report-details">
                        <div class="report-title">${reportTitle}</div>
                        <div class="report-items-preview">
                            ${itemsList}
                        </div>
                    </div>
                </div>
            </div>
        </div>`;

        // Sisipkan IKLAN IN-FEED setiap 5 item
        if ((index + 1) % 5 === 0) {
            html += `
            <div class="ad-infeed-wrapper" style="margin: 15px 0; background: #fff; border-radius: 8px; overflow: hidden; border: 1px dashed #ccc;">
                <ins class="adsbygoogle"
                     style="display:block"
                     data-ad-format="fluid"
                     data-ad-layout-key="-fb+5w+4e-db+86"
                     data-ad-client="ca-pub-2642522351768171"
                     data-ad-slot="7918954512"></ins>
                <script>
                     (adsbygoogle = window.adsbygoogle || []).push({});
                </script>
            </div>`;
        }
    });

    const emptyMsg = isWeeklyTab
        ? `Belum ada pekerjaan berlabel ini pada periode ${currentWeekRange.rentang}.`
        : 'Belum ada riwayat laporan pada filter ini.';
    listDiv.innerHTML = html || `<div style="text-align:center; padding:20px; opacity:0.65;">${emptyMsg}</div>`;
    updateBtn();
}

function updateBtn() {
    const allCbs = document.querySelectorAll('.report-cb');
    const count = document.querySelectorAll('.report-cb:checked').length;
    const printBtn = document.getElementById('print-btn');
    const waBtn = document.getElementById('wa-btn');
    const weeklyBtn = document.getElementById('weekly-btn');
    const weeklyBox = document.getElementById('weekly-builder-box');
    const selectAllCb = document.getElementById('select-all-cb');
    
    const wasDisabled = printBtn.disabled;
    printBtn.disabled = count === 0;
    waBtn.disabled = count === 0;
    if (weeklyBtn) weeklyBtn.disabled = count === 0;
    if (weeklyBox) weeklyBox.style.display = count > 0 ? 'block' : 'none';
    if (selectAllCb) {
        selectAllCb.checked = allCbs.length > 0 && count === allCbs.length;
        selectAllCb.indeterminate = count > 0 && count < allCbs.length;
    }
    
    printBtn.innerText = `🖨️ Cetak Terpilih (${count})`;
    waBtn.innerText = `💾 Download File (PDF) (${count})`;
    if (weeklyBtn) weeklyBtn.innerText = `📊 Jadikan 1 Laporan Mingguan (${count})`;
    
    if (count > 0) {
        autoFillWeeklyDatesFromSelected();
    }

    if (wasDisabled && count > 0) {
        Jarvis.pandu('siap_cetak');
    }
}

function parseLocalDateOnly(dateInput) {
    if (!dateInput) return null;
    if (dateInput instanceof Date) {
        return isNaN(dateInput.getTime()) ? null : new Date(dateInput.getFullYear(), dateInput.getMonth(), dateInput.getDate());
    }
    const str = String(dateInput).trim();
    const isoMatch = str.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (isoMatch) {
        return new Date(parseInt(isoMatch[1], 10), parseInt(isoMatch[2], 10) - 1, parseInt(isoMatch[3], 10));
    }
    const d = new Date(str);
    return isNaN(d.getTime()) ? null : new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

function toInputDateStr(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function getWeeklyRangeFromDate(dateInput) {
    const d = parseLocalDateOnly(dateInput) || new Date();
    const day = d.getDay(); // 0=Minggu, 1=Senin, ..., 6=Sabtu
    const diffToMonday = day === 0 ? -6 : 1 - day;
    const monday = new Date(d.getFullYear(), d.getMonth(), d.getDate() + diffToMonday);
    const saturday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 5);
    const sunday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);

    // Aturan khusus akhir tahun (lintas Desember -> Januari):
    // - Desember ditutup pada tanggal 31 Desember
    // - Januari dimulai dari tanggal 1 Januari, lalu pekan berikutnya kembali ke aturan normal (Senin s/d Minggu)
    const crossesYearEnd = monday.getMonth() === 11 && sunday.getMonth() === 0;
    let periodRefDate = saturday;
    if (crossesYearEnd) {
        if (d.getMonth() === 11) {
            sunday.setFullYear(monday.getFullYear(), 11, 31);
            periodRefDate = new Date(monday.getFullYear(), 11, 31);
        } else {
            monday.setFullYear(d.getFullYear(), 0, 1);
            periodRefDate = new Date(d.getFullYear(), 0, 1);
        }
    }

    const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    const dayNames = ['Minggu', 'Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu'];
    const monStr = `${dayNames[monday.getDay()]}, ${monday.getDate()} ${monthNames[monday.getMonth()]} ${monday.getFullYear()}`;
    const sunStr = `${dayNames[sunday.getDay()]}, ${sunday.getDate()} ${monthNames[sunday.getMonth()]} ${sunday.getFullYear()}`;
    const weekNum = Math.ceil(periodRefDate.getDate() / 7);

    return {
        monday,
        saturday,
        sunday,
        rentang: `${monStr} s/d ${sunStr}`,
        mingguKe: `Minggu ke-${weekNum} (${monthNames[periodRefDate.getMonth()]} ${periodRefDate.getFullYear()})`
    };
}

function formatRentangPair(startDate, endDate) {
    const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    const dayNames = ['Minggu', 'Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu'];
    const s = `${dayNames[startDate.getDay()]}, ${startDate.getDate()} ${monthNames[startDate.getMonth()]} ${startDate.getFullYear()}`;
    const e = `${dayNames[endDate.getDay()]}, ${endDate.getDate()} ${monthNames[endDate.getMonth()]} ${endDate.getFullYear()}`;
    return startDate.getTime() === endDate.getTime() ? s : `${s} s/d ${e}`;
}

function autoFillWeeklyDatesFromSelected() {
    const startEl = document.getElementById('weekly-date-start');
    const endEl = document.getElementById('weekly-date-end');
    const mingguEl = document.getElementById('weekly-mingguke-input');
    if (!startEl || !endEl) return;

    const selectedIds = Array.from(document.querySelectorAll('.report-cb:checked')).map(cb => parseFloat(cb.value));
    const list = Array.isArray(window._lapdokCombinedCache) ? window._lapdokCombinedCache : [];
    const selectedReports = list.filter(h => selectedIds.includes(h.id));

    const dates = [];
    selectedReports.forEach(r => {
        if (Array.isArray(r.data)) {
            r.data.forEach(it => {
                const dt = parseLocalDateOnly(it.workDate || r.date);
                if (dt) dates.push(dt);
            });
        } else if (r.date) {
            const dt = parseLocalDateOnly(r.date);
            if (dt) dates.push(dt);
        }
    });
    dates.sort((a, b) => a - b);

    if (dates.length > 0 && !startEl.dataset.manual && !endEl.dataset.manual) {
        const wr = getWeeklyRangeFromDate(dates[dates.length - 1]);
        startEl.value = toInputDateStr(wr.monday);
        endEl.value = toInputDateStr(wr.sunday);
        updateMingguKeDropdownLabels(wr.saturday);
        if (mingguEl && !mingguEl.dataset.manual) {
            mingguEl.value = wr.mingguKe;
        }
    } else {
        const refDate = parseLocalDateOnly(endEl.value) || parseLocalDateOnly(startEl.value) || new Date();
        updateMingguKeDropdownLabels(getWeeklyRangeFromDate(refDate).saturday);
    }
    refreshWeeklyRangePreview();
}

function updateMingguKeDropdownLabels(refSaturdayDate) {
    const mingguEl = document.getElementById('weekly-mingguke-input');
    if (!mingguEl || mingguEl.tagName !== 'SELECT') return;
    const monthNames = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    const d = refSaturdayDate || new Date();
    const monthYear = `${monthNames[d.getMonth()]} ${d.getFullYear()}`;
    const currentText = mingguEl.value;
    const currentWeekMatch = currentText.match(/Minggu ke-(\d)/);
    const selectedNum = currentWeekMatch ? currentWeekMatch[1] : '';

    const opts = [`<option value="">Otomatis (sesuai hari Sabtu)</option>`];
    for (let w = 1; w <= 5; w++) {
        const label = `Minggu ke-${w} (${monthYear})`;
        opts.push(`<option value="${label}">${label}</option>`);
    }
    mingguEl.innerHTML = opts.join('');

    if (mingguEl.dataset.manual === '1' && selectedNum) {
        mingguEl.value = `Minggu ke-${selectedNum} (${monthYear})`;
    }
}

function onWeeklyDateManualChange() {
    const startEl = document.getElementById('weekly-date-start');
    const endEl = document.getElementById('weekly-date-end');
    const mingguEl = document.getElementById('weekly-mingguke-input');
    if (startEl) startEl.dataset.manual = '1';
    if (endEl) endEl.dataset.manual = '1';

    const sDate = parseLocalDateOnly(startEl?.value);
    const eDate = parseLocalDateOnly(endEl?.value);
    const ref = eDate || sDate;
    if (ref) {
        const wr = getWeeklyRangeFromDate(ref);
        updateMingguKeDropdownLabels(wr.saturday);
        if (mingguEl && !mingguEl.dataset.manual) {
            mingguEl.value = wr.mingguKe;
        }
    }
    refreshWeeklyRangePreview();
}

function refreshWeeklyRangePreview() {
    const previewEl = document.getElementById('weekly-range-preview');
    if (!previewEl) return;
    const sDate = parseLocalDateOnly(document.getElementById('weekly-date-start')?.value);
    const eDate = parseLocalDateOnly(document.getElementById('weekly-date-end')?.value);
    const mingguVal = document.getElementById('weekly-mingguke-input')?.value.trim() || '';

    if (sDate && eDate) {
        const start = sDate <= eDate ? sDate : eDate;
        const end = sDate <= eDate ? eDate : sDate;
        const rentangText = formatRentangPair(start, end);
        const labelMinggu = mingguVal || getWeeklyRangeFromDate(end).mingguKe;
        previewEl.innerText = `PERIODE: ${rentangText} • ${labelMinggu}`;
    } else if (sDate) {
        const wr = getWeeklyRangeFromDate(sDate);
        previewEl.innerText = `PERIODE: ${wr.rentang} • ${mingguVal || wr.mingguKe}`;
    } else {
        previewEl.innerText = 'PERIODE: Otomatis mengikuti tanggal pekerjaan terpilih (Senin s/d Minggu)';
    }
}

function toggleSelectAll(masterCb) {
    document.querySelectorAll('.report-cb').forEach(cb => {
        cb.checked = masterCb.checked;
    });
    updateBtn();
}

function formatPrintDate(dateInput) {
    if (!dateInput || dateInput === '-') return '-';
    const monthNamesIndo = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni",
        "Juli", "Agustus", "September", "Oktober", "November", "Desember"
    ];
    if (typeof dateInput === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(dateInput.trim())) {
        const parts = dateInput.trim().split('-');
        const year = parts[0];
        const monthIdx = parseInt(parts[1], 10) - 1;
        const day = parts[2].padStart(2, '0');
        if (monthIdx >= 0 && monthIdx < 12) {
            return `${day} ${monthNamesIndo[monthIdx]} ${year}`;
        }
    }
    const d = new Date(dateInput);
    if (!isNaN(d.getTime())) {
        const day = String(d.getDate()).padStart(2, '0');
        const month = monthNamesIndo[d.getMonth()];
        const year = d.getFullYear();
        return `${day} ${month} ${year}`;
    }
    return dateInput;
}

async function prepareContent() {
    const selectedIds = Array.from(document.querySelectorAll('.report-cb:checked')).map(cb => parseFloat(cb.value));
    
    const rawData = await localforage.getItem('lapdok_history');
    let dbHistory = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? JSON.parse(rawData || '[]') : []);
    
    let legacyData = [];
    const oldHistory = localStorage.getItem('lapdok_history');
    if (oldHistory) try { legacyData = JSON.parse(oldHistory); if(!Array.isArray(legacyData)) legacyData = []; } catch(e){}

    const currentIds = dbHistory.map(h => h.id);
    const uniqueLegacy = legacyData.filter(h => !currentIds.includes(h.id));
    const combinedHistory = [...dbHistory, ...uniqueLegacy];

    const reports = combinedHistory.filter(h => selectedIds.includes(h.id));
    const target = document.getElementById('print-content-target');
    target.innerHTML = '';
    
    let allItems = [];
    reports.forEach(r => {
        if (Array.isArray(r.data)) {
            r.data.forEach(d => {
                // Attach report-level info to each item if it's lembur
                if (r.type === 'lembur') {
                    d.reportType = 'lembur';
                    d.monthLabel = r.monthLabel;
                }
                allItems.push(d);
            });
        } else if (r.type === 'lembur' && r.fileData) {
            // Handle legacy lembur data (single file)
            allItems.push({
                reportType: 'lembur',
                monthLabel: r.monthLabel || 'Laporan Lembur',
                addr: 'N/A (Laporan Lembur)',
                desc: `File: ${r.fileName || 'Laporan'}. Ket: ${r.keterangan || '-'}`,
                p1: r.fileData.startsWith('data:image') ? r.fileData : null,
                p2: null,
                p3: null,
                workDate: r.date
            });
        }
    });
    allItems.sort((a, b) => new Date(a.workDate) - new Date(b.workDate));

    let mapInitJobs = [];

    function parseCoords(gpsStr) {
        if (!gpsStr) return null;
        let str = gpsStr;
        if (str.includes('query=')) {
            str = str.split('query=')[1];
        }
        const parts = str.split(',');
        if (parts.length >= 2) {
            const lat = parseFloat(parts[0]);
            const lng = parseFloat(parts[1]);
            if (!isNaN(lat) && !isNaN(lng)) {
                return { lat, lng };
            }
        }
        return null;
    }

    const itemsPerPage = 1;
    const totalPages = Math.ceil(allItems.length / itemsPerPage) || 1;

    for (let i = 0; i < allItems.length; i += itemsPerPage) {
        const page = document.createElement('div');
        page.className = 'page-container';
        const chunk = allItems.slice(i, i + itemsPerPage);
        const isLembur = reports[0]?.type === 'lembur';
        
        let html = `
            <div class="print-main-header" style="${isLembur ? 'background:#e67e22;' : ''}">
                <h1>${isLembur ? `LAPORAN LEMBUR PEKERJAAN ${reports[0].subBidang || ''}` : 'DOKUMENTASI LAPORAN KINERJA'}</h1>
            </div>`;
        
        chunk.forEach((item, itemIdx) => {
            const officerText = item.officer || '-';
            const formattedDate = formatPrintDate(item.workDate);

            let locationHTML = '';
            const displayAddress = item.lokasiObjek || item.addr;
            if (displayAddress && displayAddress !== "Alamat otomatis..." && !displayAddress.includes("Menerjemahkan")) {
                locationHTML += `<div style="margin-bottom:3px; color:#222; font-weight:600;">${displayAddress}</div>`;
            }

            const coords = parseCoords(item.gps);
            if (item.gps || coords) {
                let coordsText = item.gps;
                let mapsUrl = item.gps;
                if (coords) {
                    coordsText = `${coords.lat}, ${coords.lng}`;
                    mapsUrl = `https://www.google.com/maps/search/?api=1&query=${coords.lat},${coords.lng}`;
                } else if (item.gps.includes('query=')) {
                    coordsText = item.gps.split('query=')[1];
                } else if (item.gps.includes(',')) {
                    mapsUrl = `https://www.google.com/maps/search/?api=1&query=${item.gps}`;
                }
                locationHTML += `<div style="margin-top:2px; font-weight:bold; color:#2c3e50;">📍 Koordinat: ${coordsText}</div>`;
                locationHTML += `<div style="margin-top:2px;"><a href="${mapsUrl}" target="_blank" style="color:#2980b9; text-decoration:underline; word-break:break-all; font-size:8px;">${mapsUrl}</a></div>`;
                
                if (coords) {
                    const mapId = `pdf-sat-map-${i}-${itemIdx}`;
                    locationHTML += `
                    <div style="margin-top:4px;">
                        <div style="font-weight:bold; font-size:8px; color:#555; margin-bottom:2px;">🛰️ Pratinjau Peta Satelit (1:1):</div>
                        <div id="${mapId}" style="width:100%; aspect-ratio:1/1; max-height:150px; border:1px solid #000; border-radius:4px; overflow:hidden; background:#eee;"></div>
                    </div>`;
                    mapInitJobs.push({ id: mapId, lat: coords.lat, lng: coords.lng });
                }
            }
            if (!locationHTML) locationHTML = (displayAddress && displayAddress !== "Alamat otomatis...") ? displayAddress : '-';

            html += `
            <div class="print-job-item-merged">
                <!-- Kolom Kiri: 3 Foto Vertikal dengan Label di Atas Foto -->
                <div class="print-photos-col">
                    <div class="print-photo-block">
                        <div class="print-photo-lbl">SEBELUM</div>
                        <div class="print-img-box">
                            ${item.p1 ? `<img src="${item.p1}">` : '<div style="opacity:0.4; font-size:10px;">Tidak ada foto (Sebelum)</div>'}
                        </div>
                    </div>
                    <div class="print-photo-block">
                        <div class="print-photo-lbl">PROSES</div>
                        <div class="print-img-box">
                            ${item.p2 ? `<img src="${item.p2}">` : '<div style="opacity:0.4; font-size:10px;">Tidak ada foto (Proses)</div>'}
                        </div>
                    </div>
                    <div class="print-photo-block">
                        <div class="print-photo-lbl">SELESAI</div>
                        <div class="print-img-box">
                            ${item.p3 ? `<img src="${item.p3}">` : '<div style="opacity:0.4; font-size:10px;">Tidak ada foto (Selesai)</div>'}
                        </div>
                    </div>
                </div>

                <!-- Kolom Kanan: Informasi Pekerjaan yang Di-Merge -->
                <div class="print-info-col-merged">
                    <div class="print-info-row">
                        <span class="print-info-label">Nama Petugas</span>
                        <div class="print-info-value">${officerText}</div>
                    </div>
                    <div class="print-info-row">
                        <span class="print-info-label">Tanggal</span>
                        <div class="print-info-value">${formattedDate}</div>
                    </div>
                    <div class="print-info-row">
                        <span class="print-info-label">Lokasi / Koordinat</span>
                        <div class="print-info-value" style="font-size:8.5px;">${locationHTML}</div>
                    </div>
                    <div class="print-info-row" style="margin-top: 4px;">
                        <span class="print-info-label">Keterangan Pekerjaan</span>
                        <div class="print-info-value" style="white-space: pre-wrap; line-height: 1.4; color: #2c3e50; font-size: 10px;">${item.desc || '-'}</div>
                    </div>
                    ${item.alat ? `<div class="print-info-row" style="margin-top: 4px;">
                        <span class="print-info-label">Peralatan Digunakan</span>
                        <div class="print-info-value" style="white-space: pre-wrap; line-height: 1.4; color: #2c3e50; font-size: 10px;">${item.alat}</div>
                    </div>` : ''}
                    ${item.bahan ? `<div class="print-info-row" style="margin-top: 4px;">
                        <span class="print-info-label">Bahan</span>
                        <div class="print-info-value" style="white-space: pre-wrap; line-height: 1.4; color: #2c3e50; font-size: 10px;">${item.bahan}</div>
                    </div>` : ''}
                </div>
            </div>`;
        });
        html += `<div class="print-footer-page">Halaman ${Math.floor(i/itemsPerPage) + 1} dari ${totalPages}</div>`;
        page.innerHTML = html;
        target.appendChild(page);

        // Tambahkan Tanda Tangan HANYA jika ini halaman terakhir dan merupakan Laporan Lembur
        if (isLembur && i + itemsPerPage >= allItems.length) {
            const sigHtml = `
                <div class="print-signature">
                    <div class="sig-col">
                        Dibuat,<br>
                        Ka. Subid. ${reports[0].subBidang || '-'}<br>
                        <div class="sig-space"></div>
                        <div class="sig-name">&nbsp;</div>
                    </div>
                    <div class="sig-col">
                        Diperiksa,<br>
                        Kepala Bagian Teknik<br>
                        <div class="sig-space"></div>
                        <div class="sig-name">Simri Tangke Marissing, ST</div>
                    </div>
                </div>`;
            page.insertAdjacentHTML('beforeend', sigHtml);
        }
    }

    // Inisialisasi Peta Satelit Zoom Dekat
    setTimeout(() => {
        mapInitJobs.forEach(job => {
            const el = document.getElementById(job.id);
            if (el && typeof L !== 'undefined' && !el._leaflet_id) {
                try {
                    const m = L.map(job.id, {
                        center: [job.lat, job.lng],
                        zoom: 16,
                        zoomControl: false,
                        attributionControl: false,
                        dragging: false,
                        touchZoom: false,
                        scrollWheelZoom: false,
                        doubleClickZoom: false
                    });
                    L.tileLayer('https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}', {
                        maxZoom: 20,
                        maxNativeZoom: 20,
                        subdomains: ['mt0', 'mt1', 'mt2', 'mt3'],
                        crossOrigin: true
                    }).addTo(m);
                    L.marker([job.lat, job.lng]).addTo(m);
                    setTimeout(() => { m.invalidateSize(); }, 150);
                } catch(e) { console.error("Inisialisasi Peta Satelit PDF Gagal:", e); }
            }
        });
    }, 100);
}

async function triggerPrint() {
    const selectedIds = Array.from(document.querySelectorAll('.report-cb:checked')).map(cb => parseFloat(cb.value));
    if (selectedIds.length === 0) {
        Jarvis.pandu('pilih_data_dulu');
        return;
    }
    sessionStorage.removeItem('force_weekly_mode');
    sessionStorage.removeItem('custom_weekly_meta');
    sessionStorage.setItem('selected_print_ids', JSON.stringify(selectedIds));
    sessionStorage.setItem('auto_print', '1');
    window.location.href = "print-preview.html";
}

/**
 * Alur Baru: Simpan ID terpilih dan alihkan ke halaman Preview khusus PDF
 */
function triggerPDF() {
    const selectedIds = Array.from(document.querySelectorAll('.report-cb:checked')).map(cb => parseFloat(cb.value));
    
    if (selectedIds.length === 0) {
        Jarvis.pandu('pilih_data_dulu');
        return;
    }

    // Reset mode mingguan agar cetak/PDF biasa tetap mengikuti tipe asli laporan
    sessionStorage.removeItem('force_weekly_mode');
    sessionStorage.removeItem('custom_weekly_meta');

    // Simpan data terpilih ke session agar bisa dibaca halaman preview
    sessionStorage.setItem('selected_print_ids', JSON.stringify(selectedIds));
    
    Jarvis.pandu('memproses_pdf');
    
    // Alihkan ke halaman pratinjau khusus
    window.location.href = "print-preview.html";
}

/**
 * Gabungkan seluruh pekerjaan yang dicentang menjadi 1 Rekapitulasi Laporan Kinerja Mingguan
 */
function triggerWeeklyPDF() {
    const selectedIds = Array.from(document.querySelectorAll('.report-cb:checked')).map(cb => parseFloat(cb.value));
    if (selectedIds.length === 0) {
        Jarvis.pandu('pilih_data_dulu');
        return;
    }

    const kpiCategory = document.getElementById('weekly-kpi-select')?.value || 'it_kendala_mingguan';
    const dateStartVal = document.getElementById('weekly-date-start')?.value || '';
    const dateEndVal = document.getElementById('weekly-date-end')?.value || '';
    const mingguKeInput = document.getElementById('weekly-mingguke-input')?.value.trim() || '';
    const catatanEvaluasi = document.getElementById('weekly-catatan-input')?.value.trim() || '';

    let rentang = '';
    let mingguKe = mingguKeInput;
    const sDate = parseLocalDateOnly(dateStartVal);
    const eDate = parseLocalDateOnly(dateEndVal);
    if (sDate && eDate) {
        const start = sDate <= eDate ? sDate : eDate;
        const end = sDate <= eDate ? eDate : sDate;
        rentang = formatRentangPair(start, end);
        if (!mingguKe) {
            mingguKe = getWeeklyRangeFromDate(end).mingguKe;
        }
    }

    sessionStorage.setItem('selected_print_ids', JSON.stringify(selectedIds));
    sessionStorage.setItem('force_weekly_mode', '1');
    sessionStorage.setItem('custom_weekly_meta', JSON.stringify({
        kpiCategory,
        dateStart: dateStartVal,
        dateEnd: dateEndVal,
        rentang,
        mingguKe,
        catatanEvaluasi
    }));

    Jarvis.pandu('memproses_pdf');
    window.location.href = "print-preview.html";
}

async function sendToPresensi(event, id) {
    if (event) event.stopPropagation();
    let rawData = await localforage.getItem('lapdok_history');
    let dbHistory = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? JSON.parse(rawData || '[]') : []);
    let legacyData = [];
    const oldHistory = localStorage.getItem('lapdok_history');
    if (oldHistory) try { legacyData = JSON.parse(oldHistory); if(!Array.isArray(legacyData)) legacyData = []; } catch(e){}
    const item = [...dbHistory, ...legacyData].find(x => x.id === id);
    if (!item) return;

    let summaryText = "";
    if (Array.isArray(item.data) && item.data.length > 0) {
        summaryText = item.data.map(d => d.desc).filter(Boolean).join(". ");
        if (item.data[0].alat && !summaryText.includes(item.data[0].alat)) {
            summaryText += ` (Perangkat/Sistem: ${item.data[0].alat})`;
        }
    } else {
        summaryText = item.desc || item.keterangan || "Kegiatan pemeliharaan IT dan sistem diselesaikan 100%.";
    }

    try {
        await navigator.clipboard.writeText(summaryText);
    } catch(e) {}

    sessionStorage.setItem('selected_print_ids', JSON.stringify([id]));
    sessionStorage.setItem('auto_presensi_download', '1');
    sessionStorage.setItem('presensi_summary_text', summaryText);

    window.location.href = "print-preview.html";
}

async function copyKeteranganItem(event, id) {
    if (event) event.stopPropagation();
    let rawData = await localforage.getItem('lapdok_history');
    let dbHistory = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? JSON.parse(rawData || '[]') : []);
    let legacyData = [];
    const oldHistory = localStorage.getItem('lapdok_history');
    if (oldHistory) try { legacyData = JSON.parse(oldHistory); if(!Array.isArray(legacyData)) legacyData = []; } catch(e){}
    const item = [...dbHistory, ...legacyData].find(x => x.id === id);
    if (!item) return;

    let summaryText = "";
    if (Array.isArray(item.data) && item.data.length > 0) {
        summaryText = item.data.map(d => d.desc).filter(Boolean).join(". ");
        if (item.data[0].alat && !summaryText.includes(item.data[0].alat)) {
            summaryText += ` (Perangkat/Sistem: ${item.data[0].alat})`;
        }
    } else {
        summaryText = item.desc || item.keterangan || "Kegiatan pemeliharaan IT dan sistem diselesaikan 100%.";
    }

    navigator.clipboard.writeText(summaryText).then(() => {
        alert("✅ Teks Keterangan Realisasi berhasil disalin ke Clipboard!\n\n\"" + summaryText + "\"\n\nSilakan buka presensi.amertatoraya.com > Penyelesaian Laporan Tugas > Lapor Pekerjaan, lalu Tempel (Paste) di kolom 'Keterangan Realisasi'.");
    }).catch(() => {
        prompt("Salin teks di bawah ini secara manual:", summaryText);
    });
}

async function viewLembur(id) {
    const rawData = await localforage.getItem('lapdok_history');
    let dbHistory = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? JSON.parse(rawData || '[]') : []);
    const entry = dbHistory.find(h => h.id === id);
    
    if (entry && entry.fileData) {
        const newWindow = window.open();
        newWindow.document.write(`
            <html>
                <head><title>Lihat Laporan Lembur</title></head>
                <body style="margin:0; background:#333; display:flex; flex-direction:column; align-items:center;">
                    <div style="background:#fff; padding:20px; width:100%; box-sizing:border-box; display:flex; justify-content:space-between; align-items:center;">
                        <h2 style="margin:0;">${entry.monthLabel}</h2>
                        <button onclick="window.close()" style="padding:10px 20px; cursor:pointer;">Tutup</button>
                    </div>
                    <div style="flex-grow:1; width:100%; display:flex; justify-content:center; padding:20px; box-sizing:border-box;">
                        ${entry.fileData.startsWith('data:application/pdf') 
                            ? `<embed src="${entry.fileData}" type="application/pdf" width="100%" height="100%" />`
                            : `<img src="${entry.fileData}" style="max-width:100%; height:auto; box-shadow:0 0 20px rgba(0,0,0,0.5);" />`
                        }
                    </div>
                    <div style="background:#eee; padding:20px; width:100%; box-sizing:border-box;">
                        <strong>Keterangan:</strong><br>
                        ${entry.keterangan || '-'}
                    </div>
                </body>
            </html>
        `);
    }
}

async function restoreToEditor(id, type) {
    const rawData = await localforage.getItem('lapdok_history');
    let dbHistory = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? JSON.parse(rawData || '[]') : []);
    
    let legacyData = [];
    const oldHistory = localStorage.getItem('lapdok_history');
    if (oldHistory) try { legacyData = JSON.parse(oldHistory); if(!Array.isArray(legacyData)) legacyData = []; } catch(e){}

    const combinedHistory = [...dbHistory, ...legacyData];
    const entry = combinedHistory.find(h => h.id === id);
    
    if (entry) {
        await localforage.setItem('lapdok_draft', entry.data);
        await localforage.setItem('lapdok_edit_context', id);
        window.location.href = "form.html";
    }
}

async function deleteItem(e, id) { 
    e.stopPropagation(); 
    if(confirm("Hapus laporan?")) { 
        // 1. Hapus dari IndexedDB (Data baru)
        let h = await localforage.getItem('lapdok_history') || []; 
        await localforage.setItem('lapdok_history', h.filter(x=>x.id!==id)); 

        // 2. Hapus dari localStorage (Data lama/legacy)
        const oldHistory = localStorage.getItem('lapdok_history');
        if (oldHistory) {
            try {
                let parsedOld = JSON.parse(oldHistory);
                if (Array.isArray(parsedOld)) {
                    const newLegacy = parsedOld.filter(x => x.id !== id);
                    if (newLegacy.length !== parsedOld.length) {
                        localStorage.setItem('lapdok_history', JSON.stringify(newLegacy));
                        console.log(`[PDF Engine] Laporan legacy ID ${id} berhasil dihapus dari localStorage.`);
                    }
                }
            } catch(e) {}
        }

        await updateUI(); 
        Jarvis.pandu('hapus');
    } 
}

// Gunakan DOMContentLoaded agar lebih cepat muncul dibanding window.onload
document.addEventListener('DOMContentLoaded', async () => {
    console.log("PDF Engine Loaded. Checking database...");
    // Migrasi otomatis ke database dimatikan permanen berdasarkan request pengguna.
    // Data lama hanya akan di-render sebagai penggabungan visual di UI saja.
    
    const checkDataRaw = await localforage.getItem('lapdok_history');
    let checkData = [];
    if (typeof checkDataRaw === 'string') {
        try { checkData = JSON.parse(checkDataRaw); } catch(e) {}
    } else if (Array.isArray(checkDataRaw)) {
        checkData = checkDataRaw;
    }
    console.log("IndexedDB History found:", checkData.length, "records");
    
    await updateUI();
    setTimeout(() => {
        if (document.querySelectorAll('.report-cb').length > 0) {
            Jarvis.pandu('pilih_cetak');
        }
    }, 500);
});

function debugStorage() {
    let keys = [];
    for(let i=0; i<localStorage.length; i++) {
        keys.push(localStorage.key(i));
    }
    const history = localStorage.getItem('lapdok_history');
    let size = history ? history.length : 0;
    alert("Keys in localStorage: " + keys.join(", ") + "\nlapdok_history size: " + size);
}

async function exportData() {
    try {
        const history = await localforage.getItem('lapdok_history') || [];
        if (history.length === 0) return alert("Tidak ada data untuk diekspor.");
        
        const dataStr = JSON.stringify(history);
        const dataUri = 'data:application/json;charset=utf-8,' + encodeURIComponent(dataStr);
        
        const exportFileDefaultName = `LapDok_Backup_${new Date().toISOString().slice(0, 10)}.json`;
        
        let linkElement = document.createElement('a');
        linkElement.setAttribute('href', dataUri);
        linkElement.setAttribute('download', exportFileDefaultName);
        linkElement.click();
        Jarvis.pandu('selesai');
    } catch(e) {
        alert("Gagal mengekspor data.");
        console.error(e);
    }
}

async function importData(event) {
    const file = event.target.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = async (e) => {
        try {
            const importedData = JSON.parse(e.target.result);
            if (!Array.isArray(importedData)) throw new Error("Format tidak valid.");
            
            const currentHistoryRaw = await localforage.getItem('lapdok_history');
            let currentHistory = [];
            if (typeof currentHistoryRaw === 'string') {
                try { currentHistory = JSON.parse(currentHistoryRaw); } catch(err) {}
            } else if (Array.isArray(currentHistoryRaw)) {
                currentHistory = currentHistoryRaw;
            }

            // Gabungkan tanpa duplikat ID
            const currentIds = currentHistory.map(h => h.id);
            const dataToMigrate = importedData.filter(h => !currentIds.includes(h.id));
            
            if (dataToMigrate.length > 0) {
                await localforage.setItem('lapdok_history', [...currentHistory, ...dataToMigrate]);
                alert(`Berhasil memulihkan ${dataToMigrate.length} laporan baru!`);
                await updateUI();
            } else {
                alert("Semua data dalam file backup ini sudah ada di dalam aplikasi.");
            }
        } catch (err) {
            alert("File backup tidak valid atau rusak.");
            console.error(err);
        }
        // Bersihkan input file
        document.getElementById('import-file').value = '';
    };
    reader.readAsText(file);
}
