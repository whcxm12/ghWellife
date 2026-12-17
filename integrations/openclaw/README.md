# MyWellife OpenClaw integration

This package targets OpenClaw **2026.10.10 (7dc3350)** and Feishu **2026.10.10**.
It contains a Skill and a small trusted native plugin. `entry.mjs` uses the public
tool authoring metadata helper, then registers the explicit v2 factory from
`index.mjs`; the helper's ordinary v1 factory cannot provide the required guard.

## Scope and identity

Finalized Feishu original `RawBody` beginning `MyWellife ` or `MyWellife：` opens
the explicit workflow. Prepared `BodyForAgent` can contain transport decoration
and is not an entry/confirmation authority. After an explicit bound import
intent, `await_upload` opens a five-minute one-workbook window. An actual file
event may have only `[File: name.xlsx]` as its body, so the next canonical xlsx
attachment in this window can be claimed without a prefix, after rechecking the
current full binding. `cancel_upload` and expiry close the window. Waiting state
stores only a binding digest/expiry, never source identity. Wrong sender/chat/
account, group and unrelated files stay unclaimed. Upload only creates a preview.
Unrelated traffic follows the original dispatcher. There are no global channel
or group policy changes. The plugin checks fixed sender, native chat, account,
direct type and exact message id before business/file access. It converts direct
to the backend's p2p enum. Missing/ambiguous metadata fails closed.

`reply_dispatch` captures each message into its own closure and adopts the host
turn before starting a dedicated detached embedded run. Only the fresh child
run id travels in an out-of-band namespaced binding. The SDK can safely clone
that data when snapshotting tool policy. The official same-plugin `runContext`
JSON interface exchanges business intents and sanitized results between serving
and independently prepared registrations. The v2 factory requires the exact
minted agent/session pair, a canonical single-field run binding and its host
invocation guard. Ordinary runs, cross-agent/session bindings and expired runs
receive no tool. Run association is not source identity or native authority.

All business HTTP, attachment reads and settled dispatcher sends still execute
inside the original admitted message closure. Native callbacks, source identity,
secrets and paths never cross the JSON exchange. The original current-turn guard
and the child invocation guard both remain required. Removed/cancelled requests
cannot start effects; ending the child aborts pending backend transport before
the hook waits for it. At most eight requests are outstanding. Results are split
into JSON string fragments of at most16000 characters under the existing64MiB
response bound, then published only after every fragment is stored, so host
per-value JSON limits cannot truncate a preview. Child completion clears all
scratch data owned by this plugin for its fresh run; host terminal cleanup can
also remove it. No post-terminal availability or cross-process sharing is assumed.
Factory and effect checks also require a same-value scratch write to succeed:
the host rejects writes as soon as the child is closed, even during the brief
terminal cleanup window when old JSON may remain readable. This lifecycle check
supplements the original native event and invocation guards.
Sender/chat identity still comes exclusively from the bound current event.
Current-turn checks run before effects and after awaits. No identity is recovered
from body/session names or session-latest-message caches. A bounded in-memory
**business context** retains only sanitized user intent/public results for follow-up
upload/preview references; it is read after binding validation and never grants
identity or confirmation. Reload loses that convenience safely.

Public regressions exercise the SDK structured-clone pattern, independently
imported prepared registrations, expiry, cancellation, held HTTP transport and
large previews. The exact installed SDK must also pass its isolated provider/
backend loop; unit fixtures alone are not native Feishu acceptance evidence.

The dedicated run uses the existing configured model resolution, and only
`mywellife_business` is the sole allowed business capability. With the SDK's
default tool-search interface, the model sees its standard discovery/dispatch
controls and discovers this capability through them. The allowlist still limits
the underlying tools. The run has no shell, arbitrary file/URL,
browser, recipient or message-send tool. The bridge endpoint is host-configured
loopback only; token and binding files are private host inputs, never prompt data.
Keep the dedicated workspace free of credentials and production data.

## Backend request contract

The real current message id (1–96 ASCII identifier characters) prefixes each
request. Read-only actions append the first 24 hex characters of SHA256 of the
recursively key-sorted action/payload. Every preview/write/confirmation from one
source message uses the single `<message_id>-operation` slot, so a replay whose
model reparses a different payload conflicts instead of duplicating effects.
Workbook upload uses the exact source message id. Audits retain these parseable
source references. Confirmation requires a **new actual input** containing
`MyWellife 确认 <preview_id>`; no automatic same-turn confirmation is allowed.

Only current canonical host `media` paths can be uploaded, selected
by ordinal. Pending staging and differing attachment message identity are refused
before file read. Files must resolve within the configured inbound media root,
be xlsx, and fit 4MB. An export can only send an artifact generated in the current
turn, to the supplied dispatcher, with a settled visible receipt. A temporary
private file is removed after settlement. An admitted queue alone is never
reported as delivery. Unknown/pending sends do not retry automatically. Operational
logs contain only fixed stage/outcome enums; identity, body, private paths, token
and raw exceptions are not logged.

## Reviewable isolated installation

First build `npm pack --pack-destination <external-evidence-directory>`, record
archive SHA256, and transfer those exact bytes via verified SSH. Run:

```
openclaw plugins validate --root <unpacked-package> --json
openclaw --profile mywellife-acceptance plugins install <exact.tgz> --no-enable
```

An install-policy block is terminal. The actual CLI separately requires reviewed
non-ClawHub source confirmation (`--force`) and declared capability consent
(`--accept-capabilities`); only after reviewing the exact archive and ensuring
the isolated target is absent, these may be added while preserving `--no-enable`.
They do not authorize overwrite, policy bypass or activation. The raw manifest
explicitly records `reply_dispatch`, but the actual 2026.10.10 native manifest
loader does **not** project `hooks` into its capability consent summary (that
projection exists for bundle manifests). Its reported surface covers the one
business tool and Skill only, with no channel, provider, MCP, CLI or dangerous
flags. The single runtime `api.on('reply_dispatch')` registration and native
loopback/file operations require separate exact-source review. In this installed
SDK, `reply_dispatch` is absent from the hooks gated by `allowConversationAccess`;
that flag does not hide finalized event text from this handler. Enabling/loading
this reviewed source exposes that text to its native handler. Its boundary is
explicit MyWellife scope, event-derived complete binding, original current-turn
guards and settled fixed-dispatcher delivery. Never
report an empty hooks summary as hook approval.
The isolated profile
must have a dedicated workspace/agent and no production channel binding. Reuse
existing saved model/provider configuration through trusted operator preparation;
do not log in, refresh credentials or expose them in process arguments. Install
Skill explicitly into that agent with `skills install <package>/skills/mywellife
--agent mywellife-acceptance`. Check `skills info mywellife --agent
mywellife-acceptance --json` and inspect plugin runtime tools/hooks.

The following is the **only** primary-Gateway plugin configuration delta needed
for a real existing Feishu input (operator review/load required). Add the plugin
entry and its exact install record/allow entry using the supported installer;
do not replace unrelated entries or channel routing. This recommended entry omits
`allowConversationAccess`: it is not an SDK content gate for `reply_dispatch` in
2026.10.10. Existing installations require an operator-reviewed narrow change;
do not change their permissions or reload them as a diagnostic experiment.

```json
{
  "plugins": {"entries": {"mywellife-bridge": {
    "enabled": true,
    "config": {
      "bindingFile": "<private-acceptance>/binding.json",
      "secretFile": "<private-acceptance>/bridge-secret.json",
      "bridgeUrl": "http://127.0.0.1:<isolated-port>/mywellife/api/feishu/",
      "inboundMediaRoot": "<existing-feishu-staging-root>",
      "agentId": "mywellife-acceptance",
      "workspaceDir": "<isolated-agent-workspace>"
    }
  }}}
}
```

`binding.json` has sender_id/chat_id/account_id obtained from explicit existing
trusted configuration/pairing route metadata, never the first session found.
`bridge-secret.json` has token generated for the isolated backend only; both
files must be mode 0600 on Linux. Start an isolated MyWellife instance from the
same frozen candidate, using a separate JSON file and stock SQLite, loopback
port and virtual sample data; never replace/restart production MyWellife.

Before a primary-Gateway change, the operator records the exact package hash,
backs up its config without disclosing it, verifies the narrow diff, and loads
only the reviewed plugin. Rollback disables/removes only this plugin entry and
install record, restores only the matching pre-change configuration keys, and
stops only the isolated backend process. Existing Feishu/main-agent routes and
production application remain unchanged.

## Validation and remaining real-client steps

`node --test test/bridge.test.mjs` exercises the public plugin hook/factory and
real local HTTP transport with controlled fictional host events. Setting
`MYWELLIFE_OPENCLAW_ROOT` adds an exact installed SDK projection assertion;
this is controlled transport evidence, not real Feishu ingress. Static plugin
validate executes trusted authoring entry metadata, not a live Gateway turn.

After exact-candidate installation/loading and isolated health checks, the owner
must send actual MyWellife-prefixed private inputs: query, preview a fictional
new record, confirm its displayed id, inspect audit, correct/soft-delete/restore,
upload the six-sheet fictional workbook, supply actual missing seconds and
per-row historical reason consent, confirm the batch, and request a chosen
task+stock field/date export. Download the actual returned attachment and open
it in Excel. Check unbound/group refusal through actual authorized test sources.
Record value-free outcomes, versions, exact candidate/package hashes, file SHA256
and row/field counts. Do not retain raw sender/chat/message values or credentials.
Every remaining item must stay unchecked until observed; installation alone does
not pass the joint acceptance or authorize production MyWellife deployment.
