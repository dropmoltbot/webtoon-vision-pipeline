# Security policy

## Supported versions

Version `0.1.x` is pre-release engineering. Use the latest main-branch commit; formal release hardening depends on real deployments, not semantic-version momentum.

## Reporting vulnerabilities

Use a **private** GitHub Security Advisory for this repository. Do not file a public issue with a credential, raw private page, API request dump, personal identity, vendor account information or proof-of-concept secret payload. A redacted stack trace is usually enough to begin.

If the report involves an exposed provider secret, revoke/rotate the secret first, then share only the route that accidentally exposed it. Deleting it from the latest commit does not erase history or third-party retrieval logs.

## Explicit boundaries and threat model

- The code is not intended to be an authentication or multi-tenant service.
- Local comics are sensitive user inputs. Provider-side handling follows the vendor's own terms; building here adds no provider privacy guarantee.
- Configuration paths must not lead back into the public Git tree. OS permissions and a secret manager remain the source-of-truth for credentials.
- Endpoint validation blocks standard private-target URLs, but cannot fully prove absence of DNS rebinding or network-level trust compromise in an untrusted enterprise network.
- HTTP failures are reported with limited parsed provider messages; no raw request bytes or `Authorization` header are logged.
- Repository CI deliberately needs no third-party secrets. Forked third-party code and any model weights remain outside-enclave risks that the operator should validate independently.

## Response priorities

1. Credential exposure, cross-boundary secret forwarding, active arbitrary remote code execution: priority critical.
2. Zip/path traversal, unexpected public repository content, SSRF/data exfiltration: priority high.
3. Silent data corruption, source/checkpoint mixing, provider/model confusion: high.
4. Rendering, OCR or alignment problems without boundary violation: regular bug/practical QA.

Dependency/advisory patches should carry a real test when practical, not a claim of safety made purely through regex matching.
