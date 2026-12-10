# Secret hygiene and rotation

The checked-in project must not contain provider API keys, HMAC secrets,
tokens, or Qdrant credentials. Local configuration belongs in the ignored
`.env` file. Run the scanner before committing:

```powershell
python -m scripts.secret_scan .
```

If a credential has appeared in Git history, rotating the current value is not
enough. Rotate the provider credential, replace it in every local and
deployment configuration, and remove old history only through the approved
repository process.

Administrative knowledge and backup operations default to fail-closed. For
explicit local development, set `ALLOW_LOCAL_ADMIN_OPS=true`; do not use that
value in production.
