# Documentation, changelog, and screenshots

For every user-facing behavior, configuration, or UI change:

- Update the relevant documentation in the same change; do not leave instructions,
  configuration examples, or screenshots describing old behavior.
- When adding a changelog entry, do not use `## [Não lançado]`: increment the
  project version according to the change's SemVer impact and add a versioned
  section dated with the implementation date (`YYYY-MM-DD`), following the
  existing headings and Portuguese style.
- For visible changes to the dashboard or stepper, regenerate the affected images in
  `docs/screenshots/` using synthetic or mock data only. Never capture real financial
  documents or personal information.
- Update `docs/screenshots/README.md` and the documentation links when screenshot
  filenames or covered UI states change.
- Review the generated images and confirm the documented paths exist. If capture is
  blocked, state that explicitly instead of claiming screenshots were updated.

Use `python -m src.tests.test_dashboard_screenshots` to regenerate the dashboard,
payroll, and stepper reference screenshots. For documentation-only changes, no test
run is needed unless the documentation or screenshot generator has tests.

# Feature branches

When starting implementation of a new feature, always check out the `main` branch
and create a feature branch from it before making changes.
