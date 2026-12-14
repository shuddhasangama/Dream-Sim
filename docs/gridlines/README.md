# Gridlines sandbox handoff

DhaShu tested these three services in the Gridlines sandbox. This branch contains
standalone Python adapters and operator tools. It makes no changes to Signzy,
member verification, the app, workers or the database. A successful request
means a response was received. It does not establish anyone's identity.

## Run offline first

Use Python 3.11+ from the Dream-Sim root. The sandbox scripts and unittest suite
use the standard library. No credentials or network are needed for these commands.

```powershell
python -m unittest discover -s tests/gridlines -v
python -m tools.gridlines.digilocker_flow start
python -m tools.gridlines.digital_footprint
python -m tools.gridlines.name_match
python -m tools.gridlines.profile_flow both
```

The same scripts can be run by path, for example
`python .\tools\gridlines\profile_flow.py both`. The provider modules are
in `gridlines/`. The CLI and private file handling live in `tools/gridlines/`.
Tests in `tests/gridlines/` use synthetic responses and temporary folders.

## Requests and interpretation

Authenticated calls use `https://api.gridlines.io`, an API key, the API-Key
authentication type and a fresh reference ID per request. The account key
determines the environment. The shared host also accepts production keys.
These tools cannot distinguish key types. Check that the credential is labeled
**TEST** in Gridlines before entering it at the hidden prompt. The scripts ignore
inherited `ONGRID_API_KEY` values. Never put credentials in commands or files.

| Service | Request | What the result means |
| --- | --- | --- |
| GL10022 DigiLocker | POST `/digilocker/init` with `redirect_uri` and `consent` set to `Y`. The optional init-only tool also supports mobile and signup preferences. | Code 1000 needs a usable authorization URL and transaction ID. 1004 indicates completed authorization only. 1003 indicates denial. |
| GL10022 E-Aadhaar | GET `/digilocker/eaadhaar?json=true` with the same credential and saved transaction ID in `X-Transaction-ID`. | The parser recognizes 1011 with document data. Observed 1008 requires a matching transaction and recognized certificate structure. Conflicting IDs fail. No document signature or identity is verified. |
| GL10038 Digital Footprint | POST `/profile-api/mobile/digital-footprint`. Enter an Indian mobile number and optionally email and name. The adapter sends the ten digits as `phone` plus consent. | 1030 with usable `digital_profile_data` gives section and presence counts. Errors and unknown results are kept separate from accounts reported absent. |
| GL10046 Name Match | POST `/profile-api/utility/string-compare` with `string_1`, `string_2` and consent. | 1034–1036 report match categories. 1037 can return scores alone. A zero score is valid. No automatic verification or rejection follows. |

## Invoking the sandbox deliberately

Use a private workstation, approved test data and informed consent for each check.
Each authenticated request may use a credit. Check provider logs for an uncertain
outcome before retrying. Never run these commands on a server or in CI.

### DigiLocker and Aadhaar

Get an approved **sandbox** return URL from the provider or project owner.
The runner validates HTTPS syntax only. Do not supply a live member callback
or include private query parameters. The preview URL is deliberately unusable.
In PowerShell run the following and confirm with `START` only after checking consent.

```powershell
$callback = Read-Host "Approved sandbox HTTPS return URL"
python -m tools.gridlines.digilocker_flow start --redirect-uri "$callback" --send
```

Complete consent in the provider browser. Enter OTP or PIN only on the trusted
provider page. Once complete, run the next command and confirm with `FETCH`.

```powershell
python -m tools.gridlines.digilocker_flow fetch --send
```

Use `resume` to inspect the last init locally or `resume --open` to reopen its
private link. Use `--new-session` only for an intentional new start. A specific
`--session` must point to a JSON receipt inside the local results directory.
The optional `digilocker_init.py` tests init alone. Its default target with
`--send` is a documentation mock. Use synthetic data only and never give the
mock real identity inputs. The authenticated sandbox option is `--environment api`.

### Profile lookup

Choose either the combined command or one individual command. Running all three
would duplicate requests. The combined command validates both inputs first,
requires consent for both, then attempts each separately. Review each outcome.

```powershell
python -m tools.gridlines.profile_flow both --send
```

For one check only, use `python -m tools.gridlines.digital_footprint --send`
or `python -m tools.gridlines.name_match --send`. The confirmation words are
`BOTH`, `GL10038` or `GL10046`, respectively.

## Private output stays on the workstation

- `tools/gridlines/results/` is created at runtime. It is intentionally absent
  from Git. DigiLocker saves local session receipts, private URLs and the init
  response for recovery. Their contents are sensitive even before a document fetch.
- Profile requests and Aadhaar fetches omit raw response files by default.
  `--save-response` explicitly saves plaintext. DigiLocker fetch also accepts
  `--save-document`. Offline `inspect` can reprocess a saved fetch. Avoid
  `--show-details` and `--export-photo` unless authorized for private diagnostics.
  Profile inspection uses `python -m tools.gridlines.profile_flow inspect <file>`.
- Restrict local folder access, keep it out of synced drives and remove evidence
  when the test purpose ends. Never commit, force-add, attach, screenshot,
  upload or deploy responses, session links, photos, documents or credentials.
  Ignore rules protect generated paths and filenames, not arbitrary renamed copies.
  Share only synthetic examples or minimal, non-identifying outcomes.

## Requirements before any application integration

1. Maintain a server-side session bound to the authenticated member, operation,
   purpose, consent record, reference and provider transaction. Check consent
   scope, expiry and withdrawal before each request. A typed operator confirmation
   cannot replace that record.
2. Use an approved, registered callback with an expiring, single-use state.
   Reject mismatched members, expired sessions and replayed callbacks. Verify
   results with the provider server-side before acting on them.
3. Persist only the required verdict and minimal audit references. Never persist
   raw Aadhaar, photos, profile payloads, authorization URLs or personal data
   in application logs, analytics, traces, jobs, uploads or backups.
4. Keep keys on the server. Define reviewed verdict rules, handle denial and
   ambiguous results, and test those controls before enabling any member flow.
