# Design Spec: README Redesign and Localization (English & Vietnamese)

## 1. Goal
Redesign the primary project documentation (`README.md`) to match the premium, developer-friendly, and editorial aesthetic of world-class AI agent repositories (like `hermes-agent` and `openclaw`). 
Split the documentation into two language versions:
1. `README.md` — The main entry point in English.
2. `README.vi.md` — The complete translated version in Vietnamese, linked directly from the header of `README.md`.

---

## 2. Key Visual & Content Principles
* **Catchy Tagline**: Start with a concise, clear description of the project's purpose and unique value.
* **Quick Links Grid**: Provide a clean set of navigation buttons for docs, APIs, and versions.
* **Feature Bento Grid (Visual Style)**: Use clean markdown styling to present core technology pillars:
  * Hybrid Retrieval (Qdrant Dense + Meilisearch BM25)
  * Agentic Orchestration (LangGraph-based routing & multi-step execution)
  * Grounded Verification (Citation and NLI verification to eliminate hallucinations)
  * Observability (Langfuse tracing, Prometheus, Grafana)
* **TL;DR Quick Start**: A 3-step setup guide using Docker Compose that is copy-paste ready.
* **Refined Architecture Diagram**: A clean ASCII flowchart mapping out user queries to citations.
* **Developer Cheat-Sheet**: Reference tables of essential `Makefile` commands and HTTP routes.
* **Academic Grounding**: Clearly list evaluation targets (RAGAS scores, agreement metrics).

---

## 3. Structural Outlines

### A. main README.md (English)
1. **Header Block**: Title, Catchy Tagline, and Quick Links (including a prominent link to `README.vi.md`).
2. **Key Highlights**: Four concise technical pillars with bulleted bulletpoints.
3. **Architecture & Pipeline**: ASCII diagram and brief stage explanations.
4. **Quick Start**: Setup commands (clone, `.env`, Docker Compose, health-check).
5. **Developer Command Reference**: Table of `Makefile` commands.
6. **API Endpoints**: Highlighted list of core routes (`/query/stream`, `/ingest/url`).
7. **Evaluation Harness**: Details on RAGAS metrics, Hit Rate, and NDCG targets.
8. **Observability**: Details on Langfuse, Prometheus, and Grafana integration.
9. **License & Contributing**: MIT License statement and link to contributing guidelines.

### B. README.vi.md (Vietnamese)
* Direct mirror of `README.md` translated into high-quality, professional Vietnamese technical terminology.
* Prominent link at the top: `[Read English version here](README.md)`.

---

## 4. Spec Review
* **Placeholder check**: No "TBD" or "TODO". All links will resolve to real project files or standard external links.
* **Consistency check**: Technical terms match the actual codebase architecture (FastAPI, React, LangGraph, Qdrant, Meilisearch, Langfuse).
* **Scope check**: Well-defined scope restricted to updating documentation. No code modifications required.
