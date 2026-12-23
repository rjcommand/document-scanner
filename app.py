import os

os.environ["OPENCV_AVFOUNDATION_SKIP_AUTH"] = "1"

import base64
import plistlib
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

# Configuration
SAVE_DIR = Path.home() / "Documents" / "ScannedDocs"
SAVE_DIR.mkdir(parents=True, exist_ok=True)
CAMERA_INDEX = 1  # 0 is built-in MacBook webcam; 1 is typically iPhone Continuity Camera
PORT = 5050

# Shared state for receiving stills from the iPhone browser
LATEST_STILL = {"id": 0, "image": None, "width": 0, "height": 0}
STILL_LOCK = threading.Lock()


def get_local_ip() -> str:
    """Finds your laptop's LAN IP so your iPhone can connect over Wi-Fi."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


DESKTOP_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DocuScan Continuity Pro</title>
    <style>
        :root { --bg: #0f172a; --card: #1e293b; --text: #f8fafc; --accent: #3b82f6; --accent-hover: #2563eb; --border: #334155; }
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 20px; display: flex; justify-content: center; }
        .container { max-width: 920px; width: 100%; display: grid; grid-template-columns: 1.2fr 1fr; gap: 20px; }
        @media (max-width: 768px) { .container { grid-template-columns: 1fr; } }
        .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 20px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.3); }
        h2 { margin-top: 0; font-size: 1.1rem; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.05em; display: flex; justify-content: space-between; align-items: center; }
        .res-badge { font-size: 0.75rem; background: #0f172a; color: #38bdf8; padding: 3px 8px; border-radius: 999px; border: 1px solid var(--border); text-transform: none; }
        .preview-box { width: 100%; aspect-ratio: 3/4; background: #020617; border-radius: 8px; overflow: hidden; display: flex; align-items: center; justify-content: center; border: 1px dashed var(--border); margin-bottom: 15px; }
        .preview-box img { max-width: 100%; max-height: 100%; object-fit: contain; }
        label { display: block; font-size: 0.85rem; margin-bottom: 6px; color: #cbd5e1; font-weight: 500; }
        input[type="text"], input[type="number"] { width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 6px; border: 1px solid var(--border); background: #0f172a; color: var(--text); font-size: 0.95rem; margin-bottom: 15px; }
        input:focus { outline: none; border-color: var(--accent); }
        .row { display: grid; grid-template-columns: 2fr 1fr; gap: 10px; }

        .toggle-group { display: grid; grid-template-columns: 1fr 1fr; background: #0f172a; padding: 4px; border-radius: 8px; border: 1px solid var(--border); margin-bottom: 12px; }
        .toggle-option { text-align: center; padding: 8px; font-size: 0.85rem; font-weight: 600; border-radius: 6px; cursor: pointer; color: #94a3b8; transition: all 0.2s; user-select: none; }
        .toggle-option.active { background: var(--accent); color: white; }

        .mobile-box { display: none; background: #0f172a; border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 12px; font-size: 0.85rem; color: #cbd5e1; }
        .mobile-box code { display: block; background: #1e293b; padding: 8px; border-radius: 6px; color: #38bdf8; font-size: 0.9rem; margin: 6px 0; user-select: all; }

        button { width: 100%; padding: 12px; border: none; border-radius: 8px; font-size: 1rem; font-weight: 600; cursor: pointer; transition: background 0.2s; }
        .btn-capture { background: var(--accent); color: white; margin-bottom: 10px; }
        .btn-capture:hover { background: var(--accent-hover); }
        .btn-capture:disabled { background: #475569; cursor: not-allowed; }
        .btn-save { background: #10b981; color: white; }
        .btn-save:hover { background: #059669; }
        .btn-save:disabled { background: #475569; cursor: not-allowed; }
        .status { margin-top: 12px; font-size: 0.85rem; text-align: center; min-height: 20px; color: #38bdf8; word-break: break-word; }
        .hint { font-size: 0.75rem; color: #64748b; margin-top: -8px; margin-bottom: 15px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="card">
            <h2>1. Document Capture <span class="res-badge" id="resBadge">Waiting...</span></h2>
            <div class="preview-box" id="previewBox">
                <span style="color: #64748b;">No image captured yet</span>
            </div>

            <label>Capture Mode</label>
            <div class="toggle-group">
                <div class="toggle-option active" id="mode-stream" onclick="setCaptureMode('stream')">⚡ Continuity 4K</div>
                <div class="toggle-option" id="mode-still" onclick="setCaptureMode('still')">📱 iPhone Shutter</div>
            </div>

            <div class="mobile-box" id="mobileBox">
                Open this URL on your iPhone Safari (same Wi-Fi):
                <code>{{ mobile_url }}</code>
                One tap on your iPhone sends the photo directly here with no confirmation screen.
            </div>

            <button class="btn-capture" id="captureBtn" onclick="capturePhoto()">📸 Capture 4K Frame</button>
        </div>

        <div class="card">
            <h2>2. Naming, Tagging & Export</h2>
            <div class="row">
                <div>
                    <label for="template">Filename Template</label>
                    <input type="text" id="template" value="Document_{num}" oninput="updatePreviewName()">
                </div>
                <div>
                    <label for="counter">Next #</label>
                    <input type="number" id="counter" value="1" min="1" oninput="updatePreviewName()">
                </div>
            </div>
            <div class="hint" id="filenamePreview">Output: Document_001.pdf</div>

            <label>Output Format</label>
            <div class="toggle-group">
                <div class="toggle-option active" id="opt-pdf" onclick="setFormat('pdf')">PDF Document (.pdf)</div>
                <div class="toggle-option" id="opt-jpg" onclick="setFormat('jpg')">JPEG Image (.jpg)</div>
            </div>

            <label for="tags">Finder / Spotlight Tags (comma-separated)</label>
            <input type="text" id="tags" placeholder="e.g., Tax, Receipt, 2026">

            <label for="savePath">Destination Folder (Local or iCloud Drive)</label>
            <input type="text" id="savePath" value="{{ default_dir }}">

            <button class="btn-save" id="saveBtn" onclick="saveFile()" disabled>💾 Save as PDF</button>
            <div class="status" id="status"></div>
        </div>
    </div>

    <script>
        let currentImageB64 = null;
        let selectedFormat = 'pdf';
        let captureMode = 'stream';
        let lastStillId = 0;
        let pollTimer = null;

        function setCaptureMode(mode) {
            captureMode = mode;
            document.getElementById('mode-stream').classList.toggle('active', mode === 'stream');
            document.getElementById('mode-still').classList.toggle('active', mode === 'still');
            
            const btn = document.getElementById('captureBtn');
            const mobileBox = document.getElementById('mobileBox');

            if (mode === 'stream') {
                btn.style.display = 'block';
                mobileBox.style.display = 'none';
                stopPolling();
            } else {
                btn.style.display = 'none';
                mobileBox.style.display = 'block';
                startPolling();
            }
        }

        function startPolling() {
            if (pollTimer) return;
            document.getElementById('status').innerText = 'Listening for photo from iPhone...';
            pollTimer = setInterval(async () => {
                try {
                    const res = await fetch('/capture-still');
                    const data = await res.json();
                    if (data.id && data.id !== lastStillId && data.image) {
                        lastStillId = data.id;
                        currentImageB64 = data.image;
                        document.getElementById('resBadge').innerText = `${data.width} × ${data.height}`;
                        document.getElementById('previewBox').innerHTML = `<img src="data:image/jpeg;base64,${currentImageB64}" />`;
                        document.getElementById('saveBtn').disabled = false;
                        document.getElementById('status').innerText = `Received ${data.width}×${data.height} photo from iPhone!`;
                    }
                } catch (e) {}
            }, 600);
        }

        function stopPolling() {
            if (pollTimer) {
                clearInterval(pollTimer);
                pollTimer = null;
            }
        }

        function setFormat(fmt) {
            selectedFormat = fmt;
            document.getElementById('opt-pdf').classList.toggle('active', fmt === 'pdf');
            document.getElementById('opt-jpg').classList.toggle('active', fmt === 'jpg');
            document.getElementById('saveBtn').innerText = fmt === 'pdf' ? '💾 Save as PDF' : '💾 Save as JPG';
            updatePreviewName();
        }

        function formatFilename() {
            const tpl = document.getElementById('template').value || 'Scan_{num}';
            const num = String(document.getElementById('counter').value || 1).padStart(3, '0');
            const name = tpl.includes('{num}') ? tpl.replace('{num}', num) : `${tpl}_${num}`;
            return `${name.replace(/[^a-zA-Z0-9_-]/g, '_')}.${selectedFormat}`;
        }

        function updatePreviewName() {
            document.getElementById('filenamePreview').innerText = 'Output: ' + formatFilename();
        }

        async function capturePhoto() {
            const status = document.getElementById('status');
            const capBtn = document.getElementById('captureBtn');
            capBtn.disabled = true;
            status.innerText = 'Focusing & capturing 4K frame from iPhone...';

            try {
                const res = await fetch('/capture', { method: 'POST' });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || 'Capture failed');
                
                currentImageB64 = data.image;
                document.getElementById('resBadge').innerText = `${data.width} × ${data.height}`;
                document.getElementById('previewBox').innerHTML = `<img src="data:image/jpeg;base64,${currentImageB64}" />`;
                document.getElementById('saveBtn').disabled = false;
                status.innerText = `Captured at ${data.width}×${data.height}! Ready to save.`;
            } catch (err) {
                status.innerText = 'Error: ' + err.message;
            } finally {
                capBtn.disabled = false;
            }
        }

        async function saveFile() {
            if (!currentImageB64) return;
            const status = document.getElementById('status');
            const saveBtn = document.getElementById('saveBtn');
            saveBtn.disabled = true;
            status.innerText = `Saving ${selectedFormat.toUpperCase()}...`;

            try {
                const payload = {
                    image: currentImageB64,
                    filename: formatFilename(),
                    format: selectedFormat,
                    tags: document.getElementById('tags').value,
                    save_dir: document.getElementById('savePath').value
                };
                const res = await fetch('/save', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || 'Save failed');

                const counterEl = document.getElementById('counter');
                counterEl.value = parseInt(counterEl.value || 1, 10) + 1;
                updatePreviewName();
                status.innerText = `Saved: ${data.path}`;
            } catch (err) {
                status.innerText = 'Error: ' + err.message;
            } finally {
                saveBtn.disabled = false;
            }
        }
        updatePreviewName();
    </script>
</body>
</html>
"""

MOBILE_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>iPhone Instant Shutter</title>
    <style>
        * { box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #020617; color: #f8fafc; margin: 0; height: 100dvh; display: flex; flex-direction: column; overflow: hidden; }
        .top-bar { padding: 12px 16px; background: #0f172a; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1e293b; font-size: 0.85rem; }
        .badge { color: #38bdf8; font-weight: 600; }
        .viewfinder { position: relative; flex: 1; background: #000; display: flex; align-items: center; justify-content: center; overflow: hidden; }
        video { width: 100%; height: 100%; object-fit: cover; }
        .flash { position: absolute; inset: 0; background: white; opacity: 0; pointer-events: none; transition: opacity 0.15s; }
        .controls { padding: 20px; background: #0f172a; border-top: 1px solid #1e293b; display: flex; flex-direction: column; align-items: center; gap: 12px; }
        .shutter-ring { width: 76px; height: 76px; border-radius: 50%; border: 4px solid white; padding: 4px; cursor: pointer; display: flex; align-items: center; justify-content: center; background: transparent; }
        .shutter-inner { width: 100%; height: 100%; border-radius: 50%; background: white; transition: transform 0.1s; }
        .shutter-ring:active .shutter-inner { transform: scale(0.88); background: #38bdf8; }
        .status { font-size: 0.85rem; color: #94a3b8; text-align: center; min-height: 20px; }
        .fallback-link { font-size: 0.78rem; color: #64748b; text-decoration: underline; cursor: pointer; }
        input[type="file"] { display: none; }
    </style>
</head>
<body>
    <div class="top-bar">
        <span>📄 <strong>DocuScan Instant</strong></span>
        <span class="badge" id="camRes">Starting camera...</span>
    </div>

    <div class="viewfinder">
        <video id="video" autoplay playsinline muted></video>
        <div class="flash" id="flash"></div>
    </div>

    <div class="controls">
        <button class="shutter-ring" onclick="snapInstant()" aria-label="Take Photo">
            <div class="shutter-inner"></div>
        </button>
        <div class="status" id="status">Tap shutter for instant capture (no confirmation screen)</div>
        <label class="fallback-link">
            Need full 12MP–48MP native sensor? Tap here (requires "Use Photo")
            <input type="file" accept="image/*" capture="environment" onchange="uploadNative(this)">
        </label>
    </div>

    <canvas id="canvas" style="display:none;"></canvas>

    <script>
        const video = document.getElementById('video');
        const canvas = document.getElementById('canvas');
        const statusEl = document.getElementById('status');

        async function startCamera() {
            try {
                // Request highest 4K rear camera resolution supported by iOS Safari
                const stream = await navigator.mediaDevices.getUserMedia({
                    video: {
                        facingMode: { exact: "environment" },
                        width: { ideal: 4096 },
                        height: { ideal: 2160 }
                    },
                    audio: false
                });
                video.srcObject = stream;
                video.onloadedmetadata = () => {
                    document.getElementById('camRes').innerText = `${video.videoWidth}×${video.videoHeight}`;
                };
            } catch (err) {
                // Fallback if 'exact: environment' fails on desktop/older devices
                try {
                    const fallbackStream = await navigator.mediaDevices.getUserMedia({
                        video: { facingMode: "environment", width: { ideal: 3840 }, height: { ideal: 2160 } },
                        audio: false
                    });
                    video.srcObject = fallbackStream;
                    video.onloadedmetadata = () => {
                        document.getElementById('camRes').innerText = `${video.videoWidth}×${video.videoHeight}`;
                    };
                } catch (e) {
                    statusEl.innerText = "Camera blocked (iOS requires HTTPS or localhost for live viewfinder). Use native link below.";
                }
            }
        }

        async function snapInstant() {
            if (!video.videoWidth) return;

            // Visual shutter flash
            const flash = document.getElementById('flash');
            flash.style.opacity = '0.85';
            setTimeout(() => flash.style.opacity = '0', 120);

            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);

            statusEl.innerText = `Sending ${canvas.width}×${canvas.height} to laptop...`;
            canvas.toBlob(async (blob) => {
                const formData = new FormData();
                formData.append('photo', blob, 'instant.jpg');
                try {
                    const res = await fetch('/capture-still', { method: 'POST', body: formData });
                    const data = await res.json();
                    if (!res.ok) throw new Error(data.error || 'Upload failed');
                    statusEl.innerText = `Sent (${data.width}×${data.height})! Ready for next page.`;
                } catch (err) {
                    statusEl.innerText = 'Error: ' + err.message;
                }
            }, 'image/jpeg', 0.98);
        }

        async function uploadNative(input) {
            if (!input.files || !input.files[0]) return;
            statusEl.innerText = 'Uploading native 12MP+ photo...';
            const formData = new FormData();
            formData.append('photo', input.files[0]);
            try {
                const res = await fetch('/capture-still', { method: 'POST', body: formData });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || 'Upload failed');
                statusEl.innerText = `Sent native (${data.width}×${data.height})!`;
            } catch (err) {
                statusEl.innerText = 'Error: ' + err.message;
            }
            input.value = '';
        }

        startCamera();
    </script>
</body>
</html>
"""


def jpeg_to_pdf(jpeg_bytes: bytes, width: int, height: int) -> bytes:
    """Zero-dependency pure-Python wrapper that embeds raw JPEG bytes into a PDF 1.4 container."""
    content_stream = f"q\n{width} 0 0 {height} 0 0 cm\n/Im0 Do\nQ\n".encode("ascii")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R /Resources << /XObject << /Im0 4 0 R >> >> "
            f"/MediaBox [0 0 {width} {height}] /Contents 5 0 R >>\nendobj\n"
        ).encode("ascii"),
        (
            f"4 0 obj\n<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpeg_bytes)} >>\nstream\n"
        ).encode("ascii") + jpeg_bytes + b"\nendstream\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(content_stream)} >>\nstream\n"
        ).encode("ascii") + content_stream + b"endstream\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def apply_macos_tags(filepath: Path, tags: list[str]):
    """Applies native macOS Finder tags via xattr so Spotlight and iCloud index them."""
    if not tags:
        return
    try:
        plist_data = plistlib.dumps(tags, fmt=plistlib.FMT_BINARY)
        subprocess.run(
            ["xattr", "-wx", "com.apple.metadata:_kMDItemUserTags", plist_data.hex(), str(filepath)],
            check=True,
        )
    except Exception:
        pass


def encode_high_quality(img: np.ndarray) -> tuple[str, int, int]:
    height, width = img.shape[:2]
    encode_params = [
        int(cv2.IMWRITE_JPEG_QUALITY), 100,
        int(cv2.IMWRITE_JPEG_SAMPLING_FACTOR), cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444,
    ]
    _, buffer = cv2.imencode(".jpg", img, encode_params)
    return base64.b64encode(buffer).decode("utf-8"), width, height


@app.route("/")
def index():
    mobile_url = f"http://{get_local_ip()}:{PORT}/mobile"
    return render_template_string(DESKTOP_HTML, default_dir=str(SAVE_DIR), mobile_url=mobile_url)


@app.route("/mobile")
def mobile():
    return render_template_string(MOBILE_HTML)


@app.route("/capture", methods=["POST"])
def capture_stream():
    """Endpoint 1: Grabs a 4K frame directly from the Continuity Camera video feed."""
    cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_AVFOUNDATION)
    if not cap.isOpened():
        cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        return jsonify({"error": f"Could not open camera index {CAMERA_INDEX}. Ensure iPhone is unlocked/nearby or connected via USB."}), 500

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 3840)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 2160)
    cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)

    start = time.time()
    frame = None
    while time.time() - start < 1.2:
        ret, f = cap.read()
        if ret and f is not None:
            frame = f

    cap.release()

    if frame is None:
        return jsonify({"error": "Failed to grab frame from camera."}), 500

    b64_str, width, height = encode_high_quality(frame)
    return jsonify({"image": b64_str, "width": width, "height": height})


@app.route("/capture-still", methods=["GET", "POST"])
def capture_still():
    """
    Endpoint 2:
      - POST: Receives photo uploaded from iPhone (/mobile).
      - GET:  Polled by laptop UI to display the newly captured photo automatically.
    """
    if request.method == "POST":
        if "photo" not in request.files:
            return jsonify({"error": "No photo file received."}), 400
        raw_bytes = request.files["photo"].read()
        np_arr = np.frombuffer(raw_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if img is None:
            return jsonify({"error": "Could not decode uploaded image."}), 400

        b64_str, width, height = encode_high_quality(img)
        with STILL_LOCK:
            LATEST_STILL["id"] += 1
            LATEST_STILL["image"] = b64_str
            LATEST_STILL["width"] = width
            LATEST_STILL["height"] = height

        return jsonify({"status": "ok", "width": width, "height": height})

    with STILL_LOCK:
        return jsonify(LATEST_STILL)


@app.route("/save", methods=["POST"])
def save():
    data = request.json
    img_bytes = base64.b64decode(data["image"])
    fmt = data.get("format", "pdf").lower()
    if fmt not in ("pdf", "jpg"):
        fmt = "pdf"

    stem = Path(re.sub(r"[^a-zA-Z0-9_.-]", "_", data["filename"])).stem
    filename = f"{stem}.{fmt}"

    target_dir = Path(os.path.expanduser(data.get("save_dir", str(SAVE_DIR))))
    target_dir.mkdir(parents=True, exist_ok=True)
    output_path = target_dir / filename

    if fmt == "pdf":
        np_arr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        height, width = img.shape[:2]
        output_bytes = jpeg_to_pdf(img_bytes, width, height)
    else:
        output_bytes = img_bytes

    with open(output_path, "wb") as f:
        f.write(output_bytes)

    raw_tags = data.get("tags", "")
    tag_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
    apply_macos_tags(output_path, tag_list)

    return jsonify({"status": "success", "path": str(output_path)})


if __name__ == "__main__":
    # Note: iOS Safari requires HTTPS for getUserMedia() on non-localhost IPs.
    # Run with ssl_context='adhoc' (pip install pyopenssl) if you want the live instant viewfinder on iPhone.
    app.run(host="0.0.0.0", port=PORT, debug=False)
    # For HTTPS support, you can use the following line instead (required for one-touch photo upload from iPhone Safari):
    # app.run(host="0.0.0.0", port=PORT, debug=False, ssl_context="adhoc")