# datasets

**Owner:** P3

**What goes here:** Sample and training data (`raw/` and `processed/`).

**Expected interface:** none that the API calls directly.

`raw/intent_requests.csv` has 400 example requests, 80 for each intent. Most were written by an AI
assistant and a few by P3. The intents are the names of P5's
workflows:

| Intent | The user wants | Not this |
|---|---|---|
| `document_summarization` | A short version of a file | One specific fact |
| `document_qa` | One fact from a file | A calculation |
| `csv_analysis` | A calculation, comparison or trend | A finished report |
| `report_generation` | A new report written | Only a number |
| `general_task` | Anything else | |

**Notes:** Do not commit private or personal data.
