# Contract Ownership and Dependency Direction

## Ownership

| Contract family | Owning package | Consumers |
|---|---|---|
| Geometry, identifiers, transforms, profiles, provenance, uncertainty | `reconstellate_core` | services, contracts, storage, backends, interfaces |
| Application repository ports and workflows | `reconstellate_services` | desktop/CLI/API adapters, storage implementations |
| Replaceable computational backend protocols | `reconstellate_contracts` | services and backend implementations |
| SQLite migrations and repository implementations | `reconstellate_storage` | application composition root only |
| External-library adapters | `reconstellate_backends` | application composition root only |
| Qt widgets and desktop composition | `reconstellate_desktop` | end user |

## Allowed dependency direction

```text
desktop ────────────────> services ─────> core
   │                         │
   ├─────────────────────────┴─────────> contracts ─────> core
   ├───────────────────────────────────> storage ───────> services + core
   └───────────────────────────────────> backends ──────> contracts + core
```

Core never imports the other packages. Services never import storage, backends or UI. Contracts never import implementations. Storage and computational backends never import desktop code.

The architecture test scans Python imports and fails when a forbidden edge appears. Update the test only when a documented architecture decision changes this graph.

