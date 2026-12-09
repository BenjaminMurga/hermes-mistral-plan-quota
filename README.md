# hermes-mistral-plan-quota

Make Hermes bill your **Mistral plan allowance** (the big Vibe bucket) instead of the
small **Included API** allowance.

A configuration-only fix. No plugin, no monkey-patching, no vendored fork.

---

## The problem

Mistral plans carry two separate monthly allowances:

| Allowance | Typical size | What it covers |
|---|---|---|
| **Vibe** | the large one ($150+ on Education/Pro) | usage from Mistral's own products and harnesses |
| **Included API** | the small one ($15) | calls from your own apps and third-party tools |

Since **2026-12-01** Mistral counts usage from third-party coding tools and harnesses
against the **small API allowance**. Hermes is a third-party harness, so the generous
bucket becomes unreachable and the small one drains in days.

Official wording, from Mistral's notice to Vibe API users:

> Usage made through non-Mistral products, such as third-party coding tools or harnesses,
> will count towards your monthly **free API allowance**, rather than your **Vibe allowance**.

## The fix

Mistral decides the bucket from the **request body**, not from the URL, the key type or the
endpoint. A request carrying this routing metadata is billed to the plan allowance:

```yaml
providers:
  mistral-plan:
    base_url: https://api.mistral.ai/v1
    key_env: MISTRAL_API_KEY
    api_mode: chat_completions
    extra_body:
      metadata:
        call_source: vibe_code
        call_type: main_call
```

Then select the `mistral-plan` provider in Hermes' model picker (restart the app so it
reloads providers) or run:

```bash
hermes -z "hello" --provider mistral-plan -m mistral-vibe-cli-latest
```

Every model the key can see stays available — the provider discovers them from
`GET /v1/models`.

## Verify it — do not take this on faith

The billing endpoint is the only source of truth. Measure before and after one call:

```bash
python verify.py --provider mistral-plan -m mistral-vibe-cli-latest
```

Real output from a passing run:

```
BEFORE  vibe $0.70131 (0.4675%)   api $3.86422 (25.7615%)
AFTER   vibe $0.77611 (0.5174%)   api $3.86422 (25.7615%)

DELTA   vibe +$0.074796   api +$0.000000
PASS — the plan allowance was charged, the API allowance was not
```

A request without the metadata moves the API counter instead. Run the same command
against a provider without `extra_body` to see the difference for yourself.

## Pitfalls

- **Never let the API allowance reach zero.** With it at 0, requests attributed to the
  Vibe bucket are rejected too (Mistral bug, `mistral-vibe#1589`). Keep a few dollars
  of headroom.
- **Rotating your key invalidates the old one.** Creating a "spare" key revokes the
  working one. Keep exactly one.
- **`reasoning_effort` can be rejected.** `mistral-vibe-cli-*` models accept only `high`
  and `none`; sending `medium` returns HTTP 400 *"reasoning_effort medium is not supported
  for this model"*. If you hit it, set Hermes' reasoning level to `high` or `none` for
  that model, or use the community plugin, which clamps the level per model family.
- **Restart the gateway after enabling or disabling a plugin, before you measure.**
  Hermes unloads a plugin's provider immediately but leaves already-wired platform hooks
  running until `hermes gateway restart`. A stale plugin can serve the call you are trying
  to measure and produce a false result in either direction.
- **Measure in a quiet moment.** The billing counters settle with a delay and any
  concurrent call lands in the same window. `verify.py` refuses to PASS on a delta smaller
  than a real turn costs for exactly this reason.
- **This is undocumented behaviour.** It works today; Mistral can change it without
  notice. The verification step is what tells you it still holds — never assume.
- The model catalog is cached per credential fingerprint. After changing keys, warm it:
  run any call once, or use Hermes' model picker refresh.

## If you use the community plugin instead

[`nebneo/hermes-mistral-vibe`](https://github.com/nebneo/hermes-mistral-vibe) also works,
but it does not send the metadata. You would have to patch `vibe_provider.py` by hand and
re-apply the patch after every plugin update. Prefer the configuration route above.

## License

MIT
