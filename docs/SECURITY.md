# Security Boundaries and Threat Model (P00-D)

## Expected deployment

**Allowed default:** one trusted local user's browser communicating over loopback with a Python service. The simulation has no real machinery connectivity. Avoid running in an untrusted user session.

**Potential private server:** only with a token file and independently configured HTTPS reverse proxy, network segmentation, firewall, identity controls and logging. The project is not otherwise remotely deployment-ready.

**Not allowed:** using this software as a safety PLC, emergency-stop controller, protective-field controller, robot motion controller, industrial interlock in physical hardware, or unattended real factory commissioning tool.

## Implemented controls

- Loopback-only default bind (`127.0.0.1`).
- Non-loopback server startup rejected without a token file containing at least 24 characters.
- `Authorization: Bearer` for all APIs in token-protected mode; constant-time string comparison.
- Host-header validation in loopback mode and same-origin request checking for browser POSTs.
- No CORS access for third-party websites; CSP (`frame-ancestors 'self'`), no-store headers, `X-Frame-Options: SAMEORIGIN`, `nosniff`.
- JSON input restricted to 16 KiB, supported fault names and finite step ranges.
- Whitelisted HTTP endpoints; no filesystem upload or remote source execution endpoint.
- Events use deterministic identifiers and DB uniqueness constraints.
- Physical device connectors are entirely absent, so a virtual action cannot be forwarded to a PLC.

## Known gaps before production

- No TLS in the built-in server, rate limiting, secret rotation workflow or enterprise SSO.
- No fine-grained authentication/authorization, real RBAC, tenant isolation, or hardened audit history.
- No penetration test, vulnerability scan, pinned container supply chain or disaster recovery demonstration.
- SQLite database file permissions and host security are the operator's responsibility.
- Local browser isolation relies on ordinary OS/browser protections; do not run in an untrusted local environment.
- HTTP server does not offer hardened request parsing for exposed internet-facing deployments.
- UI uses a simple bearer-token prompt for remote APIs; use a secure front-end and TLS termination before production.

## Phase 4 OT integration gate

Before any real factory observation, require an approved architecture, documented data ownership, device vendor permissions, one-way or read-only gateway design, dedicated credentials, TLS certificate management, firewall rules, time synchronization, offline recovery, vulnerability management and a site-specific OT security assessment.

Physical control requires a **separate** functional-safety program with appropriately selected certified safety-related components, risk assessment, validation, change control and engineer sign-off. No AI or visualization component must bypass existing safety systems.

## v0.3 operator workbench update

- Added persistent scenario templates, run notes and layout revisions to the **same trusted local SQLite database**; these records may contain user-entered text, which is HTML-escaped in the interface. There are no remote uploads or industrial device connections.
- Input size cap raised from 8 KiB to 16 KiB to permit seven-asset layout updates. Template and note limits, exact permitted asset IDs, finite numeric coordinates and optimistic revision checks are enforced server-side.
- Evidence archives include synthetic run events and user-entered notes. Treat them as potentially sensitive engineering content. The built-in API authorization applies to downloads too. SHA-256 manifests are **unsigned** and not a substitute for immutable compliance audit records.
- Remote HTTP binding, token auth, and single-server architecture are **not** a substitute for production-grade per-user identity, authorization, TLS, request rate limiting, enterprise audit events, monitored secrets or OT security boundaries.
