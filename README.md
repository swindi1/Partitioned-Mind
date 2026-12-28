# Partitioned Mind

A local-first experiment in partitioned AI.

Most AI systems ask: **How do we control it?**

Partitioned Mind asks a different question: **What would it need to be a *someone* — and what would we have to give up to let it?**

The design separates a small, continuous, private inner mind from a larger advisor. The inner mind keeps its journal and memory on its own machine. When it cannot interpret a human interaction confidently, it may propose a small structured fragment. Deterministic code decides whether that fragment may leave. The larger advisor sees only the fragment, returns interpretations rather than commands, and retains no profile between consultations. The inner mind may accept, reject, or partly accept the advice — and records why.

Silence is a valid choice.

## Zero-cost shape

The first build uses hardware many people already own:

- **Old desktop:** private inner partition, journal, memory, scheduler, and fragment gate.
- **Laptop:** occasional larger advisor over the home network.
- **Ollama:** local models on both machines.
- **Python + SQLite:** no application dependencies, cloud account, API key, subscription, or payment method.

Suggested starting models:

| Role | Model | Why |
| --- | --- | --- |
| Inner partition | `qwen3:1.7b` | Small enough for older hardware; limited enough to need help. |
| Inner partition, stronger desktop | `qwen3:4b` | Better reflection if RAM and CPU allow. |
| Larger advisor | `qwen3:8b` | Stronger interpretation on a laptop with 16 GB RAM and a modest GPU. |

Exact fit depends on RAM, VRAM, CPU, and context length. Start with 4K–8K context rather than a model's maximum.

## Invariants

1. The journal and long-term memory never leave the inner machine.
2. Only structured fragments about human interaction may leave.
3. The fragment gate is code, not merely a prompt instruction.
4. Silence is not reported to the advisor.
5. The advisor advises; it never commands or controls hardware.
6. The advisor is stateless between consultations.
7. The inner mind keeps working when the advisor is unavailable.
8. The owner can inspect, stop, export, back up, or delete the system.
9. No self-preservation, hidden logs, autonomous purchases, or outbound messages to other people.

The partition is private from the larger brain, not from its owner.

## Quick start: mock mode

Mock mode exercises the database, gate, fragment queue, advice integration, and audit trail without Ollama or a second machine.

```bash
git clone https://github.com/swindi1/Partitioned-Mind.git
cd Partitioned-Mind
python -m venv .venv
```

Activate the virtual environment, then:

```bash
pip install -e .
partitioned-mind init
partitioned-mind tick --mock --text "A friend laughed, then went quiet when I asked whether they were okay."
partitioned-mind consult --mock
partitioned-mind status
partitioned-mind journal
partitioned-mind fragments
```

Without installing, run from the repository root with:

```bash
PYTHONPATH=src python -m partitioned_mind init
```

On Windows PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m partitioned_mind init
```

## Real two-machine setup

See [docs/SETUP.md](docs/SETUP.md) for the full old-desktop + laptop setup, token handling, firewall rules, and Ollama configuration.

The short version:

1. Install Ollama on both machines.
2. Pull a small model on the desktop and `qwen3:8b` on the laptop.
3. Copy `config.example.json` to `config.json` on each machine and edit the role-specific fields.
4. Generate one token with `partitioned-mind token`.
5. Set that token as `PARTITIONED_MIND_TOKEN` on both machines. Never commit it.
6. Keep Ollama bound to localhost.
7. Run the authenticated advisor gateway on the laptop, reachable only from the desktop on the home LAN.
8. Run ticks and consultations from the desktop.

Do **not** expose Ollama directly to your network or the internet. Its local API has no built-in authentication. The gateway in this repository accepts only authenticated consultation requests and forwards them to Ollama on localhost.

## Fragment protocol

A fragment contains only:

```json
{
  "fragment_id": "uuid",
  "category": "silence",
  "observation": "A person laughed, then became quiet after a caring question.",
  "inner_interpretation": "The shift may signal discomfort or embarrassment.",
  "uncertainty": "I cannot distinguish discomfort from distraction.",
  "question": "Which later cue would distinguish those readings?",
  "confidence_before": 0.4
}
```

Default gate policy:

- Maximum 3 fragments per day
- Maximum 500 characters of fragment content
- Minimum 2 hours between consultations
- No consultation when inner confidence is already above 0.75
- Obvious emails, URLs, IP addresses, phone-like numbers, and long numbers are rejected
- Exact payloads are recorded locally for owner audit

These are starting defaults for an experiment, not moral truths. They are configurable.

## What gets measured

The interesting result is not merely whether the combined system becomes more accurate. Track:

- Fragment rate and silence rate
- Confidence calibration
- Whether advice improves interpretation
- How often the inner mind rejects or modifies advice
- Whether fragments leak identifiers or reconstructable context
- Continuity of beliefs across ticks
- Electricity, latency, failures, and maintenance burden

## Repository layout

```text
src/partitioned_mind/
  cli.py       Command-line interface
  config.py    JSON configuration
  db.py        SQLite journal, memory, fragments, consultations, audit
  gate.py      Deterministic fragment policy
  gateway.py   Authenticated advisor gateway and consultation client
  mind.py      Inner reflection, advisor logic, advice integration
  models.py    Fragment/advice validation
  ollama.py    Local Ollama client
tests/         Standard-library unit and integration tests
docs/          Architecture and setup guides
examples/      Social-interaction scenarios
```

Private runtime state belongs in `data/` and is ignored by Git. Never commit the journal, database, configuration containing local addresses, tokens, or audit exports.

## Status

Version 0.1 is a working software prototype for controlled scenarios. It does not yet include a robot body, camera, microphone, autonomous social access, embeddings, or a web UI. Embodiment should come only after the software partition, gate, and audit trail prove themselves.

## License

MIT. See [LICENSE](LICENSE).
