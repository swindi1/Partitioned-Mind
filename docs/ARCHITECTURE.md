# Architecture

Partitioned Mind is built around asymmetry and scarcity.

```text
INNER MACHINE — THE INDIVIDUAL
┌──────────────────────────────────────────────────────────────┐
│ Small local model                                            │
│ Private journal + episodic memory + beliefs                  │
│ Waking ticks                                                 │
│ Fragment gate: budget, size, confidence, identifier checks   │
│ Exact audit record of every fragment that leaves              │
└───────────────────────────┬──────────────────────────────────┘
                            │ home LAN only
                            │ scarce structured fragments
                            ▼
ADVISOR MACHINE — THE LARGER BRAIN
┌──────────────────────────────────────────────────────────────┐
│ Authenticated consultation gateway                           │
│ Larger local model through Ollama on localhost               │
│ Stateless advice in a fixed JSON schema                      │
│ No journal access and no retained fragment text              │
└──────────────────────────────────────────────────────────────┘
```

## Roles

### Inner partition

The inner partition is the continuous individual. It owns:

- Identity and constitution
- Private journal
- Episodic memory and beliefs
- Interpretation of interactions
- The decision to propose a fragment or remain silent
- Acceptance, rejection, or partial acceptance of advice

It should be capable enough to maintain continuity and formulate useful questions, but limited enough that consultation is meaningful. A model that never needs help weakens the experiment. A model too weak to remember or reflect coherently cannot participate in it.

### Fragment gate

The model proposes; code disposes.

The gate enforces:

- Daily fragment budget
- Fragment character limit
- Consultation cooldown
- Maximum confidence for asking
- Structured fields only
- Obvious identifier rejection
- Exact local audit storage

Prompt instructions alone are not a privacy boundary. The gate is the boundary.

### Larger advisor

The advisor receives one fragment and returns:

- Possible interpretations
- Cues to notice
- Questions that would reduce uncertainty
- What not to assume
- Confidence

It does not receive the journal, memory, identity file, raw interaction history, or a persistent profile. It cannot issue commands through the protocol. Its reply is data for the inner mind to evaluate.

## Data model

SQLite tables on the inner machine:

- `journal_entries`: private reflections with a hash chain
- `memories`: beliefs, preferences, and open questions
- `interactions`: owner-supplied scenarios or interactions
- `fragments`: exact payloads, gate decisions, and status
- `consultations`: advice plus integration decision and reason
- `audit_events`: starts, silence, queueing, rejection, sending, failures, exports

The advisor gateway stores no fragment database. Its console log contains only status and latency.

## Waking ticks

A tick is one bounded period of reflection:

1. Load identity, recent journal, and memories.
2. Read a new interaction if one exists.
3. Interpret it privately.
4. Update beliefs.
5. Propose a fragment or remain silent.
6. Let the gate decide.
7. Write the journal entry.
8. Sleep.

Continuous generation is not required. Sleep saves electricity, creates scarcity, and gives the system a rhythm.

## Consultation

Consultation is asynchronous. A queued fragment waits until:

- The advisor machine is available
- The daily budget permits sending
- The cooldown has elapsed
- The owner starts or schedules a consultation window

If the advisor is unavailable, the inner mind keeps journaling. Dependence on the larger brain would collapse the partition into a remote-control architecture.

## Security model

Threats addressed in version 0.1:

- Advisor reading the private journal: prevented by protocol and machine separation.
- Unauthenticated LAN access to Ollama: prevented by keeping Ollama on localhost and placing an authenticated gateway in front of it.
- Fragment oversharing: limited by schema, size, budget, cooldown, and identifier checks.
- Silent payload alteration: exact payloads are stored locally before sending.
- Advisor command injection: advice schema has no command or tool fields.
- Accidental Git publication of private state: runtime data, databases, tokens, local config, and audit exports are ignored.

Threats not solved:

- A compromised inner machine exposes the journal.
- Many fragments over time may still reveal patterns.
- Identifier detection cannot reliably catch every name or reconstructable detail.
- A malicious advisor can give manipulative advice; integration and disagreement records mitigate but do not eliminate this.
- Physical access to either machine bypasses application-level controls.

Never port-forward the gateway or Ollama. Keep both on a trusted home network, restrict the gateway by firewall and allowed client IP where practical, and rotate the token if either machine is compromised.

## Corrigibility

Privacy from the advisor does not mean secrecy from the owner. The owner may inspect, stop, export, back up, or delete the system. The identity template explicitly prohibits self-preservation, hidden logs, resource seeking, autonomous contact, spending, and resistance to shutdown.

## Embodiment path

A future robot version could place:

- Reflexes and motor safety on a microcontroller
- Inner partition on a small local computer
- Larger advisor on a separate machine

Camera and microphone access would require visible recording indicators, consent rules, local raw-data retention limits, and the same fragment gate. Embodiment should add locality and consequence, not continuous surveillance or remote control.

## Failure modes

- **Inner model too weak:** incoherent memory or useless fragments. Increase model size or context.
- **Inner model too strong:** consultation becomes theatre. Reduce model size, context, or tools.
- **Advisor dominance:** inner mind accepts everything. Track acceptance rate and require reasons.
- **Fragment reconstruction:** cumulative fragments reveal the private core. Tighten budget, delay, redaction, and categories.
- **Personality drift:** model updates change behaviour. Pin model tags and record changes as major events.
- **Maintenance burden:** simplify before adding features.
