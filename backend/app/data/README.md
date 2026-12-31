# data

**Owner:** P3 (P1 wrote the first version)

**What goes here:** Data access code: the PostgreSQL versions of the repositories.

**Expected interface:** `TaskRepository`, `DocumentRepository`, `AuditRepository` in `backend/app/core/repositories.py`

**Notes:** The in-memory versions in `backend/app/core/memory_repositories.py` must behave the same.
The API tests run on both.

## Vector search

`ChunkRepository.search()` finds the pieces of a person's files that are most similar to a question.
`FileAnswers` uses it for every answer, and P5's agent for `document_qa`, with P4's protection.
`ChunkRetriever` offers the same search as a `Retriever`. The worker does not need it any more.

- It only reads files of the given owner. `_select_chunks()` is the one place that decides this.
- It compares every piece of that owner, so it always finds the best ones. An index such as HNSW can
  miss some, and needs one fixed embedding length.
- It needs the `vector` extension (migration 0010).

Measured on 31 December 2026 on one computer, with 2,000 own pieces among 20,000 and embeddings of
1,536 numbers: 0.06 seconds. Reading and comparing them in Python took 1.9 seconds.

**For P5:** `Retriever.search()` has no `document_id`. For a task about one file, `document_qa` takes
the 5 best pieces of all files and then keeps those of that file, so it can end up with none.

## CSV analysis

| File | What it does |
| --- | --- |
| `csv_table.py` | Reads the file, finds bad cells, calculates and groups |
| `csv_question.py` | Finds out which calculation a person asks for |
| `csv_analysis.py` | Writes the answer. P5's workflow, report and `csv_analyzer` tool use it |

**Calculations:** count, sum, average, median, standard deviation (n - 1, like `STDEV` in Excel),
lowest and highest value, for all rows or for every group.

**What it does with the data**

- Cells such as `N/A`, `-` and `null` are empty. Text in a column of numbers is invalid. Both are left
  out of the calculation, and the answer says how many.
- `₹1,20,000`, `Rs. 500`, `12%` and `(500)` are numbers. `1,5` is not, because it can mean 1.5.
- Half or more of the cells are not numbers: the column is text. So is one with dollars and rupees.
- Phone numbers, ids, PIN codes, years and passwords are never added up.
- Repeated rows are counted, and the answer says so.

**Questions:** the rules understand "average sales by city", "which month has the highest sales",
"median age" and "find missing values". They cannot filter ("sales in June", "above 500"), compare
two periods, use dates, or read other languages than English. Then the answer says so and gives an
overview, because a wrong number is worse than no number.

**"Which city has the highest sales?"** compares the totals of the cities, not the biggest single row.
The answer says which one it used.

**For P4 and P5:** `RuntimeGuard` also checks the output of `document_extractor`, which is the text of
the whole file. So a guarded run fails with "Unsafe tool output" for a CSV with an email address, a
phone number or more than 20,000 characters, before the analysis starts. The answer itself passes.
