# JARVIS plugins

Each plugin lives in `plugins/<plugin-id>/manifest.json`. The manifest contains its `name`, `version`, `description`, and optional `actions` and `settings`. Use a lowercase directory name with letters, digits, dashes or underscores. Actions map a short name to one of the built-in read-only commands `tasks list`, `tasks due`, `monitor snapshot` or `activity log`.

- Run `plugins list` to see installed plugins and their actions.
- Run `plugins validate` to check manifests.
- Run `plugin quick-status run tasks` or `plugin quick-status run system` to try the bundled Quick Status plugin.
- Open **Plugin Settings** to change the report title and **Plugins** to toggle availability.

JARVIS reads JSON manifests and dispatches supported commands through its regular command router. Plugin settings are stored in local preferences. Manifests can define a `title` setting to prefix an action report, as shown in [Quick Status](quick-status/manifest.json).
