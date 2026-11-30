---
trigger: always_on
---

# Insitu router

Insitu stores reusable articles and composes a project protocol. The project key is the working folder basename (`projects/<folder>/`). When `INSITU_ROOT` points at a folder with `nexus.md`, the key is the address from that file (`nexus` or `nexus/node`); a unique basename still resolves.

This host loads `AGENTS.md` from the start folder up to the git root. It does not load `.grok`, `.claude`, or `.cursor` rules. A rule file here is cut at 24 KB, so the composed protocol is not one file. `materialize` writes it to `.agents/rules/` as `format: trigger-rules`: an always-on `insitu-protocol.md` with the header and the on-demand list, and one `insitu.<id>.md` per composed article. Articles on the platform entry's `always_on` list are always on. The rest are `model_decision`, and this host lists them by description for you to open. Open one when its description fits the work. Do not point this host at a single protocol file of the whole core.

`materialize` writes the project adapters named in `platforms.yaml`. It never writes `AGENTS.md` or `CLAUDE.md`. If other host files this host loads are missing, retrieve the host articles (`get_article` `platform/router-vs-pack` and `platform/antigravity`) and write them here. Do not put pack bodies in this router. If those articles miss, they are not installed; say so. Do not invent files those articles do not name.

If the user asks Insitu status of this folder, call `project_status`. Do not walk `get_project`, `resolve_protocol`, or `get_role` for that readout. Do not call it at session start.

Pull on-demand articles with `get_article` when the work needs one.
Do not pull the on-demand list at session start.
Use `list_articles` to see the catalog and sizes (what to include, what to trim).
Do not call it at session start to load the core.

Mapped skills are generated copies under the host skill directories
(`.grok/skills`, `.claude/skills`, `.cursor/skills`). Treat them as binding
for `/name`. Do not edit them.
This host reads `.agents/skills/`. `materialize` writes skills there when the platform definition names that directory.
If a generated skill is missing or its stamp is stale relative to the
vault, call `materialize`.
Pull a skill body for inspect with `get_skill`. Use `list_skills` to see
the catalog and sizes (what to attach). Do not call `list_skills` at
session start to load skills. Host discovery is the load path.

After an authoring write, if this working folder's project key is in `affects_projects`:

1. Call `materialize` on this checkout.
2. Tell the user the loaded protocol is stale and they should start a new session.
3. Do not continue as if the new article or role is already in core.

If this project is not in the list, keep working.

Do not call `delete_article`, `delete_role`, `delete_project`, or `delete_skill` unless the user explicitly asked to delete that object. Do not treat `validate` findings as a reason to delete. Never clean up the vault.

This router is not the protocol. It does not contain project-specific guidance.
