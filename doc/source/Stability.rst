Stability policy
================

PREP-SHOT's stability surface evolves across major versions. Each major
version makes a different promise about what is allowed to break.

v1.x -- research / evolving (current)
-------------------------------------

Use v1.x for active research; pin to a specific git tag or commit for
any reproducible study.

* The Python entry point ``prepshot.model.create_model(params)`` (also
  re-exported at the top level as ``prepshot.create_model(params)``) is
  **stable**; arguments and return type will not change in v1.x.
* The ``params.json`` input schema is **evolving** and tracked by
  ``_schema_version`` (currently ``2``). Breaking changes can land on
  minor version bumps within v1.x. See the Changelog page for each bump.
* The pluggable matrix-solver extension surface
  (``prepshot.backends`` and the ``prepshot.solvers`` entry-point group)
  is **evolving** within v1.x.
* The ``prepshot/_model/`` sub-package internals (constraint classes, rule
  methods) are **internal**; they may change without notice.

v2.0 -- stable (planned)
------------------------

When the input schema and Python API both feel right:

* Both surfaces will be promised stable.
* Breaking changes will require a major version bump.
* A migration registry (``prepshot/migrations/``) will be in place so that
  future schema bumps come with automated migrations.
