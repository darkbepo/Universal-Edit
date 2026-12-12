# 03: Windows builds fail in the tests

Status: ready-for-agent
Blocked by: None
Milestone: M8
Goals: G3, G4

"Build Windows executable" stopped at "Run tests" for v1.2.1 and v1.2.2, so
neither run built or published the Windows app. The Linux runs passed.

- [ ] The Windows workflow passes on a version tag and publishes its files.

## Comments
- 2026-12-13: The one failing test is `tests/test_branding.py::test_name_is_centred_in_the_top_bar`
  (`assert 20.0 <= 1`); 2,548 others passed.
