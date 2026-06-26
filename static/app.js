/**
 * SHM Sticker Print Service — Dashboard JavaScript
 */

"use strict";

const $id = (id) => document.getElementById(id);

const DOM = {
    allowedOrigin:    $id("allowed-origin"),
    apiToken:         $id("api-token"),
    
    logoUpload:       $id("logo-upload"),
    btnUploadLogo:    $id("btn-upload-logo"),

    paperWidth:       $id("paper-width"),
    feedLines:        $id("feed-lines"),
    autoCut:          $id("auto-cut"),
    printDataType:    $id("print-data-type"),

    printerType:      $id("printer-type"),
    printerName:      $id("printer-name"),
    printerNameGroup: $id("printer-name-group"),
    printerAddress:   $id("printer-address"),
    printerAddrGroup: $id("printer-address-group"),
    btnRefreshPrint:  $id("btn-refresh-printers"),
    btnTestPrint:     $id("btn-test-print"),

    btnSaveConfig:    $id("btn-save-config"),
    btnToggleService: $id("btn-toggle-service"),

    statusDot:        $id("status-dot"),
    statusText:       $id("status-text"),

    statLastPrint:    $id("stat-last-print"),
    statLastError:    $id("stat-last-error"),

    logTableBody:     $id("log-table-body"),
    logCount:         $id("log-count"),

    toastContainer:   $id("toast-container"),
};

let isServiceRunning = false;
let refreshInterval  = null;

function showToast(message, type = "info", duration = 4000) {
    const icons = {
        success: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`,
        error:   `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`,
        info:    `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>`,
    };

    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.innerHTML = `${icons[type] || icons.info}<span>${escapeHtml(message)}</span>`;

    DOM.toastContainer.appendChild(toast);

    setTimeout(() => {
        toast.classList.add("removing");
        toast.addEventListener("animationend", () => toast.remove());
    }, duration);
}

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function setLoading(btn, loading) {
    if (loading) {
        btn.classList.add("loading");
        btn.disabled = true;
    } else {
        btn.classList.remove("loading");
        btn.disabled = false;
    }
}

async function apiFetch(url, options = {}) {
    const resp = await fetch(url, {
        headers: { "Content-Type": "application/json" },
        ...options,
    });
    const data = await resp.json();
    if (!resp.ok || data.error) {
        throw new Error(data.error || `HTTP ${resp.status}`);
    }
    return data;
}

function formatTimestamp(iso) {
    if (!iso) return "—";
    try {
        const d = new Date(iso);
        return d.toLocaleString();
    } catch {
        return iso;
    }
}

async function loadConfig() {
    try {
        const data = await apiFetch("/api/config");

        DOM.allowedOrigin.value = data.allowed_origin || "*";
        DOM.apiToken.value = data.api_token || "";
        
        DOM.paperWidth.value   = data.paper_width || 42;
        DOM.feedLines.value    = data.feed_lines || 3;
        DOM.autoCut.checked    = data.auto_cut !== false;
        
        DOM.printDataType.value = data.print_data_type || "raw";
        
        DOM.printerType.value  = data.printer_type || "windows";
        DOM.printerAddress.value = data.printer_address || "";
        updatePrinterUI();

        if (data.printer_name) {
            const opt = document.createElement("option");
            opt.value = data.printer_name;
            opt.textContent = data.printer_name;
            opt.selected = true;
            DOM.printerName.innerHTML = "";
            DOM.printerName.appendChild(opt);
        }
    } catch (err) {
        console.warn("Failed to load config:", err);
    }
}

async function saveConfig() {
    setLoading(DOM.btnSaveConfig, true);
    try {
        const body = {
            allowed_origin:       DOM.allowedOrigin.value.trim() || "*",
            api_token:            DOM.apiToken.value.trim(),
            paper_width:          parseInt(DOM.paperWidth.value, 10) || 42,
            feed_lines:           parseInt(DOM.feedLines.value, 10),
            auto_cut:             DOM.autoCut.checked,
            print_data_type:      DOM.printDataType.value,
            
            printer_type:         DOM.printerType.value,
            printer_name:         DOM.printerName.value,
            printer_address:      DOM.printerAddress.value.trim(),
        };

        if (!body.api_token) {
            showToast("Password is required.", "error");
            setLoading(DOM.btnSaveConfig, false);
            return;
        }

        await apiFetch("/api/config", { method: "POST", body: JSON.stringify(body) });
        showToast("Configuration saved successfully.", "success");
    } catch (err) {
        showToast(`Save failed: ${err.message}`, "error");
    } finally {
        setLoading(DOM.btnSaveConfig, false);
    }
}

async function uploadLogo() {
    if (!DOM.logoUpload.files.length) {
        showToast("Please select an image file first.", "error");
        return;
    }
    setLoading(DOM.btnUploadLogo, true);
    
    const formData = new FormData();
    formData.append("file", DOM.logoUpload.files[0]);
    
    try {
        const resp = await fetch("/api/upload_logo", {
            method: "POST",
            body: formData
        });
        const data = await resp.json();
        if (!resp.ok || data.error) {
            throw new Error(data.error || "Upload failed");
        }
        showToast("Logo uploaded successfully", "success");
    } catch (err) {
        showToast(`Upload failed: ${err.message}`, "error");
    } finally {
        setLoading(DOM.btnUploadLogo, false);
    }
}

async function fetchPrinters() {
    setLoading(DOM.btnRefreshPrint, true);
    try {
        const data = await apiFetch("/api/printers");
        const printers = data.printers || [];
        const currentPrinter = DOM.printerName.value;

        DOM.printerName.innerHTML = "";

        if (printers.length === 0) {
            const opt = document.createElement("option");
            opt.value = "";
            opt.textContent = "— No printers found —";
            DOM.printerName.appendChild(opt);
            showToast("No printers found on this system.", "info");
            return;
        }

        for (const p of printers) {
            const opt = document.createElement("option");
            opt.value = p.name;
            opt.textContent = `${p.name} (${p.type})`;
            if (p.name === currentPrinter) opt.selected = true;
            DOM.printerName.appendChild(opt);
        }

        showToast(`Found ${printers.length} printer(s).`, "success");
    } catch (err) {
        showToast(`Failed to list printers: ${err.message}`, "error");
    } finally {
        setLoading(DOM.btnRefreshPrint, false);
    }
}

function updatePrinterUI() {
    const ptype = DOM.printerType.value;
    if (ptype === "network" || ptype === "serial") {
        DOM.printerAddrGroup.style.display = "block";
        DOM.printerAddress.placeholder = ptype === "network"
            ? "192.168.1.100:9100"
            : "/dev/ttyUSB0 or COM3";
    } else {
        DOM.printerAddrGroup.style.display = "none";
    }

    if (ptype === "windows" || ptype === "cups") {
        DOM.printerNameGroup.style.display = "block";
    } else if (ptype === "network") {
        DOM.printerNameGroup.style.display = "none";
    } else {
        DOM.printerNameGroup.style.display = "block";
    }
}

async function testPrint() {
    setLoading(DOM.btnTestPrint, true);
    try {
        await apiFetch("/api/test-print", { method: "POST" });
        showToast("Test print sent successfully!", "success");
    } catch (err) {
        showToast(`Test print failed: ${err.message}`, "error");
    } finally {
        setLoading(DOM.btnTestPrint, false);
    }
}

async function toggleService() {
    setLoading(DOM.btnToggleService, true);
    try {
        if (isServiceRunning) {
            await apiFetch("/api/service/stop", { method: "POST" });
            showToast("Print service stopped.", "info");
        } else {
            await apiFetch("/api/service/start", { method: "POST" });
            showToast("Print service started!", "success");
        }
        await refreshStatus();
    } catch (err) {
        showToast(`Service action failed: ${err.message}`, "error");
    } finally {
        setLoading(DOM.btnToggleService, false);
    }
}

async function refreshStatus() {
    try {
        const data = await apiFetch("/api/status");
        isServiceRunning = data.running;

        DOM.statusDot.className  = `status-dot${data.running ? " running" : ""}`;
        DOM.statusText.textContent = data.running ? "Running" : "Stopped";

        const btnText = DOM.btnToggleService.querySelector(".btn-text");
        if (data.running) {
            btnText.textContent = "Stop Service";
            DOM.btnToggleService.className = "btn btn-danger btn-lg";
        } else {
            btnText.textContent = "Start Service";
            DOM.btnToggleService.className = "btn btn-success btn-lg";
        }
    } catch (err) {
        console.warn("Status refresh failed:", err);
    }
}

async function refreshLogs() {
    try {
        const data = await apiFetch("/api/logs");
        const logs = data.logs || [];

        DOM.logCount.textContent = `${logs.length} entr${logs.length === 1 ? "y" : "ies"}`;

        // Update Last Print and Last Error stats from logs
        const lastSuccess = [...logs].reverse().find((l) => l.status === "success");
        const lastError = [...logs].reverse().find((l) => l.status === "error");

        DOM.statLastPrint.textContent = lastSuccess
            ? formatTimestamp(lastSuccess.timestamp)
            : "\u2014";

        DOM.statLastError.textContent = lastError
            ? lastError.message || formatTimestamp(lastError.timestamp)
            : "None";

        if (logs.length === 0) {
            DOM.logTableBody.innerHTML = `
                <tr class="empty-row">
                    <td colspan="4">No print jobs yet. Ensure service is started.</td>
                </tr>`;
            return;
        }

        const rows = [...logs].reverse().map((log) => {
            const statusClass = log.status || "info";
            return `
                <tr>
                    <td>${escapeHtml(formatTimestamp(log.timestamp))}</td>
                    <td><span class="log-status ${statusClass}">${escapeHtml(log.status || "\u2014")}</span></td>
                    <td>${escapeHtml(log.message || "\u2014")}</td>
                    <td>${escapeHtml(log.detail || "\u2014")}</td>
                </tr>`;
        }).join("");

        DOM.logTableBody.innerHTML = rows;
    } catch (err) {
        console.warn("Log refresh failed:", err);
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    await loadConfig();
    await refreshStatus();
    await refreshLogs();
    fetchPrinters();

    DOM.btnUploadLogo.addEventListener("click", uploadLogo);
    DOM.printerType.addEventListener("change", updatePrinterUI);
    DOM.btnRefreshPrint.addEventListener("click", fetchPrinters);
    DOM.btnTestPrint.addEventListener("click", testPrint);
    DOM.btnSaveConfig.addEventListener("click", saveConfig);
    DOM.btnToggleService.addEventListener("click", toggleService);

    refreshInterval = setInterval(async () => {
        await refreshStatus();
        await refreshLogs();
    }, 10_000);
});
