# Security

This is a self-hosted personal-finance tool. Real deployments hold sensitive
financial data, so please report vulnerabilities privately.

- Use GitHub's **Report a vulnerability** (private advisory) on this repository.
- Do not open a public issue for security problems.
- Never post real bank exports, tokens or credentials in issues or pull requests.

## Rules for contributors

- No credentials, keys or real data in the repository, including history.
- Configuration comes from environment variables only (see `.env.example`).
- Test data is synthetic and lives in `backend/tests/fixtures/`.
