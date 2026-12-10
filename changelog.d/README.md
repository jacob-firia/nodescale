# Changelog fragments

A change a user of NodeScale would notice adds one fragment here, in the same commit. At release,
`towncrier build --version <VERSION>` collects them into `CHANGELOG.md` and deletes them.

Name a fragment `+<slug>.<type>.md`: a `+`, a short slug of your own (lowercase words joined by
hyphens), the type, and `.md`. The type is one of:

| Type | For |
|---|---|
| `added` | a new feature |
| `changed` | a change to existing behaviour |
| `deprecated` | something that will be removed in a later release |
| `removed` | something removed |
| `fixed` | a bug fix |
| `security` | a security fix |

The fragment holds one or two sentences, written for someone who uses NodeScale, not for someone
who reads its code. For example, `+sdk-deploy.added.md`:

```
`nodescale app deploy` sends a built app to a gateway, which rolls it out to the nodes named.
```

Preview the next release's notes with
`uv tool run --from towncrier==26.9.0 towncrier build --draft --version "$(cat VERSION)"`.
`scripts/release/check_versions.py` fails on a fragment whose name has an unknown type.
