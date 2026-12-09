# AGENT.md — instructions for an AI agent

You are fixing one thing: **make Hermes bill the Mistral plan allowance (the large Vibe
bucket) instead of the small Included API allowance.**

Work the steps in order. Do not skip the measurement in Step 6 — a fix you did not measure
is not a fix.

---

## Ground rules

- **Never print, echo, or log the API key.** Read it, use it, keep it out of output.
- **Never create a second key.** Creating one revokes the working one. Reuse the key that
  is already configured.
- **Stop and ask** if the user's key is missing, the plan has no Vibe allowance, or the
  billing endpoint rejects the key. Do not guess.
- This behaviour is **undocumented** on Mistral's side. It works today. The measurement is
  the only proof; never declare success from configuration alone.

---

## Step 0 — Check the premise

Ask the billing endpoint what the plan actually carries:

```bash
curl -sS https://api.mistral.ai/v1/billing/budget -H "Authorization: Bearer $KEY"
```

Expected shape:

```json
{"vibe_budget": {"usage_percentage": 0.46, "initial_budget": 150.0},
 "api_budget":  {"usage_percentage": 25.7, "initial_budget": 15.0}}
```

If `vibe_budget` is missing or `initial_budget` is 0, this repo does not apply — tell the
user their plan has no plan allowance and stop.

**Record `vibe_budget` and `api_budget` now.** You need this baseline.

## Step 1 — Locate Hermes (never hardcode a path)

The install directory changes on every auto-update. Resolve it:

```python
import glob
H = sorted(glob.glob("C:/Program Files/WindowsApps/NousResearchInc.HermesAgent_*/app/resources/agent-payload/bin/hermes.exe"))[-1]
```

`HERMES_HOME` is the Hermes data directory (holds `config.yaml` and `.env` in a desktop
install). Find it from the running process, `hermes config path`, or by locating
`config.yaml` next to `memories/MEMORY.md`.

## Step 2 — Read the key without exposing it

Look for `MISTRAL_API_KEY=` in `$HERMES_HOME/.env`. If absent, the user must supply it —
ask them to add it to that file themselves rather than pasting it in chat.

## Step 3 — Apply the configuration fix (the primary route)

This alone is enough. It is plain configuration and survives every update.
```bash
hermes config set providers.mistral-plan.base_url https://api.mistral.ai/v1 --force
hermes config set providers.mistral-plan.key_env MISTRAL_API_KEY --force
hermes config set providers.mistral-plan.api_mode chat_completions --force
hermes config set providers.mistral-plan.extra_body.metadata.call_source vibe_code --force
hermes config set providers.mistral-plan.extra_body.metadata.call_type main_call --force
```

Notes that save you a debugging round:

- `hermes config set` needs `--force` for keys its validator does not recognise. The warning
  is noise; the value is written and read.
- `hermes config unset` **rejects** `--force`. Do not pass it there.
- The agent cannot edit `config.yaml` directly — Hermes refuses those writes on purpose.
  Always go through the CLI.
- The **running desktop app does not reload providers**. It needs a restart before
  `mistral-plan` appears in the picker. Say so instead of sending the user back to a
  selector that cannot show it yet.

## Step 3b — Audit every existing Mistral alias (do not skip)

A provider with `extra_body` does nothing for a **model alias** that carries its own
`base_url`: the alias builds its own client and never sees the provider's metadata. Those
aliases drain the small allowance silently, and they are usually already in the config.

Find them:

```bash
rg -n -A4 "model_aliases:" "$HERMES_HOME/config.yaml"
```

For each alias whose `provider` is `custom` (or whose `base_url` is
`https://api.mistral.ai/v1`), repoint it at the metadata provider and drop its own
transport keys:

```bash
hermes config set model_aliases.<name>.provider mistral-plan --force
hermes config unset model_aliases.<name>.base_url
hermes config unset model_aliases.<name>.key_env
```

Verify by measuring one call through the alias, not through the provider:

```bash
python verify.py --prompt "Reply with exactly: OK"   # with -m <alias>
```

Real case: 881 turns had run through one such alias before anyone noticed, and the small
allowance was gone.

## Step 4 — Install and patch the community plugin (optional, fully automatic)

The config route above is enough, but some users want the plugin
[`nebneo/hermes-mistral-vibe`](https://github.com/nebneo/hermes-mistral-vibe) for its model
catalog and reasoning-effort mapping. **The plugin does not send the routing metadata**, so
without the patch it bills the small allowance. Do both install and patch, or skip the
plugin entirely — never install it unpatched and call the job done.

```bash
git clone --depth 1 https://github.com/nebneo/hermes-mistral-vibe "$HERMES_HOME/plugins/mistral-vibe"
hermes plugins enable mistral-vibe
```

Then add the key the plugin looks for, reusing the existing one (never a new key):

```python
# append to $HERMES_HOME/.env if MISTRAL_VIBE_API_KEY is not already there
MISTRAL_VIBE_API_KEY=<same value as MISTRAL_API_KEY>
```

Now patch `$HERMES_HOME/plugins/mistral-vibe/vibe_provider.py` in two places.

**4a. Add the metadata helper** next to the module constants (`MODEL`, `BASE`, `SLUG`, `UA`):

```python
VIBE_VERSION = '3.2.0'
import uuid as _uuid
_SESSION_ID = _uuid.uuid4().hex


def _vibe_metadata():
    """Body metadata that routes the request to the plan's Vibe bucket."""
    import platform
    import time
    return {
        'call_source': 'vibe_code',
        'call_type': 'main_call',
        'host_kind': 'local',
        'client_name': 'vibe_rs',
        'agent_entrypoint': 'cli',
        'version': VIBE_VERSION,
        'agent_version': VIBE_VERSION,
        'client_version': VIBE_VERSION,
        'session_id': _SESSION_ID,
        'message_id': 'rs-%x' % time.time_ns(),
        'os': platform.system().lower(),
        'arch': platform.machine().lower(),
    }
```

**4b. Inject it in `GuardedClient._create`, immediately AFTER the fixed-origin guard**, i.e.
right after the line that raises `RuntimeError('Provider restricted to its fixed origin and
request headers')` and BEFORE `key = dedicated_key()`:

```python
        # Injected AFTER the guard: callers still cannot smuggle their own extra_body.
        kwargs['extra_body'] = {'metadata': _vibe_metadata()}
```

Order matters. Injecting before the guard makes the plugin reject its own request; injecting
by replacing the guard removes the plugin's origin restriction.

Verify the edit parses before going on:

```bash
python -c "import ast;ast.parse(open('PLUGIN_DIR/vibe_provider.py').read())"
```

Warn the user once: **updating the plugin overwrites the patch** — it is a git checkout, so
`git diff` shows it and the patch has to be re-applied after every update.

## Step 5 — Warm the model catalog

The catalog is cached per credential fingerprint; a cold or rotated cache collapses the
picker to a single model. Warm it:

```python
from hermes_cli.models import cached_provider_model_ids
print(len(cached_provider_model_ids('mistral-vibe', force_refresh=True)))  # expect 30+
```

A plain `providers:` entry needs no such step — it discovers models from `GET /v1/models`.

## Step 6 — Measure. This is the step that decides.

One real call through Hermes, with the billing endpoint read immediately before and after:

```bash
python verify.py --provider mistral-plan -m mistral-vibe-cli-latest
```

or with the plugin:

```bash
python verify.py --provider mistral-vibe -m mistral-vibe-cli-latest
```

Pass criteria:

- `vibe_budget` increased, **and**
- `api_budget` is unchanged to the last decimal.

Real passing run:

```
BEFORE  vibe $0.70131 (0.4675%)   api $3.86422 (25.7615%)
AFTER   vibe $0.77611 (0.5174%)   api $3.86422 (25.7615%)
DELTA   vibe +$0.074796   api +$0.000000
```

If the API counter moved instead:

1. Re-check that `extra_body.metadata` really landed — `hermes config get providers.mistral-plan.extra_body`
   on the config route, or `git diff` on the plugin route.
2. Confirm the call actually used that provider (not a fallback). Hermes logs it:
   `rg "model=|provider=" $HERMES_HOME/logs/agent.log | tail`.
3. Re-run the measurement once. If it still fails, report failure — do not report success.

## Step 7 — Report

State plainly: what you changed, the before/after numbers, and whether the measurement
passed. If any step was skipped or failed, say so. Configuration is not evidence.

## Hard warnings to pass on to the user

- **Never let the API allowance reach zero.** At 0, requests attributed to the Vibe bucket
  are rejected too (Mistral bug, `mistral-vibe#1589`).
- **Never create a second key** — creating one revokes the working one.
- **This is undocumented behaviour.** It can change without notice; re-run the measurement
  if billing ever looks wrong.
