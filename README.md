# hermes-mistral-plan-quota

Haz que Hermes gaste la **cuota del plan** de Mistral (la grande, "Vibe") y no la cuota
chica de **API incluida**.

Un arreglo de configuración: sin plugin, sin parchear código, sin fork.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Gratis y de código abierto.** Sin registro, sin cuenta, sin telemetría, sin versión de
pago. Se usa, se copia y se modifica libremente bajo la licencia MIT — ver
[LICENSE](LICENSE).

**English version: [below](#english)**

---

# Español

## El problema

Los planes de Mistral traen dos cuotas mensuales separadas:

| Cuota | Tamaño típico | Qué cubre |
|---|---|---|
| **Vibe** | la grande ($150+ en Education/Pro) | uso desde productos y harness propios de Mistral |
| **API incluida** | la chica ($15) | llamadas desde tus apps y herramientas de terceros |

Desde el **1 de diciembre de 2026**, Mistral cuenta el uso de herramientas de terceros
contra la cuota **chica de API**. Hermes es una herramienta de terceros, así que la cuota
grande queda inalcanzable y la chica se agota en días.

Texto oficial del aviso de Mistral a usuarios de Vibe API:

> Usage made through non-Mistral products, such as third-party coding tools or harnesses,
> will count towards your monthly **free API allowance**, rather than your **Vibe allowance**.

## El arreglo

![El cuerpo del request decide qué cuota se cobra](docs/routing.svg)

Mistral decide la cuota según el **cuerpo del request**, no según la URL, ni el tipo de key,
ni el endpoint. Un request que lleva este metadata de ruteo se factura a la cuota del plan:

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

Después eliges el proveedor `mistral-plan` en el selector de modelos de Hermes (reinicia la
app para que recargue proveedores), o ejecuta:

```bash
hermes -z "hola" --provider mistral-plan -m mistral-vibe-cli-latest
```

Todos los modelos que ve tu key siguen disponibles: el proveedor los descubre de
`GET /v1/models`.

## Verifícalo — no lo tomes por fe

El endpoint de facturación es la única fuente de verdad. Mide antes y después de una llamada:

```bash
python verify.py --provider mistral-plan -m mistral-vibe-cli-latest
```

Salida real de una prueba que pasó:

```
BEFORE  vibe $0.70131 (0.4675%)   api $3.86422 (25.7615%)
AFTER   vibe $0.77611 (0.5174%)   api $3.86422 (25.7615%)

DELTA   vibe +$0.074796   api +$0.000000
PASS — the plan allowance was charged, the API allowance was not
```

![La misma llamada, dos destinos distintos: medido con /v1/billing/budget](docs/billing-delta.svg)

Un request sin el metadata mueve el contador de API. Corre el mismo comando contra un
proveedor sin `extra_body` para verlo tú mismo.

## Trampas

- **Revisa tus alias de modelo.** Un `model_alias` con `provider: custom` y
  `base_url: https://api.mistral.ai/v1` **no** lleva el metadata: gasta la cuota chica en
  silencio, aunque el proveedor esté bien configurado. Apunta cada alias al proveedor que
  tiene el `extra_body` (`provider: mistral-plan`) y quítale su `base_url` y `key_env`
  propios. Un solo alias así puede haber consumido la cuota entera sin aparecer en ninguna
  pantalla.
- **Los modelos de razonamiento necesitan la ruta de razonamiento.** No basta el metadata:
  un modelo que razona (`deepseek-v4-1-flash-1017`, GLM-5.x) solo se factura al plan si el
  request incluye `reasoning_effort`. Sin ese campo, el mismo modelo con el mismo metadata
  cae en la cuota chica. Medido: sin el campo `api +$0.004390`; con `reasoning_effort: high`
  `vibe +$0.000049, api +$0`.
- **Nunca dejes la cuota de API en cero.** Con ella en 0, Mistral rechaza también los
  requests atribuidos a Vibe (bug suyo, `mistral-vibe#1589`). Mantén unos dólares de margen.
- **Rotar la key invalida la anterior.** Crear una key "de repuesto" revoca la que funciona.
  Ten exactamente una.
- **`reasoning_effort` puede ser rechazado.** Los modelos `mistral-vibe-cli-*` aceptan solo
  `high` y `none`; mandar `medium` devuelve HTTP 400 *"reasoning_effort medium is not
  supported for this model"*. Si te pasa, pon el nivel de razonamiento en `high` o `none`
  para ese modelo, o usa el plugin comunitario, que ajusta el nivel por familia de modelo.
- **Reinicia el gateway después de activar o desactivar un plugin, antes de medir.** Hermes
  descarga el proveedor del plugin al instante, pero deja sus hooks vivos hasta
  `hermes gateway restart`. Un plugin viejo puede servir la llamada que intentas medir y dar
  un resultado falso en cualquier dirección.
- **Mide en un momento tranquilo.** Los contadores se liquidan con retraso y cualquier
  llamada concurrente cae en la misma ventana. `verify.py` se niega a dar `PASS` con un delta
  menor a lo que cuesta un turno real, justamente por esto.
- **Es comportamiento no documentado.** Funciona hoy; Mistral puede cambiarlo sin aviso. La
  medición es lo que te dice si sigue vigente — nunca lo asumas.
- El catálogo de modelos se cachea por huella de credencial. Tras cambiar la key,
  caliéntalo: haz una llamada, o usa el refresco del selector de modelos.

## Si prefieres el plugin comunitario

[`nebneo/hermes-mistral-vibe`](https://github.com/nebneo/hermes-mistral-vibe) también
funciona, pero **no envía el metadata**. Habría que parchear `vibe_provider.py` a mano y
volver a aplicarlo en cada actualización. `AGENT.md` incluye el parche exacto. Prefiere la
ruta de configuración.

---

# English

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Free and open source.** No sign-up, no account, no telemetry, no paid tier. Use it, copy
it and modify it freely under the MIT license — see [LICENSE](LICENSE).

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

![The request body decides which allowance is charged](docs/routing.svg)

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

![The same call, two different destinations: measured with /v1/billing/budget](docs/billing-delta.svg)

A request without the metadata moves the API counter instead. Run the same command against a
provider without `extra_body` to see the difference for yourself.

## Pitfalls

- **Audit your model aliases.** A `model_alias` with `provider: custom` and
  `base_url: https://api.mistral.ai/v1` does **not** carry the metadata: it silently drains
  the small allowance even when the provider itself is configured correctly. Point each
  alias at the provider that holds the `extra_body` (`provider: mistral-plan`) and remove
  its own `base_url` and `key_env`. A single such alias can consume the whole allowance
  without showing up on any screen.
- **Reasoning models need the reasoning path.** The metadata alone is not enough: a reasoning
  model (`deepseek-v4-1-flash-1017`, GLM-5.x) is only billed to the plan when the request
  carries `reasoning_effort`. Without it, the same model with the same metadata lands in the
  small allowance. Measured: without the field `api +$0.004390`; with `reasoning_effort: high`
  `vibe +$0.000049, api +$0`.
- **Never let the API allowance reach zero.** With it at 0, requests attributed to the Vibe
  bucket are rejected too (Mistral bug, `mistral-vibe#1589`). Keep a few dollars of headroom.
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

Copyright (c) 2026 Benjamin Murga.
