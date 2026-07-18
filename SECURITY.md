# Security

## API keys

RunningHub API keys are secrets. Do not commit keys, paste them into issues, screenshots, workflow JSON files, or chat messages.

The application keeps the key only in memory while a task is running. Persisted job configuration replaces it with `***REDACTED***`, and the browser clears the field after a successful submission.

If a key is exposed, revoke it in RunningHub immediately and create a replacement.

## Network scope

The local web server binds only to `127.0.0.1:8765`; it is not exposed to other computers on the LAN. Generated masks and configured workflow parameters are transmitted to RunningHub only when a RunningHub task is submitted.
