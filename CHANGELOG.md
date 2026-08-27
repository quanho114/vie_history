# Changelog

All notable changes to HistoriAI are documented here.

## [Unreleased]

### Added

- Added Windows, macOS, and Ubuntu installation guides with platform-specific commands and official Docker links.
- Added a bounded ReAct query runtime with explicit preflight, complexity routing, tool use, repair paths, clarification, safe progress events, and citation-aware synthesis.
- Added project-scoped document and ingestion-job access controls with JWT authentication and RBAC support.
- Added ingestion provenance and cross-store quality checks for PostgreSQL, Qdrant, and Meilisearch.
- Added reproducible retrieval benchmark v3 and document-ID benchmark v4 tooling with standard ranking metrics, latency measurements, dataset hashes, and bootstrap intervals.
- Added focused historical alias expansion and punctuation-safe retrieval handling for Vietnamese queries.

### Changed

- Added a reproducible local live-demo runbook, architecture principles, and current runtime flow to both README variants.
- Standardized the Docker Compose network so the core and full-stack profiles work together without manual network creation.
- Made ReAct the default agent architecture and kept the legacy Gateway/V2 workflow opt-in.
- Improved hybrid retrieval with BM25 alias augmentation, reciprocal-rank fusion, era-aware metadata boosts, document deduplication, and stronger lexical anchor gates.
- Updated the web chat to display safe progress traces and grounded citation metadata without exposing raw model thoughts.
- Updated the README and architecture documentation to reflect the active runtime, current embedding configuration, benchmark protocol, and known limitations.
- Removed hardcoded demo credentials from the login form.

### Fixed

- Added readiness checks and aligned Docker search dependencies with the current Qdrant and Meilisearch stack.
- Fixed project scope filtering for document, ingestion, and query paths.
- Fixed title matching and historical alias handling for punctuation and Vietnamese naming variants.

### Verification

- Backend suite: 659 passed, 1 skipped.
- Grounded retrieval benchmark: 83.3% Hit@5 on 80 of 96 corpus-grounded queries.
- Full mixed retrieval diagnostic: 69.4% Hit@5 on 160 queries.
