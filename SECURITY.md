# Security Policy

Please report vulnerabilities privately through GitHub's
["Report a vulnerability"](https://github.com/sumedh908/market-intelligence-engine/security/advisories/new)
feature rather than a public issue.

Notes for deployers: `POST /analyze` has no authentication or rate limiting and each call spends
Anthropic API credit. Put it behind your own access control before exposing it publicly, and never
commit your `ANTHROPIC_API_KEY`.
