# Security policy

## Supported versions

Only the latest state of the `main` branch gets fixes. If you run Loomboard, keep it up to date.

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: on the repository page go to **Security → Report a vulnerability**. Only I can see what you send there.

Tell me what you found, how to reproduce it and what an attacker could do with it. I will answer within a week, and I will credit you in the fix unless you would rather stay anonymous.

## Scope

Things I especially want to hear about:

- getting into a project, file or conversation without being a member
- getting past sign-in, the session cookie or the rate limits
- anything that makes the server leak its Claude API key or other secrets
- user, file or Claude text ending up executed in someone's browser

Problems that need a compromised server, a malicious administrator or a misconfigured reverse proxy are out of scope, but I am still happy to read about them.
