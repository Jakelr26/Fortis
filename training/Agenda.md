
### Hardware Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| CPU | 4 cores | 6+ cores |
| RAM | 16 GB | 32 GB |
| GPU | 4 GB VRAM (RTX 3050) | 8+ GB VRAM |
| Disk | 20 GB free | 50 GB free |

---

## Workshop Agenda

### Module 1: Foundations (45 min)
1. Why local AI for cybersecurity? (privacy, compliance, air-gapped environments)
2. RAG architecture explained — why not just use ChatGPT?
3. Component tour: engine, FastAPI, ChromaDB, chat UI

### Module 2: Infrastructure Setup (30 min)
4. Local stack setup and launch (setup.ps1 / setup.sh)
5. Pulling the LLM and configuring the embedding model
6. Verifying the stack is running

### Module 3: RAG Core Deep Dive
7. **File Ingestion Pipeline** — parsing PDFs, DOCX, configs, code
8. **Embeddings & Vector Store** — how documents become searchable
9. **RAG Retrieval** — building context for the LLM
10. **The LLM Engine** — talking to llama.cpp
11. **Analysis Engine** — flat vs. map-reduce for large documents
12. **Report Generation** — structured output into DOCX/PPTX/PDF

### Module 4: Frontend & Integration (30 min)
13. Chat UI and persona injection
14. Orchestration — connecting UI to the RAG core
15. Engagement management (persistent client sessions)

### Module 5: Hands-On Labs (45 min)
16. Lab 1: Verify setup & first chat
17. Lab 2: Upload and analyze a sample firewall config
18. Lab 3: Generate a consultant report (docx, pptx, pdf)
19. Lab 4: Persona modes
20. Lab 5: Structured output (tables and diagrams)

### Module 6: Advanced Topics (30 min)
21. Map-reduce analysis for large documents
22. Custom framework ingestion (loading official PDFs)
23. Testing without a GPU (offline test suite)
24. Deployment considerations and hardening

---

## Module 1: Foundations

### Why Local AI for Cybersecurity?

Security data is sensitive. Uploading a firewall configuration, IAM policy, or source code to a cloud AI service raises serious concerns:

- **Data sovereignty** — client data cannot leave their network
- **Compliance** — SOC 2, HIPAA, ITAR may prohibit sending data to third-party APIs
- **Air-gapped environments** — military, government, critical infrastructure
- **IP protection** — proprietary code and configurations

A local RAG system gives you the power of LLM-assisted analysis while keeping all data on your own hardware.

### What is RAG?

**Retrieval-Augmented Generation** solves the LLM's biggest limitation: it doesn't know about your specific documents.

