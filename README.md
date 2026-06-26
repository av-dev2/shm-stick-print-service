# SHM Sticker Print Service

A standalone Python API server that listens for incoming print requests from Frappe/ERPNext, processes sticker data, formats it into a sticker layout, and sends it to a local **thermal printer**. Includes a modern web dashboard for configuration, monitoring, and testing.

---

## Table of Contents

1. [Overview](#overview)
2. [Prerequisites](#prerequisites)
3. [Quick Start](#quick-start)
4. [Frappe Setup](#frappe-setup)
5. [Configuration](#configuration)
6. [Printer Setup](#printer-setup)
7. [Running as a Service](#running-as-a-service)
8. [Dashboard](#dashboard)
9. [API Endpoints](#api-endpoints)
10. [Troubleshooting](#troubleshooting)
11. [License](#license)

---

## Overview

```
┌──────────────────┐     POST /api/print_sticker      ┌────────────────────┐
│   Frappe Site     │ ──────────────────────────────► │  Print Service     │
│   (ERPNext)       │     (JSON Payload + Token)      │  (Python/Flask)    │
│                   │                                 │                    │
└──────────────────┘                                  │  ┌──────────────┐  │
                                                      │  │ Auth Wrapper │  │
                                                      │  └──────┬───────┘  │
                                                      │         │          │
                                                      │    Parsed Data     │
                                                      │         │          │
                                                      │  ┌──────▼───────┐  │
                                                      │  │   Printer     │  │
                                                      │  │   Module      │  │
                                                      │  └──────┬───────┘  │
                                                      └─────────┼──────────┘
                                                                │
                                                      ┌─────────▼──────────┐
                                                      │  Thermal Printer    │
                                                      │  (USB/Network/      │
                                                      │   Serial/Windows)   │
                                                      └────────────────────┘
```

**How it works:**

1. The service runs a local web server (default port 5556).
2. When a user requests a print from Frappe, Frappe sends an HTTP POST request to this service containing the sticker JSON payload.
3. The service verifies the request using a Bearer token (API Token).
4. The JSON payload is formatted into an ESC/POS layout (or plain text, depending on config).
5. The raw bytes are sent to the configured thermal printer.

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.9+ | 3.10+ recommended |
| Thermal Printer | — | USB, Network (ESC/POS), Serial, or Windows driver |

---

## Quick Start

### Windows

```batch
# 1. Clone or copy the project
# 2. Run the setup script
setup_windows.bat

# 3. Start the service
venv\Scripts\activate
python app.py

# 4. Open the dashboard
# Navigate to http://localhost:5556
```

### Linux

```bash
# 1. Clone or copy the project
# 2. Make the setup script executable and run it
chmod +x setup_linux.sh
./setup_linux.sh

# 3. Start the service
source venv/bin/activate
python app.py

# 4. Open the dashboard
# Navigate to http://localhost:5556
```

---

## Frappe Setup

This service does **not** poll Frappe. Instead, Frappe must be configured to send a POST request to this service.

### Authentication

1. Open the local web dashboard at `http://localhost:5556`.
2. Go to **Connection Settings** and copy the **API Token**.
3. In your Frappe app, configure the webhook or REST client to use this token in the `Authorization` header:
   ```
   Authorization: Bearer <API_TOKEN_HERE>
   ```

### CORS Setup
If Frappe is making requests directly from the client's browser, you must set the **Allowed Origin** in the Print Service dashboard to match your Frappe site's URL (e.g., `https://erp.example.com`). Use `*` to allow all origins during testing.

---

## Configuration

All settings are stored in `config.json` in the application directory. You can configure everything through the web dashboard at `http://localhost:5556`.

| Setting | Type | Default | Description |
|---|---|---|---|
| `api_token` | string | (Auto-generated) | Secret token that Frappe must send in the Authorization header |
| `allowed_origin` | string | `*` | CORS allowed origin (e.g. `https://erp.example.com`) |
| `printer_name` | string | `""` | Name of the selected printer |
| `printer_type` | string | `"windows"` | `"windows"`, `"network"`, `"serial"`, or `"usb"` |
| `printer_address` | string | `""` | IP:port (network) or device path (serial) |
| `print_data_type` | string | `"raw"` | `"raw"` (Thermal ESC/POS) or `"text"` (Plain text layout) |
| `paper_width` | int | `42` | Characters per line (42 for 80mm paper, 32 for 58mm) |

---

## Printer Setup

### Windows Printer

Use the Windows printer driver. The service sends raw data using `win32print`.

1. Install the printer driver from the manufacturer.
2. Ensure the printer appears in **Settings → Printers & Scanners**.
3. In the dashboard, select **Printer Type: Windows Printer**.
4. Click **Refresh** to list printers, then select your thermal printer.

### Network Printer (ESC/POS)

Connect directly via TCP/IP to an ESC/POS compatible thermal printer.

1. Find your printer's IP address (check printer settings or router).
2. The default ESC/POS port is **9100**.
3. In the dashboard, select **Printer Type: Network (IP)**.
4. Enter the address as `192.168.1.100:9100`.

### Serial Printer

Connect via a serial/COM port.

| OS | Example Address |
|---|---|
| Windows | `COM3` |
| Linux | `/dev/ttyUSB0` |

1. Connect the printer via USB-to-serial or RS-232.
2. In the dashboard, select **Printer Type: Serial**.
3. Enter the device path.

---

## Running as a Service

### Windows — Using NSSM

[NSSM](https://nssm.cc/) (Non-Sucking Service Manager) is the recommended way to run the service in the background on Windows.

```batch
# Download NSSM from https://nssm.cc/download
# Then install the service:

nssm install SHMStickerPrintService "C:\path\to\shm_sticker_print_service\venv\Scripts\python.exe" "C:\path\to\shm_sticker_print_service\app.py"
nssm set SHMStickerPrintService AppDirectory "C:\path\to\shm_sticker_print_service"
nssm set SHMStickerPrintService DisplayName "SHM Sticker Print Service"
nssm set SHMStickerPrintService Description "Automatic Pharmacy Sticker thermal printing service"
nssm set SHMStickerPrintService Start SERVICE_AUTO_START

# Start the service
nssm start SHMStickerPrintService

# To remove the service later:
nssm remove SHMStickerPrintService confirm
```

### Linux — Using systemd

The service comes with a built-in installer.
1. Run the service normally: `python app.py`
2. Go to the Dashboard at `http://localhost:5556`
3. Click "Start Service" under Service Controls to install the systemd user service.

---

## Dashboard

The web dashboard is accessible at **http://localhost:5556** and provides:

- **Connection Settings** — Configure CORS and copy the API Token
- **Print Settings** — Configure print layout settings, paper width, and uploaded logo
- **Printer Settings** — Select printer type, enumerate local printers, test printing
- **Service Controls** — Start/Stop the background API server
- **Print Log** — Real-time table of recent print jobs

---

## API Endpoints

### Internal Dashboard API
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Dashboard HTML page |
| `GET` | `/api/config` | Get current configuration |
| `POST` | `/api/config` | Save configuration |
| `GET` | `/api/printers` | List locally available printers |
| `POST` | `/api/service/start` | Start the background service |
| `POST` | `/api/service/stop` | Stop the background service |
| `POST` | `/api/test-print` | Send a test print to the configured printer |
| `POST` | `/api/upload_logo` | Upload a logo for the sticker header |

### Frappe/ERPNext Integration API
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/print_sticker` | Send sticker JSON payload for immediate printing. Requires `Authorization: Bearer <API_TOKEN>`. |

---

## Troubleshooting

### Connection Issues

| Problem | Solution |
|---|---|
| **Unauthorized (HTTP 401)** | Ensure Frappe is sending the exact `api_token` in the `Authorization: Bearer` header. |
| **CORS Errors** | Set `allowed_origin` to `*` or the exact origin of your Frappe site. |

### Printer Issues

| Problem | Solution |
|---|---|
| **No printers found** | Windows: Check printer driver installation. Linux: Check CUPS is installed. |
| **Garbled output** | Ensure the `print_data_type` correctly matches your printer ("raw" for thermal ESC/POS, "text" for standard/inkjet). |

---

## License

MIT License
