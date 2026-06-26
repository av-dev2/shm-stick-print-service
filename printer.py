"""
Cross-platform thermal printer abstraction.

Supports listing and sending raw data to printers via:
  - Windows printing API  (win32print)
  - Network socket        (IP:port, typically ESC/POS port 9100)
  - Serial / device file  (COM port on Windows, /dev/ttyUSBx on Linux)
  - CUPS / USB on Linux   (lp -o raw)
"""

import os
import platform
import subprocess
import socket
import logging
from typing import Optional
try:
    from PIL import Image
except ImportError:
    Image = None

logger = logging.getLogger(__name__)

# ESC/POS command constants
ESC_INIT = b'\x1b\x40'              # Initialize printer
ESC_CENTER = b'\x1b\x61\x01'        # Center alignment
ESC_LEFT = b'\x1b\x61\x00'          # Left alignment
ESC_BOLD_ON = b'\x1b\x45\x01'       # Bold on
ESC_BOLD_OFF = b'\x1b\x45\x00'      # Bold off
ESC_CUT_PARTIAL = b'\x1d\x56\x41\x03'  # Partial cut with feed
ESC_DOUBLE_ON = b'\x1b\x21\x30'     # Double width + height
ESC_DOUBLE_OFF = b'\x1b\x21\x00'    # Normal size
LF = b'\x0a'                         # Line feed

# --------------------------------------------------------------------------- #
#  Conditional imports — win32print is only available on Windows
# --------------------------------------------------------------------------- #
IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    try:
        import win32print  # type: ignore[import-untyped]
    except ImportError:
        win32print = None  # type: ignore[assignment]
        logger.warning(
            "win32print not available — install pywin32 for Windows printer support."
        )
else:
    win32print = None  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
#  Printer discovery
# --------------------------------------------------------------------------- #

def list_printers() -> list[dict[str, str]]:
    """
    Enumerate locally available printers.

    On Windows uses win32print.EnumPrinters().
    On Linux  uses ``lpstat -p`` to query CUPS.

    Returns:
        A list of dicts with ``name`` and ``type`` keys, e.g.
        [{"name": "EPSON_TM_T88V", "type": "windows"}, ...]
    """
    printers: list[dict[str, str]] = []

    if IS_WINDOWS:
        printers.extend(_list_windows_printers())
    else:
        printers.extend(_list_cups_printers())

    return printers


def _list_windows_printers() -> list[dict[str, str]]:
    """List printers via the Windows printing subsystem."""
    if win32print is None:
        return []

    try:
        # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS = 0x02 | 0x04
        flags = 0x02 | 0x04
        raw = win32print.EnumPrinters(flags, None, 2)
        return [
            {"name": p["pPrinterName"], "type": "windows"}
            for p in raw
        ]
    except Exception as exc:
        logger.error("Failed to enumerate Windows printers: %s", exc)
        return []


def _list_cups_printers() -> list[dict[str, str]]:
    """List printers via CUPS (Linux/macOS)."""
    printers: list[dict[str, str]] = []
    try:
        result = subprocess.run(
            ["lpstat", "-p"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            for line in result.stdout.strip().splitlines():
                # Typical lpstat -p output:
                #   printer EPSON_TM_T88V is idle.  enabled since ...
                parts = line.split()
                if len(parts) >= 2 and parts[0].lower() == "printer":
                    printers.append({"name": parts[1], "type": "cups"})
    except FileNotFoundError:
        logger.info("lpstat not found — CUPS may not be installed.")
    except subprocess.TimeoutExpired:
        logger.warning("lpstat timed out while listing printers.")
    except Exception as exc:
        logger.error("Failed to list CUPS printers: %s", exc)

    return printers


# --------------------------------------------------------------------------- #
#  Sending raw data to a printer
# --------------------------------------------------------------------------- #

def send_to_printer(
    printer_name: str,
    printer_type: str,
    printer_address: str,
    raw_data: bytes,
    print_data_type: str = "raw",
) -> None:
    """
    Send raw byte data to a printer.

    Args:
        printer_name:    Name of the printer (for Windows/CUPS types).
        printer_type:    One of "windows", "network", "serial", "cups", "usb".
        printer_address: IP:port for network, device path for serial, ignored otherwise.
        raw_data:        The raw bytes to send.
        print_data_type: "raw" or "text". If "text", avoids raw/binary modes where possible.

    Raises:
        RuntimeError: If printing fails for any reason.
        ValueError:   If an unsupported printer_type is specified.
    """
    ptype = printer_type.lower().strip()

    if ptype == "windows":
        _send_windows(printer_name, raw_data)
    elif ptype == "network":
        _send_network(printer_address, raw_data)
    elif ptype == "serial":
        _send_serial(printer_address, raw_data)
    elif ptype in ("cups", "usb"):
        if print_data_type == "text":
            _send_cups_text(printer_name, raw_data)
        else:
            _send_cups(printer_name, raw_data)
    else:
        raise ValueError(
            f"Unsupported printer type: '{printer_type}'. "
            f"Use 'windows', 'network', 'serial', 'cups', or 'usb'."
        )


def _send_windows(printer_name: str, raw_data: bytes) -> None:
    """Send raw data via the Windows printing subsystem."""
    if win32print is None:
        raise RuntimeError(
            "win32print is not available. Install pywin32: pip install pywin32"
        )

    handle = None
    try:
        handle = win32print.OpenPrinter(printer_name)
        # Start a raw document — "RAW" datatype bypasses the driver
        win32print.StartDocPrinter(handle, 1, ("Pick Note", None, "RAW"))
        win32print.StartPagePrinter(handle)
        win32print.WritePrinter(handle, raw_data)
        win32print.EndPagePrinter(handle)
        win32print.EndDocPrinter(handle)
        logger.info("Printed to Windows printer '%s' (%d bytes).", printer_name, len(raw_data))
    except Exception as exc:
        raise RuntimeError(
            f"Failed to print to Windows printer '{printer_name}': {exc}"
        ) from exc
    finally:
        if handle is not None:
            try:
                win32print.ClosePrinter(handle)
            except Exception:
                pass


def _send_network(address: str, raw_data: bytes) -> None:
    """
    Send raw data over a TCP socket (ESC/POS network printer).

    The address should be in ``host:port`` format (e.g. ``192.168.1.100:9100``).
    """
    if ":" not in address:
        raise ValueError(
            f"Network printer address must be host:port, got: '{address}'"
        )

    host, port_str = address.rsplit(":", 1)
    try:
        port = int(port_str)
    except ValueError as exc:
        raise ValueError(f"Invalid port number in address '{address}'") from exc

    try:
        with socket.create_connection((host, port), timeout=10) as sock:
            sock.sendall(raw_data)
        logger.info("Printed to network printer %s (%d bytes).", address, len(raw_data))
    except socket.timeout as exc:
        raise RuntimeError(
            f"Connection to {address} timed out."
        ) from exc
    except OSError as exc:
        raise RuntimeError(
            f"Failed to send data to {address}: {exc}"
        ) from exc


def _send_serial(device_path: str, raw_data: bytes) -> None:
    """
    Send raw data to a serial device (COM port / /dev/ttyUSBx).

    Falls back to a direct file write if pyserial is not installed.
    """
    if not device_path:
        raise ValueError("Serial printer address (device path) is required.")

    # Try pyserial first for proper baud-rate control
    try:
        import serial  # type: ignore[import-untyped]
        with serial.Serial(device_path, baudrate=9600, timeout=5) as ser:
            ser.write(raw_data)
            ser.flush()
        logger.info("Printed to serial device %s via pyserial (%d bytes).", device_path, len(raw_data))
        return
    except ImportError:
        logger.debug("pyserial not installed — falling back to direct file write.")
    except Exception as exc:
        raise RuntimeError(
            f"Failed to write to serial device '{device_path}': {exc}"
        ) from exc

    # Fallback: direct file write (Linux / macOS)
    try:
        with open(device_path, "wb") as dev:
            dev.write(raw_data)
            dev.flush()
        logger.info("Printed to serial device %s via file write (%d bytes).", device_path, len(raw_data))
    except OSError as exc:
        raise RuntimeError(
            f"Failed to write to serial device '{device_path}': {exc}"
        ) from exc


def _send_cups(printer_name: str, raw_data: bytes) -> None:
    """
    Send raw data via CUPS using the ``lp`` command with raw mode.

    This is the standard approach on Linux for USB thermal printers
    managed through CUPS.
    """
    try:
        result = subprocess.run(
            ["lp", "-o", "raw", "-d", printer_name],
            input=raw_data,
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"lp command failed (exit {result.returncode}): {stderr}"
            )
        logger.info("Printed to CUPS printer '%s' (%d bytes).", printer_name, len(raw_data))
    except FileNotFoundError:
        raise RuntimeError(
            "The 'lp' command was not found. Is CUPS installed?"
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Printing to CUPS printer '{printer_name}' timed out."
        )

def _send_cups_text(printer_name: str, raw_data: bytes) -> None:
    """
    Send plain text data via CUPS using the ``lp`` command WITHOUT raw mode.
    This allows non-thermal standard printers (like Inkjet) to print the text.
    """
    try:
        result = subprocess.run(
            ["lp", "-d", printer_name],
            input=raw_data,
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"lp command failed (exit {result.returncode}): {stderr}"
            )
        logger.info("Printed to CUPS Text printer '%s' (%d bytes).", printer_name, len(raw_data))
    except FileNotFoundError:
        raise RuntimeError(
            "The 'lp' command was not found. Is CUPS installed?"
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Printing to CUPS Text printer '{printer_name}' timed out."
        )


# --------------------------------------------------------------------------- #
#  Image to ESC/POS bytes
# --------------------------------------------------------------------------- #

def get_image_bytes(image_path: str, max_width: int = 384) -> bytes:
    """
    Convert an image into ESC/POS raster bit-image commands.
    max_width must be a multiple of 8. 384 is typical for 58mm, 512 for 80mm.
    """
    if not Image or not os.path.exists(image_path):
        return b""
        
    try:
        img = Image.open(image_path)
        # Convert to black and white
        img = img.convert('1')
        
        # Resize maintaining aspect ratio
        w, h = img.size
        if w > max_width:
            ratio = max_width / float(w)
            new_h = int(float(h) * float(ratio))
            img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
            img = img.convert('1')
            
        w, h = img.size
        # Width in bytes
        x_L = (w + 7) // 8
        x_H = 0
        y_L = h % 256
        y_H = h // 256
        
        # GS v 0 raster bit image command
        header = b'\x1d\x76\x30\x00' + bytes([x_L, x_H, y_L, y_H])
        
        # Convert pixels to bits
        img_bytes = bytearray()
        pixels = list(img.getdata())
        for y in range(h):
            for x_byte in range(x_L):
                b = 0
                for bit in range(8):
                    x = x_byte * 8 + bit
                    if x < w:
                        # PIL '1' mode: 0 is black, 255 is white
                        # ESC/POS: 1 is print (black), 0 is don't print
                        if pixels[y * w + x] == 0:
                            b |= (1 << (7 - bit))
                img_bytes.append(b)
                
        return header + bytes(img_bytes) + LF
    except Exception as exc:
        logger.error("Failed to process image: %s", exc)
        return b""

# --------------------------------------------------------------------------- #
#  Sticker Builder
# --------------------------------------------------------------------------- #

def build_sticker(doc: dict, config: dict) -> bytes:
    """
    Build an ESC/POS sticker from the Frappe payload data.
    If print_data_type is text, it generates plain text without ESC/POS.
    """
    W = config.get("paper_width", 42)
    auto_cut = config.get("auto_cut", True)
    feed_lines = config.get("feed_lines", 3)
    logo_path = config.get("logo_path", "")
    is_text_only = config.get("print_data_type") == "text"

    p: list[bytes] = []
    sep = ("-" * W).encode("utf-8")
    
    # Use CRLF for text printing to ensure proper carriage return on all plain-text printers
    newline = b'\r\n' if is_text_only else LF

    def _text(s: str) -> None:
        p.append(s.encode("utf-8", errors="replace"))
        p.append(newline)

    # Init
    if not is_text_only:
        p.append(ESC_INIT)
    
    # Header Info & Logo
    if is_text_only and logo_path:
        _text(f" _________   Patient Name: {doc.get('patient_name', '')}")
        _text(f"|         |  Patient ID: {doc.get('patient_id', '')}")
        _text(f"|  LOGO   |  Phone #: {doc.get('phone_no', '')}")
        _text(f"|_________|  Date : {doc.get('date', '')}")
    else:
        if logo_path and os.path.exists(logo_path):
            p.append(ESC_CENTER)
            img_width = 200 if W < 42 else 250
            p.append(get_image_bytes(logo_path, max_width=img_width))
            p.append(LF)
            
        if not is_text_only:
            p.append(ESC_LEFT)
            p.append(ESC_BOLD_ON)
        
        _text(f"Patient Name: {doc.get('patient_name', '')}")
        _text(f"Patient ID: {doc.get('patient_id', '')}")
        _text(f"Phone #: {doc.get('phone_no', '')}")
        _text(f"Date : {doc.get('date', '')}")
    
    if not is_text_only:
        p.append(ESC_BOLD_OFF)
    
    p.append(sep)
    p.append(newline)
    
    # Medication
    meds = doc.get("medications", [])
    if meds:
        med = meds[0]
        name = med.get('name', '')
        qty = med.get('qty', '')
        dos = med.get('dosage', '')
        freq = med.get('frequency', '')
        
        if not is_text_only:
            p.append(ESC_BOLD_ON)
        
        _text(f"{name} / {dos} / {freq} / {qty}")
        
        if not is_text_only:
            p.append(ESC_BOLD_OFF)
            
    p.append(sep)
    p.append(newline)
    
    # Bottom Section (Boxes, Checkboxes, Signature)
    left_w = 10
    mid_w = 14
    right_w = W - left_w - mid_w - 4
    if right_w < 9:
        right_w = 9

    _text(f"|{' ' * left_w}| [ ] M  B[ ] |{' ' * right_w}|")
    _text(f"|{' ' * left_w}| [ ] A       |{'Signature'.center(right_w)}|")
    _text(f"|{'_' * left_w}| [ ] N  A[ ] |{'_' * right_w}|")

    p.append(sep)
    p.append(newline)

    # Feed & Cut
    for _ in range(feed_lines):
        p.append(newline)

    if auto_cut and not is_text_only:
        p.append(ESC_CUT_PARTIAL)

    return b"".join(p)

# --------------------------------------------------------------------------- #
#  Test print
# --------------------------------------------------------------------------- #

def send_test_print(
    printer_name: str,
    printer_type: str,
    printer_address: str,
    print_data_type: str = "raw",
) -> None:
    """
    Send a brief test page to verify printer connectivity.

    Args:
        printer_name:    Name of the printer.
        printer_type:    Printer type identifier.
        printer_address: Address (network/serial) or empty.
        print_data_type: "raw" or "text"

    Raises:
        RuntimeError / ValueError: If the test print fails.
    """
    test_content = (
        "================================\n"
        "  PICK NOTE PRINT SERVICE\n"
        "  ---- Test Print ----\n"
        "================================\n"
        "\n"
        "  Printer : {name}\n"
        "  Type    : {ptype}\n"
        "  Address : {addr}\n"
        "  Data    : {pdata}\n"
        "\n"
        "  If you can read this, the\n"
        "  printer is working correctly.\n"
        "\n"
        "================================\n"
        "\n\n\n"  # Feed a few blank lines so the paper can be torn
    ).format(
        name=printer_name,
        ptype=printer_type,
        addr=printer_address or "(local)",
        pdata=print_data_type,
    )

    raw_bytes = test_content.encode("utf-8")
    send_to_printer(printer_name, printer_type, printer_address, raw_bytes, print_data_type)
