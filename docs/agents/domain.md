# Domain Docs

How the engineering skills should consume this repo's domain documentation.

## Before exploring

- Read `GLOSSARY.md` at the repo root when it exists.
- Read `GLOSSARY-MAP.md` instead if it exists, following the relevant context.
- Read ADRs in `docs/adr/` that touch the area being changed.

If these files do not exist, proceed silently. The domain-modeling skill creates them lazily when terminology or decisions are resolved.

## Layout

This is a single-context repo:

```
/
├── GLOSSARY.md
├── docs/adr/
└── src/
```

Use glossary vocabulary in issue titles, proposals, hypotheses, and tests. If output contradicts an ADR, surface that explicitly rather than silently overriding it.
