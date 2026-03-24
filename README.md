# Dodge AI Assessment - SAP O2C Context Graph

A Graph-Based Data Modeling and Query System for SAP Order-to-Cash data, featuring an interactive D3.js visualization and an LLM-powered natural language query interface.

## Quick Start

1. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set up API Key (Required for Chat)**
   - Create a copy of `.env.example` named `.env`
   - Add your Google Gemini API key:
     `GEMINI_API_KEY=your_api_key_here`
   - (Get a free key from https://ai.google.dev)

3. **Ingest Data & Build Graph**
   ```bash
   python ingest.py
   ```
   *This reads all 19 JSONL folders (~21K rows), creates the SQLite database, and builds the graph structure.*

4. **Run the Application**
   ```bash
   python app.py
   ```
   Open `http://localhost:5000` in your browser.

## Architecture Decisions

### 1. Database: SQLite
* **Why**: The dataset is small (3.6MB, 21K rows). A lightweight, file-based SQL database is perfect because it requires zero setup for the reviewer, handles relational joins extremely fast, and provides a standard SQL dialect for the LLM to write queries against.
* **Graph Modeling**: Instead of a dedicated graph DB (like Neo4j), I built the graph nodes and edges directly in SQLite alongside the raw relational tables. This allows the backend to serve graph structure rapidly via indexed selects, while the LLM can still query the rich relational data natively.

### 2. Backend: Python + Flask
* **Why**: Python has the best ecosystem for data processing (ingestion script) and AI integration (`google-generativeai`). Flask is lightweight and sufficient for defining REST endpoints (graph serialization, chat routing).

### 3. Frontend: Vanilla JS + D3.js
* **Why**: To keep the repository clean and avoid `npm install` complications for the reviewer. D3.js (loaded via CDN) provides industrial-grade force-directed graph visualization capable of rendering hundreds of nodes smoothly.

### 4. LLM Choice: Google Gemini 2.0 Flash
* **Why**: Generous free tier, excellent SQL generation capabilities, and low latency. The application uses a single API integration point.

## Graph Modeling Strategy

The system transforms 19 SAP tabular entities into an 8-node schema:
- `SalesOrder` (from headers, items, schedule lines)
- `Delivery` (from headers, items)
- `BillingDocument` (from headers, items, cancellations)
- `JournalEntry` (accounting documents)
- `Payment` (clearing documents)
- `Customer` (business partners, addresses, assignments)
- `Product` (materials, descriptions, plants, storage)
- `Plant`

Relationships (Edges) were discovered algorithmically during ingestion based on foreign keys:
- Customer `places_order` SalesOrder (`soldToParty`)
- SalesOrder `fulfilled_by` Delivery (`referenceSdDocument`)
- Delivery `billed_in` BillingDocument (`referenceSdDocument`)
- BillingDocument `generates_entry` JournalEntry (`accountingDocument`)
- JournalEntry `cleared_by` Payment (`clearingAccountingDocument`)
...and more.

## LLM Prompting & Guardrails

### Prompt Strategy
The system uses a highly structured prompt context in `llm_service.py` that injects:
1. The full SQLite database schema and row counts.
2. Explicit definitions of cross-table relationships (e.g., `billing_document_items.referenceSdDocument = outbound_delivery_headers.deliveryDocument`).
3. Output instructions defining a strict `SQL generation -> Execution -> Natural Language Answer` pipeline.

### Guardrails
1. **Domain Restriction**: The system prompt strictly prohibits answering questions outside the SAP O2C domain. It forces the model to reply with a standard rejection message for general knowledge or creative requests.
2. **SQL Safety**: The backend intercepts the generated SQL and uses regex validation to ensure ONLY `SELECT` statements are executed. Dangerous keywords (`DROP`, `DELETE`, `UPDATE`) trigger an immediate fault. The SQLite connection used to execute LLM queries is opened in **read-only mode**.
3. **Graph Integration**: The LLM is instructed to append `[NODE:Type:ID]` markers to entities it identifies. The frontend uses regex to parse these, removes them from the visible text, and uses them to highlight the specific nodes in the D3.js canvas.

## Features implemented
- [x] Complete Data Ingestion & Graph Construction
- [x] Interactive Graph UI (D3.js force simulation, zoom/pan, legend)
- [x] Node inspection and relationship expansion
- [x] Multi-turn Chat Interface with markdown/table support
- [x] Text-to-SQL execution engine
- [x] Contextual Node Highlighting referenced in chat
- [x] UI Flow-tracing (visualize the full O2C path for a given document)
- [x] Strict Domain Guardrails

## Example Queries to Try
- "Which products are associated with the highest number of billing documents?"
- "Trace the full flow of billing document 90504248"
- "Identify sales orders that have been delivered but not billed"
- "What is the total sales amount per customer?"
