# Adversarial Security Review & Fix Branch — Peer Review Guide

**Repository:** getholly/holly
**Review target:** `main` @ `cf42f7e`
**Fix branch:** `security/adversarial-fixes` (26 commits ahead of `main`: 20 cherry-picked security fixes + 5 new gap-closing commits + this document)
**Date:** 2026-12-09
**Status:** Ready for peer review. All findings below were validated against the fresh clone of `main`; every fix commit is independently reviewable.

---

## 1. How this review was performed

- Six scoped adversarial audits against the fresh clone: Django backend (auth/IDOR/payments/OAuth), container infra (`hilly/`), CI/CD workflows, frontend (XSS/tokens), the LLM-output rendering chain, and git-history secret sweeps.
- Every headline finding was manually re-validated against `main` with file:line references.
- The 20 pre-existing fix commits (from the unmerged branch `claude/optimistic-clarke-76ots3`) were themselves adversarially reviewed before being trusted (see §5).
- The 5 new commits close findings that the cherry-picked fixes did **not** cover (see §3).

---

## 2. Ranked findings on `main`

| # | Severity | Finding | Location (on `main`) | Fixed by (branch commit) |
|---|----------|---------|----------------------|--------------------------|
| 1 | Critical | Hardcoded shared LLM API key (`sk_sglang_...`) + internal endpoint IP baked into image ENV; readable by every tenant container and any prompt-injected agent; present across **all of git history** | `hilly/rest_mcp_client/Dockerfile:49` | `6a2127f` |
| 2 | Critical | Unauthenticated arbitrary file write: multipart **filename** never sanitized (`directory / upload.filename`) on host-published port 8090 → container RCE chain | `hilly/rest_mcp_client/rest_mcp_client/services/file_service.py:36` | `6a2127f` |
| 3 | Critical | GitHub App **installation hijacking**: both callbacks fetched arbitrary `installation_id` using app-wide credentials (which can see *all* installations of the app) and saved it under the caller's account → mint installation tokens scoped to a victim's repos | `backend/holly/github_ext/api/router.py:191-256`, `backend/holly/github_ext/views.py:37-90` | `a5603f3` |
| 4 | Critical | JWT signing key bound to public default `dummy_secret_auth_key` via env-name mismatch (`SECRET_KEY` in base.py vs `DJANGO_SECRET_KEY` in production.py; `NINJA_JWT["SIGNING_KEY"]` evaluated at base.py import time) → forgeable access/refresh tokens | `backend/config/settings/base.py:266,395` vs `production.py:14-16` | `767f42a` (fail-fast + rebind) |
| 5 | Critical | Container REST API fully unauthenticated: zero auth on all routers, CORS `*` + credentials, public Swagger, auto git commit/push into the user's repo | `hilly/rest_mcp_client/rest_mcp_client/main.py:13-37` | `3684621` (bearer auth, opt-in) + `27e21ba` (**end-to-end wiring** — nothing provisioned the token before) |
| 6 | Critical | Unauthenticated, unsigned container→Django webhook: forge mission state, stop containers (DoS), inject phishing notifications, push attacker JSON onto the owner's SSE stream | `backend/holly/holly/api/views/webhooks.py:45` | `5a7b5ea` (per-mission HMAC; scheme verified consistent — §5) |
| 7 | Critical | `privileged: true` DIND mission containers → any foothold (agent, VNC, file write) escalates to host root | `hilly/docker-compose.yml:37,45` | `51da465` (warning only) — **architectural, see §7** |
| 8 | High | Git auth token embedded in clone URL → persisted in `.git/config` on disk, readable back via the unauth file API; plus path traversal (`repo_owner`/`repo_name` unvalidated) and git argument injection (raw `branch` into argv) | `hilly/.../services/git_service.py:49,53,56,204-205,274-275,493-494` | `6a2127f` (GIT_ASKPASS + strict validation) |
| 9 | High | Hardcoded default Fernet `SALT_KEY` → all stored user LLM API keys decryptable with repo + DB read | `backend/config/settings/base.py:367/388` | `767f42a` (prod fail-fast) |
| 10 | High | Caddy `/map`: authenticated SSRF/open-proxy — arbitrary `ip:port` upstream (no allowlist) incl. cloud metadata; unbounded route growth; subdomain hijack of other users | `backend/holly/holly/api/views/caddy.py:12-18`, `services/caddy_manager.py` | `0d117f8` (verified: literal-IP allowlist on container subnet, no DNS rebinding — §5) |
| 11 | High | Stored XSS: `{{ message|safe }}` renders LLM output unsanitized in the legacy Django template (reachable via prompt injection from malicious repo content) | `backend/holly/templates/partials/ai_message.html:17` | `a5603f3` |
| 12 | High | User's GitHub token handed to the prompt-injectable LLM container via env (`AUTH_TOKEN`) and embedded in clone URLs | `backend/holly/holly/services/mission_service.py:671`, `containers/holly_container_service.py:136` | `a66a4ab` (GIT_ASKPASS for URLs); env token remains — **see §7.3** |
| 13 | High/Med | Silent `SocialAccount` reassignment between Holly users (whoever controls a GitHub identity moves the linkage and destroys the prior owner's installations; no step-up verification) | `backend/holly/users/services/github_oauth_service.py:284-296,313-315,324-335` | `a5603f3` (refuses; clean ValueError → user-facing error) |
| 14 | High | CI on self-hosted runners: PR-triggered deploys echoed all secrets to logs (`cat .env.develop`); `SUBMODULE_TOKEN` PAT persisted in runner-global `~/.gitconfig`; GitHub App PEMs copied into build context → baked into image via `COPY . /app/` | `.github/workflows/pr_preview.yml:89-105,190-191`, `deploy_develop.yml:47,110-117`, root `Dockerfile:57` | `6d143f5` + `bc17259` + `8d6cb92` |
| 15 | High | VNC: default `vncpassword`/`kasm-user` hardcoded in the shipped frontend bundle and documented in README; no TLS (`require_ssl: false`); 10-second brute-force lockout; password in iframe URL query + `console.log` | `frontend/src/components/chat/vnc/VncViewerIframe.svelte:5-6,27,35,143-148`, `VncViewerCanvas.svelte:10`, `hilly/kasm_configs/kasmvnc_defaults.yaml:26,66`, `hilly/scripts/setup-vnc.sh:8`, `hilly/README.md:34,38` | `6a2127f` + `6cf6107` |
| 16 | Medium | User LLM API keys logged in cleartext (`logger.info(f"using model config: ...")`) and POSTed to the unauth container API over plain HTTP | `backend/holly/holly/api/views/conversations.py:590` (+`354`) | `27e21ba` (log redaction + auth wiring) |
| 17 | Medium | Installation token returned to browser JS (endpoint also broken: `NameError` — `GitHubAppInstallation` never imported; no in-repo consumers) | `backend/holly/github_ext/views.py:97-129` | `a5603f3` (removed) |
| 18 | Medium | Unauthenticated `/holly/api/dev-context/` in all environments: leaks user email/username/CSRF token + full LLM catalog | `backend/holly/holly/api/context_view.py` | `a5603f3` (login-required + DEBUG-gated) |
| 19 | Medium | Committed `whsec_...` Stripe webhook secret in a CI comment; committed `frontend/env.local`; unguarded `/test` setup-wizard route shipped in the static bundle; inverted sourcemap-upload guard; hardcoded internal URL + `sk-test` fallback in proxy `ModelConfig` | `pr_preview.yml:189`, `frontend/env.local`, `frontend/src/routes/test/`, `frontend/scripts/cf_build.sh:55`, `backend/holly/holly/api/proxy.py:79-80` | `8d6cb92` + `6cf6107` + `27e21ba` |
| 20 | Low | SSE echoed exception type names to clients; OAuth URL incl. `state` logged at INFO; registration email-enumeration 409; unauth background-task status endpoint; eventstream wildcard origin; `production.py` imported a non-existent `.email` module (prod crash); hardcoded personal handle in dev-context | various | `dcf52e6`, `24409db`, `e6fe529`, `92cd11c`/`c6efc0e`, `767f42a`, `a5603f3` |

### XSS chain verdict (dedicated audit)

The Svelte frontend's LLM-output rendering path is **properly sanitized**: markdown-it with `html: false` (`MarkdownRenderer.svelte:24-28`) → `DOMPurify.sanitize(..., {USE_PROFILES:{html:true}})` (`:45-47`) → the single `{@html}` sink in the app (`:58`). No `innerHTML`/`v-html`/`document.write` anywhere in `frontend/src`. `CodeBlock.svelte` only reads `textContent`. Residual risk concentrates on tokens-in-localStorage (§7.4) and `unsafe-inline` CSP (§7.5), not on the renderer.

---

## 3. The 5 new commits (written for this branch — highest review value)

### `6a2127f` — fix(hilly): remove baked-in API key, sanitize uploads, harden git+VNC
- `Dockerfile`: removed `ENV API_KEY=sk_sglang_...` and internal `BASE_URL=http://10.13.1.11:11434/v1`; credentials must be provided at runtime. **Rotate the exposed key — it is in git history.**
- `file_service.py`: new `_safe_filename()` reduces uploads to a single safe component + post-write containment check (`directory_resolved not in dest.parents` → refuse).
- `git_service.py`: new module-level validators (`_validate_segment`, `_validate_repo_name`, `_validate_branch`) applied at **all** public entry points; clone now uses tokenless URL `https://x-access-token@github.com/...` + `GIT_ASKPASS` helper (`services/git_askpass.sh`, mirrors backend pattern from `a66a4ab`); `_git_env()` supplies the token via env (falls back to container `AUTH_TOKEN`) for fetch/pull/push; `git add -- <file>` separator against argument injection.
- VNC: `setup-vnc.sh` refuses known/default passwords; KasmVNC `blacklist_timeout` 10s → 300s; README no longer documents the default password.

### `a5603f3` — fix(backend): installation ownership checks, block account-linkage takeover, close info leaks
- `github_ext/api/router.py` + `github_ext/views.py`: both installation callbacks now **fail closed** when installation info cannot be fetched, and verify `installation_info.account.login` matches one of the requesting user's `github_accounts` logins (case-insensitive).
- Removed `get_repository_token` endpoint + URL pattern (raw token to browser, no ownership check, already broken with NameError; no in-repo consumers — verified by grep).
- `github_oauth_service.py`: `_persist_github_account` raises `ValueError` when a GitHub identity belongs to a different Holly user (previously silently reassigned and deleted the prior owner's installations). The `ValueError` propagates through the existing handler at `github_oauth_service.py:156` → clean user-facing error.
- `ai_message.html`: `{{ message|safe }}` → `{{ message }}` (escaped).
- `api/views/mission.py`: SSE auth-failure response no longer echoes `error_type`.
- `api/context_view.py`: `@login_required` + 404 outside `DEBUG`; dropped `authToken` field and hardcoded personal handle; no longer logs the CSRF token.

### `27e21ba` — fix(backend): enforce container REST API auth end-to-end ⚠️ *highest-risk change — review first*
The bearer auth from `3684621` was opt-in and **nothing ever set the token**, so the API stayed open. This wires it:
- New `backend/holly/holly/services/container_auth.py`: `container_api_token(mission_id)` = `HMAC(SIGNING_KEY, "container-api:{mission_id}")` — per-mission, never stored in the DB, recomputable server-side. `container_api_headers()` wraps it as `Authorization: Bearer`.
- `holly_container_service.py`: injects `REST_MCP_API_TOKEN` into every container's env at start.
- `proxy.py`: `MCPProxyClient` accepts `api_token` and sends the header on every request; `ModelConfig` hardcoded fallbacks (`http://10.13.1.11:30000/v1`, `sk-test`) removed.
- Call sites wired (all verified in scope): `conversations.py` health check (:314), 3× `MCPProxyClient` (:373/:477/:609), SSE stream headers (:486), conversation-start POST (:500); `api/views/git.py` clone/worktree/commit/pull/push/branches (6× `AsyncClient(headers=...)`); `models/mission.py` git-job poller (:297, lazy import to avoid cycle).
- Backwards compatibility: `/api/health` is deliberately outside the auth dependency (startup health checks don't 401); pre-existing containers without `REST_MCP_API_TOKEN` don't enforce (auth.py is per-container opt-in), and extra headers are ignored.
- Bonus: `conversations.py` no longer logs the full `ModelConfig` (contains the user's provider API key).

**Reviewer focus:** every outbound container call site must send the header, or mission flows 401. The grep in §6 lists all call sites found; a missed one would be a functional regression (fail-closed, not a security hole).

### `8d6cb92` — fix(ci): remove committed webhook secret, stop PAT persistence, exclude keys from images
- `pr_preview.yml`: removed the hardcoded `whsec_...` comment. **Rotate in the Stripe dashboard — it's in git history.**
- `deploy_develop.yml` + `build_claude_vnc_container.yml`: submodule PAT no longer written to runner-global `~/.gitconfig` (persisted across jobs/repos on the self-hosted runner); now scoped per-step via `GIT_CONFIG_COUNT/KEY_0/VALUE_0` env vars.
- `.dockerignore`: `**/*.pem`, `**/*.key` excluded so deploy-copied App private keys can't be baked into image layers.

### `6cf6107` — fix(frontend): drop bundled VNC credentials, sandbox iframe, gate /test, hygiene
- `VncViewerIframe.svelte` / `VncViewerCanvas.svelte`: removed hardcoded `kasm-user`/`vncpassword` defaults; connect() requires user-supplied credentials (canvas variant falls back to the RFB `credentialsrequired` prompt).
- `VncViewerIframe.svelte`: no more `console.log` of the password-bearing iframe URL; iframe `sandbox="allow-scripts allow-same-origin"` (host is user-influenced; blocks top-navigation/clickjacking of the app shell).
- `routes/test/+page.ts` (new): 404s outside dev builds (`prerender=false` + universal load guard; safe with adapter-static `fallback: index.html` and `ssr=false`).
- `cf_build.sh`: sourcemap-upload guard inverted (`-z` → `-n`).
- Untracked `frontend/env.local` (verified localhost-only values) + gitignore `env.local`.

---

## 4. The 20 cherry-picked commits (original → branch hash)

| Original | Branch | Subject |
|----------|--------|---------|
| `603cb8c` | `767f42a` | fix(settings): harden production config and secrets (fail-fast SECRET_KEY/SALT_KEY, NINJA_JWT rebind, CORS tightening) |
| `5f33ed0` | `1b1bb8d` | fix(api): close IDOR/access-control gaps and broken PR endpoint |
| `417ea8a` | `5a7b5ea` | fix(webhooks): authenticate, de-duplicate, transactionally process container callbacks |
| `03f3d87` | `0d117f8` | fix(caddy): prevent SSRF/open-proxy and destructive config rewrites |
| `a491f17` | `3684621` | fix(hilly): tighten container API CORS (`allow_credentials=False`) + opt-in bearer auth |
| `934aa5a` | `e6fe529` | fix: stop leaking secrets/results in proxy and background-task endpoints |
| `729895e` | `bc17259` | fix(infra): restore server entrypoint, .dockerignore, untrack env secrets |
| `b81065e` | `19ee269` | fix: github middleware multi-account 500, docs exposure, naive datetimes |
| `877e79e` | `24409db` | fix(github/summary): timeouts, secret logging, defensive reads |
| `d364bc8` | `a66a4ab` | fix(github): git token via GIT_ASKPASS instead of URL embedding |
| `90dc87e` | `0f89af0` | fix(models): persist PR data + integrity constraints |
| `4064160` | `dcf52e6` | fix: stop leaking internal exception text to clients |
| `f2817c3` | `331e7ff` | fix(frontend): consolidate token refresh, stop duplicating tokens |
| `cb2afb6` | `51da465` | fix(infra): Postgres support, persistence, limits, healthcheck; privileged warning |
| `8e3c356` | `558b25d` | fix(backend): OAuth state binding, LLM ownership, redis client, field hygiene |
| `92cd11c` | `c6efc0e` | fix(config): Celery reliability, result-backend URL, scoped event stream |
| `ce811b6` | `7323c75` | fix(sse): persist partial output on disconnect; sanitize stream errors |
| `bafbc5f` | `6f286a9` | fix(frontend): open-redirect guard, DOM-safe legacy list, security headers/CSP |
| `e114f92` | `6d143f5` | fix(ci): stop printing secrets to logs; least-privilege permissions |
| `25dbd54` | `85e3ef6` | fix(infra): bound container log files |

Deliberately **not** cherry-picked: `c17c612` (the old review doc — superseded by this file) and `4c37ef0` (pure refactor, no security value).

---

## 5. Adversarial review of the cherry-picked fixes themselves

These commits came from another AI session and had not been reviewed. Attack-oriented checks performed:

- **Webhook auth (`5a7b5ea`) — sound.** Container signs `hmac(WEBHOOK_SECRET, body)` (`webhook_service.py:59-64`); backend re-derives the per-mission token from `CONTAINER_WEBHOOK_SECRET` + `payload.mission_id` and constant-time compares (`webhook_signing.py:22-39`). Secret is provisioned into the container (`mission_service.py:672,1008`). A compromised container can only forge for **its own** mission. Residual: signature covers the body but not a timestamp/nonce → replayable within the dedup TTL (`cache.add` dedup with release-on-failure, `webhook_handler.py:98-141`). `WEBHOOK_SIGNATURE_REQUIRED` defaults to `not DEBUG` (enforced in prod, off in dev — acceptable).
- **Caddy SSRF fix (`0d117f8`) — sound.** `_validate_target` enforces a subdomain regex, port range, and literal-IP membership in `CADDY_ALLOWED_UPSTREAM_NETWORK` (defaults to the container subnet). `ipaddress.ip_address()` rejects hostnames → no DNS-rebinding vector.
- **OAuth state binding (`558b25d`) — sound for the authenticated path.** Callback rejects state whose `user_id` ≠ authenticated user (`github_oauth_service.py:123-127`); the anonymous fallback (:133) is dead code if the route is JWT-only.
- **Middleware "APP key" claim debunked.** An audit claimed `github_provider["APP"]` would `KeyError` because allauth uses lowercase `apps` — **false**: the project's settings define uppercase `"APP"` (`base.py:205`) matching the middleware. The real bug (`.get()` → 500 for multi-account users) was fixed with `filter` + list (`middleware.py:38`).
- **Production secrets fail-fast (`767f42a`) — verified**: raises `ImproperlyConfigured` on default `DJANGO_SECRET_KEY` and default `SALT_KEY`, and rebinds `NINJA_JWT["SIGNING_KEY"]` to the resolved production `SECRET_KEY` (fixes finding #4's mismatch).

---

## 6. Verification performed

- `python3 -m py_compile` sweep over all 89 changed files: **clean**.
- `uv sync --frozen` + `pytest tests/unit/backend/{github_ext,api,payments}`: **15 passed**. All failures/errors are **pre-existing baseline breakage**, unrelated to this branch:
  - tests import a `githubme` package that does not exist in the repo (4 tracked references, 0 package files),
  - `holly.payments` module does not exist in the repo at all (see §7.6 billing gap),
  - `tests/unit/backend/api/factories/` directory missing,
  - `django_eventstream.testing` requires configured Django settings.
- Container-call-site audit: grep for every outbound `httpx`/`requests` call to `container_url` / container IPs — all 10 sites carry the bearer header (conversations ×6, git.py ×6 minus GitHub-API calls, mission.py poller ×1; health endpoint exempt by design).
- Working tree clean at time of writing; branch = `main` + 26 commits.

---

## 7. Residual risks & required operational actions (NOT fixed by this branch)

1. **Rotate every secret that touched git history** (code fixes do not un-leak): `sk_sglang_...` (Dockerfile), Stripe `whsec_3DUIUcRdjFoy8KcsDubl438z5lWU8Idb` (CI comment), `SUBMODULE_TOKEN` (was in runner-global gitconfig), GitHub App PEMs on runners, and set real `DJANGO_SECRET_KEY`, `SALT_KEY`, `CONTAINER_WEBHOOK_SECRET`, `REST_MCP_CORS_ORIGINS` per deployment.
2. **`privileged: true` + docker.sock in the web container** — architectural (DIND Kasm image + `docker.from_env()` control plane). Closing it requires rootless/podman or a socket proxy (e.g. Tecnativa docker-socket-proxy) + least-privilege API filtering. The branch adds warnings only.
3. **GitHub `AUTH_TOKEN` in container env** — a prompt-injected agent with shell can still read it. Recommend short-lived, repo-scoped installation tokens per mission instead of the long-lived user OAuth token.
4. **JWTs in `localStorage`** (+ non-httpOnly cookie copies in the old reset-password flow) — any future XSS = full account takeover via the refresh token. Needs an httpOnly-cookie session migration (backend + frontend project).
5. **CSP `script-src 'unsafe-inline'`** — required by the current SvelteKit bundle; tighten with nonces/hashes as a follow-up.
6. **Product-level gaps** (need decisions, not code): open registration without email verification (`ACCOUNT_EMAIL_VERIFICATION="none"`, enumeration 409), no server-side billing/entitlement enforcement (`holly.payments` absent from the repo entirely), `SocialToken` plaintext in DB, Redis/RabbitMQ `guest:guest` in compose (REDIS password now supported via `CELERY_REDIS_PASSWORD`; RabbitMQ unchanged), `aiagents` submodule unaudited (serves port 8181; mutable trust in the `lingster` account), CI actions not SHA-pinned, PR-preview deploys still run PR code on the secrets-bearing self-hosted runner (confirm the `develop` GitHub environment has required-reviewer protection).
7. **Webhook replay** — add a timestamp freshness window or nonce to the signature scheme (currently dedup-by-payload-hash only).

---

## 8. Suggested review order

1. `27e21ba` — container API token wiring (highest regression risk; check every call site in §3).
2. `a5603f3` — ownership/takeover fixes (changes auth semantics of two callbacks + OAuth linking).
3. `6a2127f` — hilly container fixes (changes git auth flow inside containers; verify `GIT_ASKPASS` works with the container's git version).
4. `8d6cb92` — CI changes (verify `GIT_CONFIG_COUNT` env approach on the actual runner git version ≥ 2.31).
5. `6cf6107` — frontend changes (verify noVNC still works with the iframe sandbox + mandatory credentials in your deployment).
6. Spot-check the 20 cherry-picks per the §5 notes.

**Branch state:** local branch `security/adversarial-fixes` in the review clone. (Push to `origin` was attempted and rejected by the PAT's missing `workflow` scope — the branch modifies `.github/workflows/*`; re-authenticate with `workflow` scope or push over SSH.)
