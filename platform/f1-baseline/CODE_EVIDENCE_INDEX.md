# Read-only Code Evidence Index

> **STATUS**: OBSERVED 2026-11-08 — NO CODE MODIFIED

## 1. Repository baselines

| Repository | Branch | HEAD | Dirty/untracked entries |
|---|---|---|---:|
| Cairn | main | `92727a6063c320162b1db22a53bb857059fc584a` | 197 |
| University OS | main | `a83f57d74ee075a38fdd622f7e7fce408dc8d785` | 39 |
| Pigeon | main | `d372fb06bd9676edb6fb11cefadcb5fab569eed3` | 160 |
| Agent Relay | main | `f2e9646697c9b6fef2f79f6f62088016226b41c3` | 37 |
| Cairn Dashboard | dashboard/hierarchy | `92727a6063c320162b1db22a53bb857059fc584a` | 67 |

## 2. Selected current file hashes

| File | SHA-256 |
|---|---|
| `cairn/server.mjs` | `A283A44CBF00086A02C7566B13C478D3B83243A80ABB42B86F785FA787675F32` |
| `cairn/lib/store.mjs` | `EF5171CB3DAA4B6FD0116EE189832A92D182D6330BE3AFFA1B7D55F0FCCDC655` |
| `cairn/lib/attention.mjs` | `8A660A18E887DB27192441F1BFE4D11EB28B9C4A9C0DCD8E52519B4434D10EFA` |
| `university-os/.../planning.py` | `0BCC03F721338285C449411000257B11900C6B8569662177293F37A6C25AF0DB` |
| `university-os/.../opportunities.py` | `1F6F9C11A4CB85A1C1E0C3E22830F60BA43CE3B761EBB3A7C4D8A0AD227BC54B` |
| `university-os/.../permissions.py` | `B308422E8A07EC3DCB1989B83CB1144BF9A5290517BD895B497214E009052F8E` |
| `university-os/.../protocol/boundary.py` | `8F8B4590766C8025E34E0A6E6721A792032F1EF13FF47F482FA798AA33A6071F` |
| `university-os/.../protocol/sessions.py` | `4070684C39A0A59B5D6EE67BEA6F1D0F9A3A4BF5ED966F8F9F8621B3CE7B2212` |
| `university-os/.../protocol/tools.py` | `442ABD56E5B88E52D7A4DA5617DBF3C502F22A08DF6B7DC0A0AE8465C6D2DE93` |
| `university-os/.../evidence/store.py` | `B9C971BA2A635FB50D88094AED748BD5678B2709EF7C17D787845ED5533031E0` |
| `university-os/.../evidence/completion.py` | `AFD3C2A366E0A5F972D5272A7D2D6D32D55DDCE6F66768457436F70655AA8130` |
| `pigeon/pigeon.py` | `4A169311006B41B11E1C3C804770524CF762950AA5096F417EE139291FB4F99F` |
| `pigeon/services/mail_service.py` | `431C0B444F1C44263AE5FDE129A08762A2C7A58916E73F07119536F06ADBCEC5` |
| `pigeon/adapters/local_drop.py` | `6AE9C5CAED433B1086B91267EED964D2DC70D945F6DBEC1CADEE07CAA6C798DE` |
| Relay receipt schema | `AC49223D9C2FE7DA2A351D1BA0D23CDEB15A3EE957C4C50B0402C748DDB50633` |

## 3. Evidence tags

- 【读码】Cairn task/notification stores, generic PATCH/DELETE, archive flags;
- 【读码】UOS Planning, ProposalStore, PermissionGate, SessionStore;
- 【读码】UOS EvidenceStore/EventLog/completion evaluator;
- 【读码】Pigeon execution/delivery separation and local-drop path;
- 【读码】Relay receipt field schema.

No live service, real API, private data or business repository was modified.
