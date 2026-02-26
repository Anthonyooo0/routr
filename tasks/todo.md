# Router Generator — Feature Roadmap

## Phase 1: Configurable Shop Rates
- [ ] Add `ShopRates` model to schemas.py
- [ ] Update `cost_model.py` to accept rates param instead of hardcoded values
- [ ] Update `/api/analyze` to accept shop_rates form data
- [ ] Frontend: Shop Rates settings panel (collapsible, per-session)
- [ ] Wire rates through analyze submission

## Phase 2: DFM Analysis
- [ ] Create `dfm_analyzer.py` with rule-based engine
- [ ] Add `DFMIssue` schema to schemas.py
- [ ] Add `dfm_issues` to `AnalyzeResponse`
- [ ] Call DFM analyzer in `/api/analyze` and `/api/demo`
- [ ] Frontend: DFM panel in RouterTable with severity icons and badge count

## Phase 3: Setup Sheet Generator
- [ ] Add `GET /api/setup-sheet/{session_id}` endpoint (ReportLab PDF)
- [ ] One page per operation: tooling, fixtures, datums, inspection steps, sign-off block
- [ ] Frontend: "Setup Sheets" export button

## Phase 4: Customer Quote Document
- [ ] Add `QuoteRequest` schema
- [ ] Add `POST /api/export/quote-pdf` endpoint
- [ ] Quantity break table, lead time, validity, terms
- [ ] Frontend: "Generate Quote" modal with customer/qty inputs

## Phase 5: Company Knowledge Base
- [ ] Create `knowledge_base.py` (JSON-file-backed router store)
- [ ] Create `similarity_engine.py` (feature vector similarity)
- [ ] Create `company_rules_engine.py` (shop-specific rule overrides)
- [ ] Add endpoints: POST /api/kb/save, GET /api/kb/similar
- [ ] Frontend: DatabaseDashboard component
- [ ] Frontend: post-analyze prompt to save router to KB
