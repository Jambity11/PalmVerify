# Sharing a domain across the team

Assign a separate tunnel and hostname to each computer. This keeps one teammate's pairing code from reaching another teammate's backend.

## Domain administrator

Download `cloudflared.exe` to `artifacts/tools/`. Once the domain is active, sign in from the administrator's computer.

```powershell
.\artifacts\tools\cloudflared.exe tunnel login
```

Create one tunnel per operator. Substitute your own subdomain and a unique name.

```powershell
.\artifacts\tools\cloudflared.exe tunnel create palmverify-member1
.\artifacts\tools\cloudflared.exe tunnel route dns palmverify-member1 pv-member1.example.com
```

Record the tunnel UUID. Privately transfer only the assigned `<UUID>.json` and its HTTPS hostname to the operator. Keep the account-level `cert.pem` with the administrator. Keep both files outside source control and shared archives. See [Cloudflare tunnel permissions](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/tunnel-permissions/).

## Operator

Open the local credential directory and place the assigned file there without renaming it.

```powershell
$tunnelDir = Join-Path $env:USERPROFILE '.cloudflared'
New-Item -ItemType Directory -Path $tunnelDir -Force | Out-Null
Invoke-Item -LiteralPath $tunnelDir
```

Put the tunnel executable in `artifacts/tools/`. From the repository root, create the local config if needed.

```powershell
if (-not (Test-Path -LiteralPath 'demo.json')) {
    Copy-Item -LiteralPath 'demo.example.json' -Destination 'demo.json'
}
```

Edit these fields in `demo.json`. Replace the example URL and use the UUID from the credentials filename, omitting `.json`. Keep the model and database fields from your existing config.

```json
{
  "public_url": "https://pv-member1.example.com",
  "tunnel_name": "<UUID>"
}
```

Run `uv run palmverify`, then [pair the phone](phone-console.md#phone-pairing). Stop the launcher with `Ctrl+C` after the demonstration. If changing operators, verify that the hostname, credential file and UUID match.
