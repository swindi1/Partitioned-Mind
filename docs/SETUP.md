# Two-machine setup

This guide assumes:

- An older desktop or small computer for the inner partition
- A laptop or stronger computer for the larger advisor
- Both machines on the same trusted home network
- Python 3.11 or newer
- Ollama installed on both machines

No cloud account, API key, subscription, or payment method is required.

## 1. Install the application on both machines

```bash
git clone https://github.com/swindi1/Partitioned-Mind.git
cd Partitioned-Mind
python -m venv .venv
```

Activate the virtual environment:

- Linux/macOS: `source .venv/bin/activate`
- Windows PowerShell: `.venv\Scripts\Activate.ps1`
- Windows Command Prompt: `.venv\Scripts\activate.bat`

Then:

```bash
pip install -e .
```

## 2. Pull local models

On the inner machine, choose by RAM and CPU:

```bash
ollama pull qwen3:1.7b
```

Use `qwen3:4b` instead if the machine handles it comfortably.

On the advisor machine:

```bash
ollama pull qwen3:8b
```

Confirm Ollama answers locally on each machine before continuing.

## 3. Create configuration

On each machine:

```bash
cp config.example.json config.json
```

Windows PowerShell:

```powershell
Copy-Item config.example.json config.json
```

### Inner machine

Edit at least:

```json
{
  "inner_model": "qwen3:1.7b",
  "inner_ollama_url": "http://127.0.0.1:11434",
  "advisor_gateway_url": "http://ADVISOR_LAN_IP:8765/consult"
}
```

Replace `ADVISOR_LAN_IP` with the advisor machine's reserved home-network address.

### Advisor machine

Edit at least:

```json
{
  "advisor_model": "qwen3:8b",
  "advisor_ollama_url": "http://127.0.0.1:11434",
  "advisor_bind_host": "ADVISOR_LAN_IP",
  "advisor_bind_port": 8765,
  "advisor_allowed_client_ip": "INNER_LAN_IP"
}
```

Binding to the LAN address makes the gateway reachable from the inner machine. Binding to `0.0.0.0` also works, but a specific LAN address is narrower. Do not use a public address and do not configure router port forwarding.

Reserve both LAN addresses in the router's DHCP settings so they do not drift.

## 4. Generate and set the consultation token

On either machine:

```bash
partitioned-mind token
```

Set the same value as `PARTITIONED_MIND_TOKEN` on both machines.

Linux/macOS shell:

```bash
export PARTITIONED_MIND_TOKEN="paste-token-here"
```

Windows PowerShell:

```powershell
$env:PARTITIONED_MIND_TOKEN = "paste-token-here"
```

For a persistent setup, use your operating system's user environment-variable settings or a service manager's secret/environment mechanism. Do not put the token in `config.json`, source code, screenshots, or Git.

## 5. Initialize the inner machine

```bash
partitioned-mind init
partitioned-mind status
```

This creates:

```text
data/
  identity.md
  partitioned_mind.db
```

Read and edit `data/identity.md` deliberately. It is part of the experiment, not a magic prompt. Keep the corrigibility rules.

## 6. Start the advisor gateway

On the advisor machine, with the token set:

```bash
partitioned-mind advisor
```

Expected output resembles:

```text
Advisor gateway listening on http://192.168.1.50:8765/consult
Ollama should remain bound to localhost. Press Ctrl+C to stop.
```

Allow inbound TCP port 8765 through the advisor machine's firewall only on the private/home network and, where the firewall supports it, only from the inner machine's IP address.

Do not expose Ollama's port 11434. The gateway calls Ollama through localhost.

## 7. Run the first tick and consultation

On the inner machine, with the token set:

```bash
partitioned-mind tick --text "A friend laughed, then went quiet when I asked whether they were okay."
partitioned-mind fragments
partitioned-mind consult
partitioned-mind journal
partitioned-mind status
```

If the inner model chooses silence or the gate rejects its proposal, that is a valid result. Inspect the reason with:

```bash
partitioned-mind fragments
```

## 8. Audit what left

```bash
partitioned-mind export-audit --output audit-export.json
```

The export contains exact fragment payloads and audit events. Treat it as private. It is ignored by Git by default, but do not publish it casually.

## Scheduling

Version 0.1 does not install a daemon. Use your operating system's scheduler if desired:

- Windows Task Scheduler for ticks/consultation windows
- cron or systemd timers on Linux
- launchd on macOS

Start manually. Automation should follow a working manual loop, not precede it.

Suggested rhythm:

- A few waking ticks per day
- One consultation window when the advisor laptop is already on
- Sleep between ticks to save electricity

## Troubleshooting

### `PARTITIONED_MIND_TOKEN is not set`

Set the environment variable in the same terminal or service environment that launches the command. A token set in one PowerShell window does not automatically appear in another.

### Advisor gateway returns 401

The tokens differ, or the inner machine did not send the token. Regenerate and set the same value on both machines.

### Advisor gateway returns 403

`advisor_allowed_client_ip` does not match the inner machine's current LAN address. Reserve the address in DHCP and update the config.

### Could not reach Ollama

Confirm Ollama is running on the same machine as the command that failed and that the configured URL is `http://127.0.0.1:11434`. Pull the configured model if it is missing.

### Model did not return valid structured JSON

Small models sometimes fail structured output. Try:

- Lower temperature
- Shorter context
- A stronger inner model
- Re-running the tick

The application rejects malformed output rather than silently inventing a fragment.

### Consultation says cooldown or daily budget

That is the gate working. Wait, or deliberately change the policy in `config.json`. Use `--force` only for a conscious test override:

```bash
partitioned-mind consult --force
```

## Safety checklist

- [ ] Ollama bound to localhost
- [ ] Gateway reachable only on trusted LAN
- [ ] Firewall restricted to private network / inner machine
- [ ] No router port forwarding
- [ ] Token stored outside Git
- [ ] `data/` and database not committed
- [ ] Exact fragments auditable locally
- [ ] Owner can stop both processes immediately
