# Insitu

**Version 0.31**

Insitu is a portable MCP server for **situated identity**: who you are *here*. This document explains the system as it currently stands. What changed between versions is in `CHANGELOG.md`.

An **article** is a portable section of standing guidance. A **skill** is a procedure the host should expose as `/name`. A **protocol** is the assembled, project-specific "who I am here."

---

## 1. Purpose

One vault holds reusable **articles** of standing agent guidance, **roles** that group them, **skills** the host should expose as `/name`, and versioned **packs** a project can install. A **project map** names which of those belong in this folder. `resolve_protocol` composes that set. `materialize` writes the composed core into files the host already injects at session start, plus mapped skill copies under host skill directories.

It solves the common problem of working-with-me guidance being scattered, duplicated, and drifted across projects and hosts (Cursor rules, `AGENTS.md`, `CLAUDE.md`, skill trees, and the rest) by:

- Keeping every reusable article and skill in one vault
- Letting each project declare exactly which articles, roles, packs, and skills belong here
- Writing the composed core and mapped skills into files the host already loads (`materialize`)
- Giving agents `project_status` and `resolve_protocol` to inspect the same composition, `get_article` to pull on-demand pieces, and `get_skill` to inspect a skill body

If the composed pack never sits in the loaded constitution, Insitu is a filing cabinet. Host injection is a kill condition, not a polish item.

The first user is local. The system is structured so someone else could adopt it. It is not an enterprise product.

---

## 2. Scope and boundaries

Insitu owns **user operating context**: who the user is *as it affects how an agent should work with them*, how they want to be worked with, the methodologies and interaction principles they apply across projects, and other durable guidance that belongs in the loaded operating text.

**Inclusion test (host-document test).** A file is an article if you would put it in a Cursor rule, an `AGENTS.md`, or a `CLAUDE.md` so the agent operates differently toward you or the work. Style, method, constraint, and interaction-relevant identity are kinds of content, not different kinds of object. A movie log or a full biography fails the test: that is wiki or primer material.

A **skill** is not an article. Concatenating it into the protocol would not create a slash command.

Insitu does **not** model engineering or system context: repository knowledge, component ontologies, system facts (auth, security posture, integration quirks), or cross-repo task composition. That is the domain of a dev-context system, and the two are expected to run side by side as separate MCP servers.

Rule of thumb: if it describes *how to work with the user*, it belongs in Insitu; if it describes a *system*, it belongs in the dev-context tool. Gray zone (for example "I prefer pytest"): treat as an article unless it is a fact about a specific repo.

---

## 3. Core concepts

| Concept | Definition |
|---------|----------|
| **Provision** | Anything Insitu provides to a project, at any grain: an article, a role, a skill, a pack, or a member pulled out of one. It names a relationship rather than a size, so it sits above the rows below rather than beside them. Use it when the grain is not the point — "which provisions does this project subscribe to?" — and use the specific noun when it is. |
| **Article** | One portable section of standing agent guidance. A markdown file in the vault. Composed into a protocol. |
| **Protocol** | The assembled, project-specific "how to work with me" document. Not an authored source file. Produced by `resolve_protocol` and written by `materialize` into the host adapters. Hosts each have their own name for the equivalent loaded text (rule, constitution, `CLAUDE.md`). |
| **Project** | A named binding that selects which articles make up a protocol. The project key is the directory name under `projects/`. An address `nexus/node` is stored as `projects/nexus~node/`. |
| **`_global`** | A distinguished project whose composed core is automatically included in every other project's protocol, unless the project opts out. Keep it very small: only articles that truly transcend projects. |
| **Role** | A named, ordered pack of articles and skills. A project includes a role instead of listing every member. Membership lives in `roles/<id>.yaml` and nowhere else. |
| **Core** | Articles always injected into the protocol. |
| **On-demand** | Articles associated with a project but only loaded when the work needs them (`get_article`). Their titles and descriptions are surfaced on the resolved protocol so agents know what they can pull. |
| **Pack** | Versioned bundle of articles and roles, authored outside the vault. Installed copy lives under `library/<id>/<version>/`. An optional `skills/` folder is copied onto the shelf. |
| **Library** | Vault shelf of pulled pack versions. Not native `articles/`. |
| **Import record** | A project map entry: this node uses a whole **capability** or listed **articles** from a pack id at `version` or `latest`. |
| **Skill** | A procedure the host discovers as `/name`. Vault object under `skills/<id>/SKILL.md`. Membership is `roles/<id>.yaml` `skills:` plus `map.yaml` `skills:`. `_global.skills` is not inherited. |

---

## 4. Vault layout

```text
vault/
├── articles/                     # all articles live here
│   ├── interaction/
│   │   ├── summary-first.md
│   │   └── how-i-work-with-ai.md
│   ├── methodology/
│   │   └── ai-system-development.md
│   └── knowledge/
│       └── about-me.md
├── provenance/                   # why-logs; same path as the article id
│   ├── interaction/
│   │   └── summary-first.md
│   └── skills/
│       └── close-books.md
├── skills/                       # first-class skill objects
│   └── close-books/
│       ├── SKILL.md
│       └── scripts/              # optional; copied on materialize
├── roles/                        # named packs
│   ├── clerk.yaml
│   └── steward.yaml
├── projects/
│   ├── _global/
│   │   └── map.yaml
│   └── river-ledger/             # named after the working folder
│       ├── map.yaml
│       └── notes.md              # optional free-form project notes
├── config/
│   ├── operators.yaml            # operator classes
│   └── pack-repos.yaml           # optional; zero to many pack repos
└── library/                      # pulled pack versions
    ├── lock.yaml
    └── <pack-id>/<version>/      # mini-vault: articles/, roles/, pack.yaml, VERSION
```

`materialize` writes into the **project checkout** (the working folder), not into the vault:

```text
<working-folder>/
└── AGENTS.md                     # default surface, only when platforms.yaml is absent and the file is missing or already stamped
```

Any other adapter or skill copy is a path in `platforms.yaml` beside `nexus.md` (§10). There is no fixed set of host folders. Install assets (routers, MCP config examples) ship with the **server**, not inside each user's vault (§11).

Folders under `articles/` are a human convention. They are not a type system and do not change load behavior. **Roles** are a type system: they change composition. Do not treat an article folder as a role.

---

## 5. Project identity

The project key **is** the directory name under `projects/`. An address `nexus/node` is stored as `projects/nexus~node/`, so a nexus map and a child map stay siblings.

**Convention.** Outside an install tree, the working folder's basename is the project key. Mixed-case folder names fold to lowercase (`ProjectName/` loads `projects/projectname/`). Work in `river-ledger/` and the server loads `projects/river-ledger/`.

When `INSITU_ROOT` points at a folder that has `nexus.md`, the key is the address derived from that file. A nested nexus is addressed by its own name (`pier`). A node of that nexus is `pier/skiff`. The folder basename is not the key. A unique bare name still resolves (`skiff` loads `pier/skiff` when only one node has that name). An ambiguous bare name does not. A two-segment address whose second part is itself a nexus does not resolve; use that nexus's own name. `INSITU_ROOT` is the install tree, not a second vault.

**Each row says whether its chair is sensitive.** The Sensitive cell belongs to that chair alone, node or nexus. A nested nexus reads its own row in the parent's `nexus.md`, a node reads its row in its nexus's file, and nothing passes up or down the tree. Every row says yes or no. A blank or unreadable cell is never read as inherit: `validate` reports it as `registry_sensitive_unset`.

**Labels, not identity.** `map.yaml` may carry `repo`, `name`, and `aka` for display and colloquial lookup. They do not change which project is selected.

**Miss.** If no `projects/<dirname>/` exists, `resolve_protocol` returns a structured miss naming the key it tried and the path that was missing. An address names the encoded dirname (`projects/pier~skiff/` for `pier/skiff`). It does not scan the article catalog, and it does not return an empty protocol that looks like success.

**Vault root** is a server concern, not a field on the project map: `INSITU_HOME`, else `--vault`, else `~/.insitu`. One vault per process. A project lives inside a vault; it does not point at one. Pointing the process at another vault is how demos work.

**Charset.** Each project-key segment, article path segment, role id, pack id, and skill id is `a-z`, `0-9`, `-`. A project key is one segment, or two segments with a single `/`. Article ids may have several segments. Skill ids, role ids, and pack ids are one segment. `_global` is the only reserved `_` name. Reject `..`, a `~` in a segment, absolute paths, and anything that would escape `articles/`, `provenance/`, `projects/`, `roles/`, `library/`, or `skills/`.

**Not in v1:** a repo-local override file, or a per-repo vault pointer. An install that has `nexus.md` already derives the key from the tree.

---

## 6. Project map

```yaml
# projects/<folder-name>/map.yaml
repo: river-ledger                # repo identity (label)
name: River Ledger                # optional display name
aka: [rl, riverledger]            # optional colloquial names
roles:                            # optional; ordered role packs
  - clerk
core:                             # ordered; always injected
  - interaction/how-i-work-with-ai
on_demand:                        # associated but not auto-injected
  - knowledge/deep-domain-x
imports:                          # optional; capability / article installs
  - pack: domainprime
    version: 0.1.0                # or latest; omit members = whole capability
  # - pack: voices
  #   version: 1.1
  #   articles: [identity/x]      # core members
  #   on_demand: [identity/z]     # indexed, not injected
skills:                           # optional; omit when empty
  - close-books
include_global: true              # optional; default true. Set false to
                                  # exclude _global's composed core.
```

- Order in `roles`, then `imports`, then `core` (and in `_global`) is significant and is preserved in the resolved protocol.
- Paths are relative to the `articles/` directory and use `/` separators.
- `_global` uses the same schema. Its `on_demand` list is normally empty, `include_global` is meaningless there, and it does not need `repo`.
- Free-form project context lives in the optional `notes.md`, not in `map.yaml`.
- There is no `vault:` field on this file.
- A leftover `available:` key is read as `on_demand` and reported as `legacy_available_key`. Both keys on one file is `both_keys_present`. Mutations write `on_demand` only.

### 6.1 Roles

A **role** is a named, ordered pack of articles and skills: how a kind of project carries a shared set without listing every member on every map, and without stuffing `_global`. Roles are vault content, not server builtins; the server has no built-in role names.

**On disk.** One file per role, `roles/<id>.yaml`, the filename stem being the role id. Missing `roles/` is empty.

```yaml
# roles/clerk.yaml
name: Clerk                       # optional display name
description: Receive the inbox; propose cross-project notes upward.
core:
  - methodology/clerk-inbox
on_demand: []                     # optional; default empty
skills:                           # optional; omit when empty
  - close-books
```

- `core` and `on_demand` use the same article-id rules as a project map.
- `skills` uses the same skill-id rules as a project map. Omit the key when empty.
- A role must not list another role. No nesting.
- Unknown extra fields are ignored on load, though `validate` may warn.

**Members from the shelf.** A role may carry `imports:`, a list of `{pack, version}` records in the same shape a map uses, with `latest` floating the same way. A member with no native copy resolves from the first listed pack that carries it, for articles and skills alike. A member with a native copy resolves natively, and when an imported pack also carries it, `resolve_protocol` returns it under `shadowed` and `validate` reports it as `shadowed_role_member`. That is how an article written in this vault moves into a pack: the role imports the pack, the native copy is deleted, and every map wearing the role composes the same id from the shelf without a map edit. `delete_article` and `delete_skill` keep the member on any role whose imports carry it, name those roles under `from_shelf`, and strip it only from roles that would be left without a copy.

```yaml
# roles/clerk.yaml
core:
  - methodology/clerk-inbox       # native
  - methodology/close-of-day      # carried by ledger-kit
imports:
  - pack: ledger-kit
    version: "0.4.0"
```

A pack version a role imports counts as cited. Seeding a newer version does not drop it, `list_packs` names the maps wearing the role, and `remove_pack` refuses with `pack_cited_by_role` until the role stops importing it. A role import naming a version that is not on the shelf is the same structured miss a map's import gets.

**Membership has one home.** An article does not declare its roles. Membership is a fact about the role file, and an article belongs to it the way a song belongs to a playlist: the playlist knows. Article frontmatter cannot be the membership source, because injection order must be explicit and stable, and because a frontmatter tag would silently enlarge every protocol carrying that article. `get_role` answers membership from the file that owns it. A stale `roles:` key left in an article by an older vault is ignored on load, never read, and never rewritten.

**Project includes.** `map.yaml` `roles:` is an ordered list of role ids. A project may also list articles directly in `core` / `on_demand`, and skills directly in `skills:`. First occurrence wins when the same article or skill appears in a role and again on the map.

**Not a mode.** A role is composition, not a runtime hat. Including a role means those articles and skills are in the protocol. It does not switch behavior sets or change tool privilege.

**`_global` vs roles.** `_global` is the tiny "every project, always" prefix (reply shape, output voice). A role is "every project of this kind." Do not put role behavior on `_global` in order to skip roles. A project that must not receive another kind's rules simply does not include that role.

### 6.2 Packs and the library

Pull, not push. A node **installs** a whole capability, a listed article, or a listed skill at a pack version (`install_capability` / `install_article` / `install_skill`). Insitu resolves `library/<id>/<version>/` first, then `config/pack-repos.yaml` (zero to many; missing or empty is shelf-only). On a hit it copies the pack interior onto the shelf and writes **that** map. On a miss it returns a structured available-versions list, newest first, and does not write the map. Installing never injects into other projects.

User-facing language is "install capability X 1.0," "install identity x at 1.1," "install skill close-hatch at 0.1.0." Not "pin a pack." `fetch_pack` and `remove_pack` are vault admin: seed or delete a shelf version. `update_project` does not pull.

**Pack kind.** A pack declares `kind: capability` or `kind: theme` in `pack.yaml`, and the declaration binds. A capability pack is meant to be taken whole, and its `roles/<pack-id>.yaml` is the delivery manifest. A theme pack is a menu whose members are taken one at a time; `install_capability` against one is refused with `theme_pack_not_capability` and the members are named.

**Shelf.** `library/<pack-id>/<version>/` is a mini-vault (`articles/`, `roles/`, `pack.yaml`, `VERSION`, optional `skills/`). Pack-delivered skills stay on the shelf; `materialize` writes host copies from that shelf version. A whole-capability install expands that version's `roles/<pack>.yaml`, skills included. `pack.yaml` `skills:` is the catalog of what the pack contains; a skill listed only there still needs `install_skill`. Multiple versions of one id sit side by side, `library/lock.yaml` inventories what is on disk, and native `articles/`, `roles/`, and `skills/` are never merged into.

**Unreleased shelf copies.** Re-harvesting or re-fetching a version already on the shelf, with changed bytes, is how a product's edit composes without a release: preview, confirm, materialize. That refresh marks the version `dev: true` in `library/lock.yaml`, because its bytes may no longer match what was released under that number. `get_pack`, `list_packs`, and the refresh result show the mark, and `validate` reports it as `unreleased_pack` with the maps composing it. Only a new version clears it, so the release that ships the edit bumps the provisions version. The mark means changed since this version landed; Insitu runs no git and does not compare against a tag.

**Version on a record** is semver (sticky) or `latest` (floats on each resolve and materialize). An exact pin alongside a newer copy composes the pin and reports `newer_available`. Do not auto-upgrade, and do not force other nodes onto a newer version.

**Composition.** `expand(imports)` walks map records in order, resolving `latest` first. A whole capability expands that version's `roles/<pack>.yaml` like a native role, articles and skills. A record's `articles:` are core members and its `on_demand:` are indexed rather than injected. A record's `skills:` compose with native role and map skills. The same article or skill id arriving from two records on one project is a hard error. Native `roles:` never searches `library/`, and `imports:` never searches vault `roles/`. `get_article` looks in native `articles/` first, then this project's import records at their versions.

**Pack repos** are working copies with one `VERSION`, so a repo query returns that version only. Older versions live on the shelf once pulled.

**Unreferenced versions** — on disk, cited by no map, not the current target of a `latest` — are the finding `unreferenced_version`. `fix` does not delete them. `fetch_pack` drops them for the pack it just seeded, in the same call, and returns `removed`. `remove_pack` is the deliberate delete, on confirm.

**Product public contracts** are harvested, not fetched from a pack repo. A product checkout lists members in `provisions/pack.yaml` (`id`, `path` into that product's tree, a **provision** `version` independent of the product release). `harvest_provisions` copies those whole files onto the shelf in ordinary pack shape, writes no maps, and returns the same `used_by` / `removed` / `first_harvest` notice `fetch_pack` does. Absent yaml is success with `harvested: false`. Unchanged provision version is `already_present`. Theme packs; chairs subscribe to members. Generic trigger: install or update of a checkout. Not a sibling updater name.

**Seeding is the delivery, so `fetch_pack` says who received it.** Every result returns `used_by`: the maps that compose that version now, at the grain each takes it. A `latest` record resolves to the newest version on the shelf, so seeding moves its consumers without anyone editing a map, and the tool doing the seeding is the only party positioned to know at that moment. `list_packs` reports the same list from the same computation, so the two cannot drift. The same result returns `removed`: other on-shelf versions of that pack that no map composes after this call. The previous copy is unreferenced in the same moment a `latest` pin moved. An exact pin still names its version, and that copy stays. Re-fetch from the pack repo to get a dropped version back.

**A split pin warns rather than refusing.** A map keys imports by pack plus version, so one pack can occupy two rows. Installing an article or a skill from a second version duplicates no member, so nothing else objects and the map splits without anyone deciding to split it. `install_article` and `install_skill` therefore return a `cross_version_pin` warning naming both versions. A warning, because two rows can be deliberate: a chair may want a skill from a newer version while holding its articles back. The refusal already in place for the same article at two versions (`duplicate_import_article`) is the right strength for that case, and this one is weaker. The comparison is on the version string a record stores, so a map whose rows all read `latest` never trips it, and several rows at one version — a capability import beside a skill import — are the ordinary shape rather than the defect.

### 6.3 Operator classes

Two classes, stored in `config/operators.yaml` beside `pack-repos.yaml`. This is vault state rather than install-folder state, because `INSITU_HOME` moves and the code checkout is shared. It is a discipline gate against casual cross-map writes, not a security boundary: the file is hand-editable by anything with a shell.

```yaml
default_class: bound
classes:                            # optional; named classes beyond the two rungs
  sensitive:
    obligations:
      core: [methodology/discreet]  # composed whether or not a map lists it
    prohibitions: [methodology/loud]
projects:
  river-ledger: admin               # one class stays a bare string
  gno: [bound, sensitive]           # a chair holds a set
```

A chair holds a **set** of classes. `admin` and `bound` are the rights ladder and cannot be redefined by a file, or the same word would mean different things in different vaults. Any other class is defined in `classes:` and carries rights, obligations, and prohibitions.

**Rights are the union over the set, on a two-rung ladder.** One `admin` rung anywhere carries the whole set. The ladder stays two rungs deliberately: a union is only unambiguous while there is nothing to be ambiguous about.

| Rights | Mutate maps | Mutate shared objects | `materialize` | Grant / revoke |
|---|---|---|---|---|
| **admin** | any project key when no install root is set; otherwise this nexus and the addresses under it, and any key for the top nexus | yes | any project, into that project's own checkout | yes |
| **bound** (default) | this project only | only what no other map composes | this folder only | no |

**An obligation is composed because of what the chair is, not what it chose.** It appears in no `map.yaml`, and `include_global: false` does not shed it — opting out of `_global` is a choice, and an obligation is the thing that is not. Order is in §8.

**A prohibition refuses at a write and excludes at resolution.** `link_article`, `install_article`, and `install_capability` refuse with `prohibited_by_class` and write nothing: someone is asking for it right now, so the honest answer is no. Resolution instead drops the article and reports it under `excluded`. A map can acquire a prohibition without its occupant touching anything, and failing the resolve would buy enforcement at the price of that chair's whole protocol. Excluding the article enforces the prohibition exactly.

Where one held class imposes what another forbids, the prohibition wins and `validate` reports `obligation_prohibited`, because the config is contradictory and a person has to settle it.

**Visibility is the load-bearing half.** Two chairs on the same `map.yaml` compose differently once a class imposes anything, so every surface that explains a composition names the classes and what they did: `resolve_protocol` returns `classes`, `imposed`, and `excluded`; `project_status` prints them on its card; the generated protocol header carries a `classes:` line; `where_used` and validate's unreferenced findings count an imposed article as used. Without that, the same map means different things depending on a file the reader cannot see from here.

`validate` also reports `missing_obligation` and `missing_prohibition` for a declaration naming an article that does not exist. The first is the sharper one: an obligation that resolves nowhere fails resolution for every chair in that class at once.

**The calling chair** is the address derived from `working_folder` when that folder sits inside `INSITU_ROOT`, and the basename, case-folded, otherwise. A folder inside the tree that is not a chair is `not_in_registry`. Every mutating map tool requires the folder, and a bound chair whose key is not `project` gets `chair_bound`. An admin of a nexus writes maps for that nexus and addresses under it. The admin of the top nexus writes any map. An admin outside that prefix gets `admin_scope`. A chair's classes come from its operator row, plus `sensitive` when its own registry row is marked sensitive. A nexus passes no class to the maps under it. `sensitive` is a class, not a third rights rung. `materialize` takes the same gate; naming no project means this folder's own map, which is always allowed.

**`materialize` reads `working_folder` twice.** For the gate it is the calling chair; for the write it is the destination. Inside an install, a named `project` must be that folder's address (a unique bare name counts). Outside it, the named project must match the folder basename, for every class and in a pre-init vault. A mismatch is `folder_project_mismatch`, and nothing is written, not even the folder. An address key with no `INSITU_ROOT` is `registry_required`. A sweep names each project's own checkout, so correct usage never meets the refusal.

The destination must already exist and be a directory. A missing path is `working_folder_missing`; a file is `working_folder_not_directory`. Both results name the path and tell the caller to stop and ask which folder this project lives in. `materialize` does not create checkouts. Creating a missing folder is how a relative project key and the wrong cwd become a second tree of generated host files.

**Reach, not ownership.** An article, role, or skill belongs to no single map, so binding one to a key would be a category error. What is gated instead is reach: a write that changes what a map other than the calling chair composes is composition authority, and that is admin. The writers of shared objects therefore also take `working_folder`, including `validate` when `fix=true`.

Three consequences follow, and they are the whole rule:

- **Authoring is open to every chair.** `create_*` touches nothing that exists, so it is always allowed. A bound chair writing its own guidance never meets the gate.
- **Editing is open until something else composes it.** An article no map carries, or one only this chair carries, is this chair's to change. The moment a second map composes it, the write is refused with `shared_object`, naming the maps in `used_by`.
- **A role is the sharp case.** Role membership reaches every map carrying that role without touching any of them, which is exactly the change a bound chair should not make alone.

Reach is measured as composition, not as a direct link: an article pulled in through a role counts, and an article on `_global` reaches everything.

**Inspect stays free.** `list_*`, `get_*`, `where_used`, `project_status`, `resolve_protocol`, `operators`, and read-only `validate` may name another project. Vault-store tools (`fetch_pack`, `remove_pack`, pack authoring) stay store-scoped: they write the store, never another project's map.

**Pre-init.** No `operators.yaml` means the vault behaves as it did before classes existed, and every gated result carries a warning naming the fix. Failing closed would lock every chair out of a vault with no admin registered to unlock it. `working_folder` is required either way.

**Bootstrap** is `insitu init --admin <key>` on the command line, guarded to succeed only when no admin exists. It is deliberately not an MCP tool, so an agent cannot claim admin mid-session. Bare `insitu` still starts the server. `grant` and `revoke` are MCP tools that refuse a non-admin caller, and revoking the only admin is refused (`last_admin`).

This is not multi-user ACL.

### 6.4 Validation

`validate` is read-only unless `fix=true`. It checks that every referenced article, role, and skill exists; that ids match paths; that required frontmatter is present; that map entries are not duplicated; and that each exact import record has its version on disk with the listed members present. A broken exact pin is a hard error, as is the same article or skill id arriving from two import records on one project.

**Findings** (`empty_projects`, `empty_roles`, `unreferenced`, `not_in_any_protocol`, `unreferenced_version`, `global_skills_not_inherited`) are authoring hygiene. They never fail `ok`, `fix` never consumes them, and they are not a prompt to delete anything. `fix` applies only safe repairs, on map-local copies; it does not rewrite role files, because that would change every project using the role.

### 6.5 Conflict and mention

Two facts about an article's text relative to a composition. They look alike and are deliberately opposite: one is declared and refuses, the other is inferred and only informs.

**Conflict is declared.** `conflicts:` on an article names another article that must not be composed beside it. It is symmetric on read, so one side declaring is the whole relation and an author states it once.

- **Write refuses.** `link_article`, `install_article`, and `install_capability` refuse with `conflicts_with_composed` when the arriving article conflicts with one this project already composes, core or on-demand, natively or through a role or import. Nothing is written. A capability whose own members conflict with each other is `pack_conflicts_internally`: no project could compose that pack whole, so the defect is the pack's.
- **Resolution warns.** `resolve_protocol` reports `conflicts` and still composes. A map may pin `latest`, so an upstream declaration could otherwise make untouched checkouts unresolvable, and a chair that changed nothing would get an error instead of a protocol. Refusal belongs where someone chose the thing.
- **Validation** reports `missing_conflict` when a declaration names an article that does not exist. Such a declaration reads like a live guard and refuses nothing, which is worse than no declaration at all.
- **Within one vault or one pack.** A pack author cannot declare against an article in a private vault they have never seen, so a conflict spanning the two is not expressible.

**A mention is not declared.** Composition scans an installed article's text for other article ids and reports, as `mentions_not_composed`, the ones this project does not compose. `install_article`, `install_capability`, and `install_skill` carry it, so an agent can offer the companions at the moment of the install rather than leaving prose to be read and hoped over.

- An id that resolves nowhere is not reported. That is a broken reference, and naming it at install would put it in front of someone who cannot fix it from where they are standing.
- Only article ids are scanned, since they carry a `/` and are unambiguous in prose. A skill id is a single segment and would match ordinary words.
- The result is an offer, not a finding, which is why an inferred signal is enough here. A mention that turns out to be a contrast rather than a prerequisite costs one declined suggestion. Sorting the two is a human step and belongs to an audit, not to an install.

**Why the strengths differ.** A conflict, composed, produces an actively wrong document: the chair holds two contradictory rules and follows one confidently. A missing companion produces an incomplete one, which the reader notices. And a scan cannot tell an incompatibility from a cross-reference, so refusing on an inferred signal would refuse correct compositions. You can offer on a guess. You cannot refuse on one.

---

## 7. Article format

Articles are Markdown files with YAML frontmatter.

```markdown
---
id: interaction/how-i-work-with-ai
title: How I Work with AI
description: Standing interaction and collaboration preferences
tags: [interaction, core]
created: 2026-08-15
updated: 2026-08-16
---

# How I Work with AI

... content ...
```

- `id` must match the path relative to `articles/`, without `.md`.
- `title` and `description` are **required**. They are surfaced when listing articles and when advertising on-demand articles on a resolved protocol.
- `conflicts:` is an optional list of article ids this article must not be composed beside (§6.5).
- Remaining frontmatter fields are optional but recommended.
- Composition emits the heading from `title`, replacing a leading H1 in the body rather than doubling it. An article therefore cannot be authored so that it merges silently into the text of the one before it.
- Content is ordinary Markdown. An article must not include or transclude another. Composition happens only through project maps and role packs.
- The why-log for an article is `provenance/<id>.md` (§12). It is not itself an article, and listing, validation, and resolution never scan `provenance/`.

---

## 8. Resolution

```
global_composed = expand(_global.roles).core + expand(_global.imports).core + _global.core
imposed         = obligations of every class this chair holds      # §6.3

protocol.core =
    global_composed                 # if include_global
  + imposed.core
  + expand(project.roles).core
  + expand(project.imports).core
  + project.core

protocol.on_demand =
    imposed.on_demand
  + expand(project.roles).on_demand
  + expand(project.imports).on_demand
  + project.on_demand
                                    # first-wins dedup throughout
                                    # then anything this chair's classes
                                    # prohibit is dropped and reported
```

Imposed sets run broadest to narrowest, and both run ahead of anything the map chose. `_global` is the universal imposition and can be opted out of; a class obligation is narrower and cannot, so it sits after `_global` and before the first thing this project asked for.

`expand(roles)` walks the project's `roles:` list in order and concatenates each role's `core` (or `on_demand`). `include_global` injects `_global`'s composed core: its roles expanded, then its imported core articles, then its own core list. `_global.on_demand` is never pulled into another project. An import's `on_demand` list and any skills on `_global` stay on that map.

- **Order is preserved**, and order is injection order. Where guidance conflicts, later entries refine earlier ones: project articles take precedence over roles and imports, and roles over `_global`.
- **Duplicates:** the first occurrence wins and later ones are dropped. `validate` reports them; `fix=true` removes them from map-local copies only.
- **Missing `_global`:** an empty global core. A fresh clone resolves before anyone writes `_global`.
- **Missing `roles/`:** no role packs. A map that names a role then fails.
- **Missing references are a hard error.** A map or role file naming an article, role, or skill that does not exist fails resolution with an error naming the broken reference. Determinism over convenience.
- **An unparseable file is a hard error naming that file.** A malformed article, skill, role, map, lock, pack, or config file fails with its own path and parse position (`VaultReadError`) wherever it is read. Pack trees count: content Insitu did not author still gets named rather than swallowed.
- **Syntax and semantics fail differently.** A file that will not parse raises `VaultReadError`. A file that parses but carries a bad value returns its own structured miss. The first says the file is unreadable, the second says it was read and is wrong.
- **On-demand articles are not in the protocol content.** The resolved protocol carries an **index** of them (id, title, description, size) so the agent knows what it can request via `get_article`.
- **Skills index.** After the on-demand index, `resolve_protocol` lists composed skills (id, name, description, size): `expand(project.roles).skills`, then pack import skills (capability via the pack role, or a record's `skills:`), then native `project.skills`. No skill content — skill text is never injected into core. First-wins inside native lists. A missing skill id is `missing_skill`; a native-and-pack or two-pack collision is `duplicate_import_skill`. `_global.skills` is not inherited, and skills on a role that `_global` carries do not fan into other projects.
- **Size metadata** comes *before* the core bodies: article count, total bytes, and estimated tokens (`chars / 4`, labeled an estimate), plus the same fields per article, and a separate `skills_size` summary. Size is an authoring surface, not telemetry. A user should be able to see protocol weight and trim it before it bloats every session.
- **Aliases** (`name`, `aka`) do not select a protocol. They are for `list_projects`, and for an agent that heard "RL" and needs to know it means `river-ledger`.

---

## 9. MCP tool surface

| Group | Tools |
|---|---|
| **Compose** | `resolve_protocol` (ordered core, on-demand index, skills index, expanded roles, size totals), `get_article`, `list_on_demand` |
| **Inspect** | `list_articles`, `list_projects`, `get_project`, `project_status`, `list_roles`, `get_role`, `list_skills`, `get_skill`, `list_packs`, `get_pack`, `where_used`, `where_used_skill`, `operators`, `validate` |
| **Article authoring** | `create_article`, `update_article`, `delete_article` |
| **Roles** | `create_role`, `update_role`, `delete_role` |
| **Projects and maps** | `create_project`, `update_project`, `delete_project`, `link_article`, `unlink_article` |
| **Skills** | `create_skill`, `update_skill`, `delete_skill`, `link_skill`, `unlink_skill` |
| **Packs** | `install_capability`, `install_article`, `install_skill`, `uninstall_capability`, `uninstall_article`, `uninstall_skill`, `fetch_pack`, `remove_pack` |
| **Operators** | `grant`, `revoke` |
| **Enforcement** | `materialize` |

`update_article` takes either a whole-body `content` replacement or a surgical `old_string` / `new_string` patch (both required together; refused unless the old string matches exactly once). Do not pass `content` and a patch in the same call. A successful write returns `change` as `patch`, `content`, or `fields`. Why-only calls (no body or frontmatter change) still return `no_changes`.

`resolve_protocol` is a live inspect tool: weigh the composition, refresh mid-session, compare against a materialized header. It is not how core guidance enters the session (§10). `list_articles` is a bootstrapping and authoring tool — see what exists, check sizes, then link — not agent-session bootstrap. `list_skills` is the same job for skills: native vault skills, then each shelf copy, with `origin`. Not session start. `project_status` is a folder inspect card and never writes.

Native vault skills use `link_skill`; pack skills use `install_skill`. Either returns `already_linked` when the skill is already composed for that project (via a role, a map list, or an import). `link_article(..., target="skills")` is `invalid_target`. `create_role` may set `skills=`. `update_role` takes `add_skills` / `remove_skills` under the same preview/confirm gate as article members. `where_used_skill` names maps and role files. `delete_skill` unlinks both.

**Linking and installing refuse a declared conflict or a class prohibition, and installing reports what the text mentions** (§6.3, §6.5). Resolution warns on a conflict and excludes a prohibited article; it refuses neither.

**Deletes are user-gated.** `delete_*` and `remove_pack` preview without writing unless `confirm=true` carries the preview's `expected`. Deleting an article unlinks it from role files and maps, then removes the article and its why-log. Deleting a project removes `projects/<key>/` only; articles and roles stay, and `_global` cannot be deleted (`cannot_delete_global`).

**Every write result includes `affects_projects`,** and previews may carry the same list. After an authoring write, if this chair's project key is in that list, rematerialize and start a new session.

**Every mutating tool takes `working_folder`** (§6.3). Inspect tools do not.

**Every advertised tool declares all four MCP annotations** (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`), matched to what its handler does. Reads are read-only and idempotent, `create_*` is not idempotent, `delete_*` and `remove_pack` are destructive, and nothing is open-world: there is no network and no subprocess, and `fetch_pack` resolves from a local path or a configured local source.

There is no `list_protocols` or `get_protocol`. A protocol is not a catalog row. It is what `resolve_protocol` returns and what `materialize` writes.

**Deliberately absent:** search, ACL, `rename_article` / `rename_role` / `rename_project`, and nested roles. Registering the first admin is not a tool either; it is `insitu init --admin` on the command line.

---

## 10. Materialize: the adapter contract

MCP cannot put text into the system prompt. Only the host can. A constitution line that says "call `resolve_protocol`" is a pull, and a tool result is retrieved text, not standing instruction. Core protocol therefore enters the session through **files the host already auto-loads**, and `materialize` is that path. MCP stays for inspect, on-demand, authoring, and "this header is stale."

Hard rules that must fire even if Insitu is down (privacy, never-fabricate, discretion) stay in the hand-authored constitution. `materialize` never edits those files.

### 10.1 Which hosts

Which adapters `materialize` writes is an environment fact, which hosts this install runs, not a per-project one and not a vault file.

The file is `platforms.yaml`, next to `nexus.md`. `INSITU_ROOT` is that folder. `materialize` reads it on every call. `config/surfaces.yaml` is not read.

`enabled` is the list of names. `platforms` stores, for each name, the project instruction path and the project skill directory. A server entry in that file is for install, not for this call. A user-scoped path is not written here.

```yaml
enabled:
  - grok
platforms:
  grok:
    instructions:
      - scope: project
        path: .grok/rules/insitu-protocol.md
        format: markdown
    skills:
      - scope: project
        path: .grok/skills
```

The result includes `platform_source: platforms`. A name with no stored definition, or a definition this call cannot apply, is listed on `unapplied` and the other names are still written. There is no closed set of host names.

An explicit `enabled: []` writes nothing. It does not add the default file below. A leftover `PROTOCOL.md` is removed.

When `platforms.yaml` is absent, or `INSITU_ROOT` is unset, the result is `platform_source: default` and `platform: agents`. That one write is `AGENTS.md` at the project root, and only when the file is missing or already opens with the Insitu stamp. An existing file without that stamp is left as it is, and the result says so on `unchanged`. No skill directory is created.

### 10.2 Outputs

`materialize` renders the composed protocol in memory and writes that text into each host adapter the plan can apply. There is no separate canon file. A leftover `PROTOCOL.md` is removed, and the result names that path on `protocol_removed`. The adapters are what a host loads.

Each adapter is a full copy of the composed core plus a generated header and the on-demand index. A full body is written on every adapter, so a host does not depend on import expansion. A `trigger-rules` adapter splits that copy across files, below.

The path and the format come from the stored definition. `format: markdown` is the protocol body. `format: mdc` is YAML frontmatter (`alwaysApply: true` and a short description) and then the body, which is what Cursor loads. `format: trigger-rules` names a folder, not a file. A format this call does not know is `unapplied`, not a guess.

The formats:

| Format | What is written |
|--------|-----------------|
| `markdown` | The protocol body. Used for `.grok/rules/insitu-protocol.md`, `.claude/rules/insitu-protocol.md`, and the default `AGENTS.md`. A Claude rule has no `paths` frontmatter, because a `paths` field would make it on-demand. |
| `mdc` | Frontmatter, then the body. Used for `.cursor/rules/insitu-protocol.mdc`. A plain `.md` in that folder is ignored by Cursor. |
| `trigger-rules` | A folder of rule files, each opening with `trigger: always_on` or `trigger: model_decision`. Used for a host that cuts a single rule file short and lists description-only rules for the model to open. |

**The split folder.** `insitu-protocol.md` holds the generated header and the on-demand index, and is always on. Each composed article gets its own file, `insitu.<id with dots for slashes>.md`, with a one-line stamp after the frontmatter and then the article. No file carries the whole core, so a per-file cut never lands inside it.

Which articles are always on is the entry's `always_on` list. Without one, every article is. With one, an article not on it is written as `model_decision` with its description, which is what the model reads to decide whether to open it. An article with no description stays always on. An id on the list that this map does not compose is named on `always_on_unknown`.

The entry may also state `file_cap` and `budget` in bytes, which are host measurements the environment holds. `materialize` does not trim to them. It reports: the result's `rules` names each folder with the always-on and model-decision counts, the always-on bytes on disk, and the size of this checkout's `AGENTS.md`, which such a host counts in the same budget. With a budget it adds `over_budget`. With a cap it names any file over it on `over_file_cap`.

```yaml
instructions:
  - scope: project
    path: .agents/rules
    format: trigger-rules
    always_on: [interaction/summary-first]
    file_cap: 24000
    budget: 60000
```

Cleanup in that folder is stamp-scoped, like skills. A file with an Insitu name and the stamp that this call did not write is removed and named on `removed`. Every other file there is left alone. `project_status` reads the header from `insitu-protocol.md`.

**The on-demand index rides with the core.** §9 puts an index of the on-demand set on the resolved protocol, and the generated files carry it too, as a leading `# On demand` section: id, estimated cost, and description, and no bodies. The distinction matters because a tool result is not what a session holds. The host loads the generated file, so an index that reached only `resolve_protocol` would leave an on-demand article associated with a chair and unreachable from inside it, since knowing when the work calls for one requires knowing the set exists. A chair whose on-demand list is empty gets no section rather than an empty heading.

Generated files carry a header (vault root, timestamp, project key, article ids in order). `project_status` compares that article list with a live compose. It reads the first generated adapter whose header parses. A hand-authored file is not that source. `CLAUDE.md` and `CLAUDE.local.md` are never written. `AGENTS.md` is written only as the `agents` platform, and only when it is missing or already stamped. A hand-authored `AGENTS.md` stays.

When the Claude adapter is written, the checkout is inside the install, and the map has a role, `materialize` also merges `claudeMdExcludes` into `.claude/settings.local.json`. The list names each ancestor inside the install that has a `CLAUDE.md` shim or `.claude/rules`, shim first, in every path spelling the OS reports, and it does not name this chair's own files. An excluded shim takes its `@AGENTS.md` import with it, so ancestor constitutions stay out whether or not the start folder has Claude's external-import approval. The glob includes the folder that contains the install, so a nested checkout with the same name does not match the install root. Other keys in the file stay. A file that is not a JSON object is left alone and the result warns `claude_excludes_invalid`. A map with no role is skipped (`claude_excludes_skipped: no_role`): that chair is still using an ancestor protocol, and an exclude would drop it. The install root has no ancestor inside the tree (`no_ancestor`). The result names the settings path on `claude_excludes` when the list is in place. The settings file is not a generated protocol copy and carries no stamp.

Do not gitignore the Grok adapter. Grok skips a gitignored rule file. Claude and Cursor adapters are gitignored, and those hosts still load them. Personal or work-unsafe content in a committed adapter is a vault-composition problem. Use a work-safe vault or a work-safe `core` to keep it out.

**Skills.** After the protocol adapters, for each applied platform whose definition has a project skill path, and for each composed skill, `materialize` writes the allowlisted files (`SKILL.md`, `scripts/`, `references/`) into that directory. `SKILL.md` is the vault file with a generated stamp inserted after the closing frontmatter fence; the frontmatter is otherwise byte-identical. It never writes to a user-global skills directory, and never puts skill bodies in the protocol. The default `agents` platform has no skill path, so a missing environment file does not create one.

Orphan cleanup is stamp-scoped: under each applied skill root, a subdirectory whose `SKILL.md` body opens with the Insitu stamp, and whose name is not in the composed skill list, is deleted. Every other directory is left alone.

When `enabled` names a platform that was applied and the project composes skills, but none of those definitions has a project skill path, the result warns `skills_need_surfaces`. The result payload reports `skills` and `skills_removed`.

**If an adapter cannot be written** (a locked file, or a write that does not finish) that adapter is skipped with `adapter_locked` or `adapter_write_failed`. That host has no copy until a later call writes it. Prefer running `materialize` from a process that does not hold those files open.

Regenerate when the vault or the project map changes. A SessionStart hook that runs `materialize` is a freshness helper, not the injector: hosts read rules at session start, so a hook that writes afterward helps the *next* session.

---

## 11. Install and adoption

Two artifacts, different jobs. Do not mix them.

| Artifact | Job | Scope | Written by |
|----------|-----|-------|------------|
| **Router** | Insitu exists; the generated protocol is binding; `get_article` for on-demand; rematerialize when the header is stale | User-global, every project on this machine | Installed once from `install/routers/` |
| **Protocol pack** | The composed `core` text for *this* project | The working folder | `materialize` |

The router is small and almost never changes, and it does not contain the knowledge. The protocol pack is the composed core. A global protocol pack would put the wrong "who I am here" into the wrong tree. Other host files — constitutions, skill trees, this-node bits — are not `materialize` output; when they are missing, the router tells the agent to retrieve them from the host articles rather than inventing them.

### 11.1 Routers

Routers live in the server repo under `install/routers/`, which is their one home. The install procedure copies each one into the directory named by that platform's user-scoped instruction path in `platforms.yaml`. `materialize` does not rewrite them. The procedure is `install/README.md`.

`install/` also ships the server block and an optional `AGENTS.md` sample: ten lines, insurance, not the injector.

### 11.2 MCP after startup

Once the pack is in the host's auto-load path, agents do not call `resolve_protocol` for core compliance. MCP is then for `project_status`, mid-session inspection and weighing, on-demand pulls, authoring, `validate`, and `where_used`.

One limitation remains. Router-driven tool use — rematerializing on a stale header, pulling an on-demand article — still depends on agent compliance and varies by host. Core load no longer does.

---

## 12. Provenance

A why-log records *why* an article changed. It lives in a separate tree so `articles/` stays a catalog.

- **Article why-log:** `provenance/<id>.md`, the same path as the article id. Append-only markdown, written on create and update, and by hand. The article file remains the source of truth; the why-log is the rationale.
- **Skill why-log:** `provenance/skills/<id>.md`. Written when `why` is given, which is optional on `create_skill` and `update_skill` where the article pair require it.
- **Not on projects.** There is no project why-log. Revisit if binding changes become hard to reconstruct.
- **Frontmatter** `created` / `updated` / `author` are optional metadata, not a substitute for the why-log.

```markdown
# Provenance — interaction/how-i-work-with-ai

## 2026-08-16
Why: Split output-style rules out of this article so summary-first can stand alone.
```

**Provenance written into the body is warned about at the write.** `create_article`, `update_article`, `create_skill`, and `update_skill` scan the body they wrote and return `provenance_in_body` when a block opens with the word: the code, the line numbers, and a pointer to the `why_log` the same call produced. The body composes into every chair holding the provision and the why-log composes into none, so a dated entry in the body is a per-session cost carried forever for a fact with one reader. Authoring is the only moment the body and its author are in the same place, which is why this is a field on the result rather than a rule someone has to have read first.

A warning, never a refusal, and the scan is anchored at a block opening for the same reason: it cannot distinguish a why-log entry from an article whose subject is provenance, and an article that names `provenance/<id>.md` in a sentence must stay writable. The condition is the state of the body rather than of one edit, so it keeps reporting on later edits until someone takes the block out.

**Insitu runs no git commands and has no subprocess surface.** It writes files under the vault root and reports which ones: every mutating tool returns `files`, the vault-relative paths it wrote, and one confirm is one unit — a delete touching several maps reports every path in a single list. Whether the vault is a repository, and what is committed when, belongs to whoever stewards it. Resolution always reads the current files on disk. There are no pins and no per-project frozen revisions.

```json
{"ok": true, "id": "interaction/summary-first",
 "files": ["articles/interaction/summary-first.md",
           "provenance/interaction/summary-first.md"]}
```

---

## 13. Design principles

- **Portable** — plain files on disk, markdown and YAML, no proprietary formats and no database. Insitu runs no git and never shells out; version-controlling a vault is the operator's business.
- **Composable** — composition never depends on which other articles came with it. An article must therefore stand on its own: usable, correct, and safe to follow when composed alone. It may do more when a companion provision is present, and it may name another to contrast with it or to point at the variant a different kind of chair takes. What it may not do is leave the reader following a rule they cannot complete without something they were not given.
- **Lean by default** — only `core` articles are injected; everything else is on-demand, and `_global` stays minimal. Sizes are always visible, so protocol weight is a managed quantity rather than a surprise. Mapped skills still cost host description tokens, so keep `skills:` lists small.
- **Deterministic** — resolution order is explicit and stable, broken references fail loudly, and a missing project is a structured miss.
- **Discoverable** — `list_articles` is how a user bootstraps a new project's protocol; the on-demand index on a resolved protocol is how an agent pulls extras in-session. Different jobs.
- **Weight is visible** — article and composed-protocol sizes are first-class authoring data. A protocol that cannot be weighed will grow.
- **Host-injected core** — the composed core reaches the agent through files the host already auto-loads. MCP is the live, inspect, and authoring surface, not the enforcement path.
- **Agent-native** — designed for MCP-consuming agents, with shipped routers for adoption and `materialize` as the way the pack becomes constitution-grade.
