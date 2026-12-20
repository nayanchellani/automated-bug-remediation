# Static repair evaluation

Run from the repository root in PowerShell after installing backend and analyzer dependencies.

```powershell
Push-Location backend
.\.venv\Scripts\python.exe ..\eval\repairs.py gemini
Pop-Location
```

Pass `openai` instead for the second provider, or omit the provider to run all configured models. The runner uses server environment keys only. It sends five synthetic snippets to the selected provider and may incur charges. It never sends repository source or executes generated code.

| Model | Static checks | Reference matches |
| --- | --- | --- |
| gemini-3.5-flash-lite | 5/5 | 5/5 |
| gpt-4.1-mini | Skipped | No live key |

The reference check compares Python syntax trees without location metadata and JavaScript text without whitespace or semicolons. Equivalent alternatives can miss this strict reference. Five small examples measure output handling and basic repair quality only. They do not establish runtime correctness or production accuracy.
