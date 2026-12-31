# Desktop console and mobile scanner

Follow the [installation guide](../README.md#quick-start) first. The computer runs the models. The capture page works on a phone or through **Devices → Use webcam** on the same computer. A fresh installation has an empty directory.

## Phone pairing

1. Prepare a public HTTPS origin that forwards to `http://127.0.0.1:8000`. For a shared domain, follow [the team setup](team-named-tunnel.md). For a domain you control, see the next section.
2. Put the Windows tunnel binary in `artifacts/tools/cloudflared.exe`. Create a local configuration from [the example](../demo.example.json) only if one is missing.

```powershell
if (-not (Test-Path demo.json)) { Copy-Item demo.example.json demo.json }
```

3. Set `public_url` to your HTTPS origin and `tunnel_name` to your tunnel name or assigned UUID. Keep credentials outside the repository. Keep your own database path. Use these model fields when upgrading.

```json
{
  "checkpoint": "artifacts/mobilenetv2_gdc/best.pt",
  "detector": "artifacts/dfg_detector.pt",
  "calibration": "artifacts/mobilenetv2_gdc/capture_report.json",
  "device": "cpu"
}
```

4. Remove obsolete `dinov2` and `identify_threshold` overrides to load the released encoder and best-of-three calibration. Back up an existing database and its associated `.pca.json` before changing models.
5. Run `uv run palmverify` or, with the Conda environment active, `palmverify`. Wait for **Tunnel online**. Scan the code with the phone camera and open it in Chrome or Safari. Allow camera access when you start a scan.
6. Keep the desktop service and tunnel running. Only pair trusted devices. A paired device can add, replace or delete records. Use **Devices → Pair again** to disconnect a device and rotate the pairing token.

### Set up your own named tunnel

Use a domain active in your Cloudflare account. Replace `palm.example.com` with your own host. Run the following commands from the repository root.

```powershell
.\artifacts\tools\cloudflared.exe tunnel login
.\artifacts\tools\cloudflared.exe tunnel create palmverify
.\artifacts\tools\cloudflared.exe tunnel route dns palmverify palm.example.com
```

Use the same hostname and tunnel name in `demo.json`. The launcher starts the tunnel alongside the API. For a tunnel you already operate, use `--no-tunnel` and enter the active HTTPS origin in **Devices**. Use `--no-browser` to suppress automatic browser opening. The optional `--quick` mode requests a temporary URL.

## Capture and identification

1. Click **Add person** on the desktop or **Enroll someone** on the phone. Enter a name, select the left or right hand and optionally choose an avatar. Use **People** to add the other hand or replace an existing template.
2. Select the first slot to open the camera. Show one palm, spread the fingers naturally and wait for a green guide. Tap the shutter. The camera closes and the upload continues in the background.
3. Take the other two shots with small changes in distance. Remove a pending sample to retake it. Keep the page open until the server has checked all three samples and saved the template. If a shot fails, follow the retake prompt. The previous template remains active until a replacement succeeds.
4. On the phone home screen tap **Start scan**. Hold still for automatic identification or disable **Auto scan** to use the shutter. After a result, move the palm out of view before scanning again. A low score ends the attempt with **No match**.
5. The console shows the last seven scans. **Diagnostics** shows the submitted frame, server landmarks, aligned ROI, timing and candidate scores. For a three-sample match, the highlighted sample corresponds to the winning score.

If automatic localization fails, the client can retry once. After repeated failures or a network error, check the last completed slot before resuming. A short interruption can recover the active task. Restarting the server requires pairing again.

### Feature plot

The optional PCA plot shows enrollment samples, mean templates and the latest query. It requires a compatible basis. Run `python -m experiments.prepare_demo_pca` with the appropriate local enrollment manifest and database. Check `--help` for paths. The command writes a `.pca.json` file beside the database. Restart to load it. Enrollment works without a plot. Re-enroll to save points for a new basis. Identification always uses the full embedding.

### Android wrapper

The [Android project](../web/android/README.md) opens the same camera page in WebView. Scan the desktop pairing code, grant camera permission, and use **Switch computer** to pair with another host. A new server session requires a fresh code.

## Connection troubleshooting

| Symptom | Check |
| --- | --- |
| Phone camera unavailable | Use the HTTPS origin in a standalone browser. Verify site permission and close any other active capture page. |
| QR code missing | Confirm the HTTPS origin and running tunnel in **Devices**. For local use, choose **Use webcam**. |
| Cloudflare error 1033 | Check the local console first, then the tunnel process, registered connections, DNS route and tunnel UUID. |
| Tunnel connection retries | Inspect DNS and proxy settings. A proxy or TUN virtual network can change how the connector resolves edge addresses. |
| Quick Tunnel returns 429 | Wait before retrying, or use a configured named tunnel. |
| Tracking module fails to load | Verify that the host serves `web/vendor/mediapipe/` and the hand model. Run `python -m experiments.download_landmarker` and reopen the page. |
| Scores change after upgrading | Verify model fingerprints, clear stale threshold overrides and re-enroll templates from different model versions. |

## Session API

The local console receives a control token. The QR code carries a pairing token. HTTP requests use bearer credentials and WebSocket setup uses a subprotocol. The active scanner receives an in-memory `scanner_key` per connection. Profile management requires `X-Scanner-Key`. Mobile task changes and deletions also carry `X-Task-Id`. A paired client can fetch the current result avatar with its pairing token.

| Request | Purpose |
| --- | --- |
| `GET /api/studio/bootstrap` | Local control token and initial state |
| `GET /api/studio/state` | Role-specific session snapshot |
| `GET /api/studio/feature-map` | Enrollment, template and latest query coordinates |
| `WS /ws?client_id=...` | State broadcasts and client pings |
| `POST /api/studio/qr` | Generate a pairing code |
| `POST /api/studio/connection` | Set the mobile HTTPS origin |
| `GET /api/people`, `GET /api/people/{id}/avatar` | Profiles, hand status and avatar |
| `POST /api/studio/enrollment` | Create an enrollment or replacement task |
| `POST /api/studio/capture` | Upload `photo`, `task_id`, `client_id` and a zero-based enrollment `slot` |
| `POST /api/identify` | Identify one photo outside enrollment |
| `DELETE /api/studio/samples/{sample_id}` | Remove an unsaved slot. Mobile requests include `client_id`. |
| `POST /api/studio/identify-mode` | Cancel enrollment and return to identification |
| `POST /api/studio/unpair` | Disconnect and rotate pairing credentials |
| `DELETE /api/people/{id}` | Delete a profile and all enrolled hands |
| `DELETE /api/people/{id}/hands/{side}` | Delete a single hand |

Snapshots carry a monotonic `sequence`. Apply only newer snapshots. `processing` lists active slots, `samples` holds completed slots in order, and `retakes` describes failed slots. The scanner fetches profiles on demand and watches `people_revision`. HTTP 409 signals a conflicting or stale request. HTTP 422 can include a retake reason and updated state. WebSocket close codes 4409 and 4401 mean an active scanner already exists or pairing must be renewed.
