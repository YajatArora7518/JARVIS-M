# Defect register

| Defect and cause | Change and verification |
| --- | --- |
| An uninstalled persona tag was requested on a laptop with one supported model | Default requests select an installed tag. Explicit configured models keep their meaning. Verified with qwen3.5:4b. |
| Stream errors and empty generations could appear as a successful answer | The provider validates completion, propagates interruptions and rejects empty output. Regression covers a truncated stream. |
| An unlisted model capability could pass proposal validation | Exact allowlist check rejects the proposal before execution. Invalid and duplicate Hermes steps have regression coverage. |
| Startup could register tools twice or queue duplicate prewarming | The pipeline rechecks after registration import. A lock admits one prewarm worker. |
| Different profiles shared chat history, legacy notes, planner or college service state | The active profile selects these stores and service instances. A two-profile regression verifies separation. |
| An unmatched or partial Chrome name could silently verify the first profile | Exact identifiers and a unique match are required. Missing and ambiguous identities fail closed. |
| ERP tab acquisition exceptions and failed quotes could report success or verification | Return an unverified ERP failure and propagate market quote success into verification. |
| Legacy adapters shipped example phone numbers | Removed built-in example numbers. Unit tests supply contacts in fixtures. Universal lookup consults the saved directory. |
| Google Contacts and College OAuth token saves indexed encrypted bytes as if they were a tuple | Store the complete Windows DPAPI ciphertext. Both implementations passed a synthetic encrypt/decrypt round trip. |
| A call correction or suggestion could enter an action route | Handle call corrections, Downloads previews and notes/reminder suggestions before generic command splitting. |
| Historical tests depended on the owner's browser, email, timetable, Git copy and market network | Supply isolated academic, browser and quote fixtures and read the real repository ancestry before isolation. Preserve registry assertions and external-operation guards. |

Known limitations include cold local inference latency, finite supported Hermes intents and unverified physical voice. The desktop-wide profile switch, every optional integration and background cancellation have not undergone exhaustive live testing.
