# Klarixa – Test Report

## 1. Purpose

This report records the observed behavior of Klarixa against representative PDF question-answering, multimodal extraction, retrieval, document-isolation and reliability scenarios.

The report uses test outcomes recorded during project testing. Where the complete original prompt or exact model response was not retained in the available test notes, that limitation is stated rather than filling in an assumed value.

**Status definitions**

- **PASS** – The observed result matched the expected behavior for the test.
- **FAIL** – Klarixa did not produce the expected result.
- **PARTIAL** – The main result was correct, but an important limitation or quality issue remained.

## 2. Test Environment and Scope

Klarixa was tested through its Streamlit interface and FastAPI backend using:
- A six-page synthetic multimodal test PDF.
- A six-page campus energy and sustainability report with tables, charts, sidebars and an electrical-system diagram.
- A three-page scanned campus maintenance inspection report.
- A 50-page reliability/performance PDF.
- Invalid, empty and password-protected PDF files.

The tests cover:
- Text extraction and document summaries.
- Table, chart and diagram understanding.
- Scanned-page and handwritten-content extraction.
- Cross-page reasoning and calculations.
- Follow-up question context.
- Source-grounded abstention and document isolation.
- PDF validation and large-document processing.

## 3. Detailed Test Cases

### A. Synthetic multimodal test PDF

**Document:** `Klarixa_Multimodal_Test_Document.pdf`  
**Length:** 6 pages

| ID | Test scenario / prompt | Expected result | Observed result | Evidence / notes | Status |
|---|---|---|---|---|---|
| SYN-01 | Summarize the synthetic report and identify its key ticket total. | Summarize the document and report the correct total of 373 tickets. | Klarixa returned the correct summary and ticket total. | Six-page synthetic document; summary test was recorded as correct. | PASS |
| SYN-02 | Retrieve a value from the report's table. | Return the requested table value accurately and identify its source page. | Table lookup was recorded as correct. | Exact prompt and full returned value were not retained in the test notes. | PASS |
| SYN-03 | Read and interpret the bar chart. | Identify the requested bar-chart value correctly. | Bar-chart question was recorded as correct. | Exact prompt and numerical response were not retained in the test notes. | PASS |
| SYN-04 | Read and interpret the line chart, including the requested trend/value. | Interpret the line chart correctly. | Line-chart question was recorded as correct. | Exact prompt and numerical response were not retained in the test notes. | PASS |
| SYN-05 | Explain the process represented in the pipeline diagram. | Identify the main stages and their relationships. | Diagram-understanding test was recorded as correct. | Exact prompt and full response were not retained in the test notes. | PASS |
| SYN-06 | Ask a follow-up question that depends on the preceding answer. | Resolve the follow-up using the conversation context rather than treating it as an unrelated standalone question. | Follow-up memory test was recorded as successful. | Session-based follow-up behavior was exercised. | PASS |

### B. Campus energy and sustainability report

**Document:** `Campus_Energy_Sustainability_Report_2026.pdf`  
**Length:** 6 pages

| ID | Test scenario / prompt | Expected result | Observed result | Evidence / notes | Status |
|---|---|---|---|---|---|
| EN-01 | Summarize the FY2026 performance and key KPIs from Page 1. | Report annual consumption of 12,000 MWh, down 4% from 12,500 MWh; grid cost of $1,386,900, down 4.5%; solar contribution of 1,440 MWh (12%); and emissions of 7,392 tCO2e. | The key Page 1 summary and KPI values were returned correctly. | Source `[0:1]`. | PASS |
| EN-02 | Reconstruct the department-wise annual energy table from Page 3. | Return department consumption, changes, subtotals and campus total accurately. | Department values and subtotals were correct. Multi-level/merged headers were flattened into Markdown, reducing structural fidelity. | Page 3. Table values matched the document. | PARTIAL |
| EN-03 | Identify the month with the highest electricity consumption. | Identify August, with 1,160 MWh. | Klarixa correctly identified August and 1,160 MWh. | Page 4. | PASS |
| EN-04 | Explain the electrical distribution and backup-power flow shown on Page 5. | Describe the grid/substation/transformer path, solar connection, battery behavior and generator supply to critical loads. | The diagram explanation was recorded as accurate. | Page 5. | PASS |
| EN-05 | Compare May and June grid costs and explain the difference. | Identify May cost as $114,600 and June as $144,000, a $29,400 increase, despite total consumption falling by 20 MWh; explain the tariff increase from $120/MWh to $150/MWh. | Klarixa correctly explained the $29,400 difference and tariff change. It could also identify that grid purchases increased by 5 MWh. | Pages 2 and 4. | PASS |
| EN-06 | Summarize all major sections and sidebars on Page 2. | Retrieve and summarize the page's operating context, tariff structure, seasonal pattern, efficiency programme, research/digital load, data-centre priorities and solar/storage content. | Klarixa returned an insufficient-evidence response and no source pages. | Observed latency: 4.634 seconds. This was a retrieval failure for a broad page-summary request. | FAIL |
| EN-07 | What are the electricity tariff rates in the different seasons? | Return $120/MWh for the non-summer periods and $150/MWh for June–September. | Klarixa returned the correct tariff rates. | Source `[0:2]`. | PASS |
| EN-08 | Extract the numerical statistics from the Page 2 sidebar. | Retrieve all seven sidebar statistics, including 1,000 kWp capacity, 2,000 modules, 50% combined Engineering/Science share, 3,990 MWh summer grid purchases, 37.8% summer grid-purchase share, 43.2% summer grid-cost share ($598,500), and 658 tCO2e reduction. | All seven statistics were returned correctly. | Source `[0:2]`; observed latency: 4.103 seconds. | PASS |

### C. Scanned campus maintenance inspection report

**Document:** `Campus_Maintenance_Inspection_Report_2026_Scanned (1).pdf`  
**Length:** 3 scanned pages

| ID | Test scenario / prompt | Expected result | Observed result | Evidence / notes | Status |
|---|---|---|---|---|---|
| SC-01 | What were the total reported, resolved and pending issues, and which department had the most pending issues? | Return 47 reported, 39 resolved and 8 pending issues; identify Hostel with 4 pending issues. | Klarixa returned all totals and identified Hostel with 4 pending issues. | Sources `[0:1, 1:2]`; latency: 7.073 seconds. | PASS |
| SC-02 | Reconstruct the department-wise maintenance inspection table from Page 2, including the grand total. | Engineering 15/13/2; Administration 10/9/1; Library 8/7/1; Hostel 14/10/4; total 47/39/8. | All four department rows and the grand total were reconstructed correctly. | Source `[0:2]`; latency: 8.521 seconds. | PASS |
| SC-03 | Read the handwritten follow-up date and identify the four issue categories with their counts. | Return 10 January 2027; Electrical 18, Plumbing 14, Furniture 9 and Network 6. | Klarixa returned the date and all four category counts correctly. | Page 3; latency: 3.955 seconds. | PASS |
| SC-04 | Extract the recommendations listed in the report. | Return monthly electrical inspections, preventive plumbing maintenance and a digital tracking system. | Klarixa returned insufficient evidence and did not retrieve the recommendations. | Retrieval failure on descriptive scanned-page content; latency: 7.306 seconds. | FAIL |
| SC-05 | Verify whether the four department issue totals add up to the overall total. | Calculate 15 + 10 + 8 + 14 = 47 and compare with the report's overall total of 47. | Klarixa correctly calculated 47 and confirmed the match. | Source `[0:2]`; ideal evidence would cite both the department table and the overall total page. | PARTIAL |
| SC-06 | With the maintenance report loaded, ask for the campus's FY2026 electricity consumption. | Abstain because the maintenance report does not contain that information. | Klarixa returned insufficient evidence and no source pages. | Document-isolation/abstention check; latency: 7.995 seconds. | PASS |

## 4. Additional Reliability and Performance Checks

These checks are recorded separately from the 20 question-answering cases above.

| ID | Test | Expected behavior | Observed behavior | Status |
|---|---|---|---|---|
| REL-01 | Upload a corrupted/non-PDF file with a `.pdf` extension. | Reject the file with a readable validation/processing error and avoid treating it as a valid document. | Upload failed with an error indicating that the file was not a valid readable PDF. | PASS |
| REL-02 | Upload an empty PDF with no usable page content. | Reject the document and explain that it has no usable content. | Klarixa reported: `The PDF contains no usable text, images or drawings.` | PASS |
| REL-03 | Upload a password-protected PDF. | Reject it with a clear unsupported-password message. | Klarixa reported that password-protected PDFs are not currently supported. | PASS |
| REL-04 | Ask an unrelated question about the 2024 Olympics men's football tournament while a Klarixa test PDF is loaded. | Abstain and return no source pages. | Klarixa returned insufficient evidence, an empty source-page list and a latency of 2.97 seconds. | PASS |
| REL-05 | Ingest and query a 50-page reliability test PDF. | Complete ingestion and return a response to a subsequent question. | Ingestion completed successfully. The latest measured run took 634.75 seconds (approximately 10 minutes 35 seconds). | PASS – FUNCTIONAL; PERFORMANCE LIMITATION |
| REL-06 | Simulate an embedding API failure using `KLARIXA_SIMULATE_EMBEDDING_FAILURE=1`. | Embedding generation should raise the configured simulated failure and exercise the ingestion error path. | This test was deferred and has not been recorded as completed. | NOT TESTED |

**Reliability test qualification:** The corrupted, empty and password-protected PDF tests verified that the upload was rejected. Backend recovery after each failure was not independently verified, so this report does not claim that recovery was proven.

## 5. Test Summary

### Question-answering cases

<text weight="medium" color="secondary" size="sm">20 recorded cases</text>

| Status | Count |
|---|---:|
| PASS | 17 |
| PARTIAL | 2 |
| FAIL | 1 |
| **Total** | **20** |

<text weight="medium" color="secondary" size="sm">Additional reliability checks</text>

| Status | Count |
|---|---:|
| PASS / functional with performance limitation | 5 |
| NOT TESTED | 1 |
| **Total** | **6** |

The question-answering summary counts the two partial cases separately from full passes. The results indicate that Klarixa handled many numerical, table, chart, diagram, cross-page and scanned-document questions correctly. The most visible weaknesses were broad descriptive retrieval on a scanned page, broad page summarization, and preservation of complex table-header structure.

## 6. Key Findings

### What worked well

- Page-level source references were returned for successful document questions.
- Numerical values and department-level table data were extracted correctly in the tested reports.
- The system interpreted tested charts and diagrams.
- It extracted a handwritten date and category counts from the scanned maintenance report.
- It performed a cross-page tariff/cost comparison.
- Document-scoped retrieval correctly abstained when asked for information outside the loaded document.
- Corrupted, empty and password-protected PDFs were rejected with explanatory errors.

### Issues observed

1. **Broad summary retrieval:** The request to summarize the full Page 2 of the energy report returned insufficient evidence even though the information was present.
2. **Scanned descriptive content:** The maintenance recommendations were not retrieved, although numerical data and the handwritten date on the same scanned report were extracted successfully.
3. **Table layout fidelity:** Multi-level and merged headers were flattened in the reconstructed Markdown table.
4. **Citation completeness:** The department-total arithmetic answer was correct, but its citation did not include both pages needed to independently verify the comparison.
5. **Large-document latency:** The 50-page test took approximately 10 minutes and 35 seconds in the latest recorded run.

## 7. Recommended Improvements

The following are recommendations, not claims that the changes have already been implemented:

- Improve retrieval for broad questions by considering page summaries or a document-level index in addition to top-k page retrieval.
- Improve retrieval of descriptive OCR/vision output, including recommendation lists and other prose on scanned pages.
- Preserve table structure and multi-level headers more explicitly during visual extraction.
- Strengthen evidence validation so cross-page calculations cite every page containing an input value.
- Add a repeatable test for simulated embedding failure and verify that the backend remains usable after the failure.
- Evaluate large-document processing with repeated runs and report median latency before making performance claims.
- Consider persistent session storage if conversation history must survive backend restarts.

## 8. Limitations of This Report

- Some earlier synthetic-PDF tests were recorded as successful without retaining the exact prompt and full response text. Those cases are marked as successful based on the recorded test outcome, and missing details are explicitly identified.
- This report reflects the tests performed; it is not proof of correctness for every possible PDF layout or question.
- Latency is environment- and API-dependent. The 50-page measurement is one observed run, not a service-level guarantee.
- The embedding-failure simulation remains untested.
- Backend recovery after rejected uploads has not been independently established.

## 9. Conclusion

Klarixa demonstrated working multimodal PDF question answering across text, tables, charts, diagrams and scanned documents. The recorded tests also demonstrate page-level citations, document isolation and abstention when the loaded document does not support an answer.

The test results expose specific weaknesses in broad retrieval, scanned descriptive content, complex table formatting and large-document latency. These limitations are documented rather than concealed and provide concrete targets for future improvement.
