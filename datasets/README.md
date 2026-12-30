# datasets

**Owner:** P3

**What goes here:** Sample and training data (`raw/` and `processed/`).

**Expected interface:** none that the API calls directly.

`raw/intent_requests.csv` has 400 example requests, 80 for each intent. Most were written by an AI
assistant and a few by P3. The intents are a draft:

| Intent | The user wants | Not this |
|---|---|---|
| `summarize_document` | A short version of a file | One specific fact |
| `ask_document` | One fact from a file | A calculation |
| `analyze_data` | A calculation, comparison or trend | A finished report |
| `generate_report` | A new report written | Only a number |
| `other` | Anything else | |

**Notes:** Do not commit private or personal data.
