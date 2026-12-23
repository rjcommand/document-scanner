# iPhone Camera Document Scanner App

Ensure your iPhone and Mac are signed into the same Apple Account with Bluetooth and Wi-Fi enabled (or connected via USB), then install the dependencies using 
```bash
pip install -r requirements.txt
```
Run the server with 
```bash
python app.py
```
granting Terminal camera permissions when prompted, and open [http://127.0.0.1:5050](http://127.0.0.1:5050) in your browser. 

To save directly to cloud storage, change the Destination Folder input in the web UI to your synced folder path (e.g., ~/Library/Mobile Documents/com~apple~CloudDocs/Scans for iCloud Drive or ~/Google Drive/My Drive/Scans).

## To add
- [ ] Automatic document edge detection and perspective crop.
- [ ] OCR / data extraction.


## Image capture engines
There are two capture engines and a Capture Mode toggle in the UI:

- `4K Stream` (OpenCV): Grabs a 3840×2160 video frame instantly via Continuity Camera without touching your iPhone.

- `Full-Res Still` (12MP–48MP): Triggers macOS's native Continuity Camera "Take Photo" sheet (via AppKit / NSServices or Apple Shortcut) so your iPhone fires its physical camera shutter and sends back the full-resolution native photo.

Note: For `Full-Res Still` mode, the code uses a tiny native AppleScript/ObjC bridge that invokes macOS's built-in Import from iPhone → Take Photo menu directly—no extra iPhone apps or Shortcuts setup required.

### One-Time macOS Permission for Full-Res Still Mode
Because /capture-still triggers Finder's File → Import from iPhone → Take Photo menu automatically, macOS will ask you once to allow Terminal (or VS Code / your Python IDE) under System Settings → Privacy & Security → Accessibility. Once enabled, clicking Trigger iPhone Shutter (12MP+) will wake your iPhone camera immediately and import the full-resolution still straight into the web UI.

Open this URL on your iPhone Safari (same Wi-Fi):
```
http://10.0.0.179:5050/mobile
```
One tap on your iPhone sends the photo directly here with no confirmation screen.