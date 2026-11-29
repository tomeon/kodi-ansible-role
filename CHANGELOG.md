# Changelog for `jose1711.kodi_ansible_role`

This file lists all notable changes to this project.

## Unreleased

### Added

- Set the Ansible fact `kodi_codename` specifying the [Kodi
  codename](https://kodi.wiki/view/Codename_history) as a lowercase string.
- Support for installing additional packages by specifying them in
  `kodi_extra_packages`.
- Support for Alpine Linux (#8).
- Project contribution guide (#8).
- Support `system` boolean and `gid` numeric attributes in `kodi_groups`
  entries, permitting greater end-user control over group creation logic (#8).
- Add the new `kodi_service` variable for managing the Kodi service,
  emphasizing that this role supports both system and non-systemd service
  managers (#8).
- `get_kodi_addon.py check-database`, which compares an add-on database
  created by Kodi with the script's built-in schemas and Kodi version → schema
  map.  The test playbook runs it after applying the role.

### Changed

- `kodi_attempt_start` no longer starts Kodi and waits `kodi_start_seconds` for
  it to set up its add-on database.  It now runs Kodi briefly, first on an empty
  temporary data directory and then on `kodi_data_dir`, so that Kodi itself
  creates (or migrates) its add-on database and reports the schema version;
  Kodi is stopped as soon as the database is ready (`files/kodi_addon_db.py`).
  `kodi_addon_db_timeout` bounds each run; `kodi_start_seconds` is no longer
  used.
- Kodi is now checked for, and stopped (or the play stopped), under the
  `get_addons` tag as well as `configure`, whichever of them is selected or
  skipped, so that add-ons are never installed alongside a running Kodi
  (`tasks/stop_kodi.yml`).  A Kodi service stopped this way is started again
  at the end of the play under either tag.
- `get_kodi_addon.py` uses the schema version Kodi reports
  (`--database-version`), keeping its built-in schemas and map as a backstop;
  it warns when they disagree with Kodi.

- Update the test suite (GitHub Actions matrix and Vagrant environment) to
  cover currently-supported releases: Alpine Linux 3.22–3.24; Debian 12, 13,
  testing, and unstable; Ubuntu 22.04, 24.04, 26.04, and 26.10; LibreELEC
  12.2.1; and OSMC 20260920.  Drop end-of-life releases (Alpine Linux 3.19,
  Debian 11, Ubuntu 23.04).  Replace unmaintained `generic/*` Vagrant boxes
  and the no-longer-published `archlinux/archlinux` box (#12).
- Create (if necessary) all groups in `kodi_groups` (#8).
- Use the `service` module rather than the `systemd` for managing the Kodi
  service, thus supporting (e.g.) OpenRC on Alpine Linux (#8).
- Deprecate (but do not yet remove or ignore) the `kodi_systemd_service`
  variable in favor of using the newly-introduced `kodi_service` variable (#8).
- Exclude testing- and development-only files from the role archive distributed
  via Ansible Galaxy (#8).

### Fixed

- With `kodi_attempt_stop` disabled (the default) and Kodi not running, the role
  no longer stops with "Stop Kodi prior to executing this playbook".  Skipped
  stop-checking tasks were overwriting the result of the first "is Kodi
  running?" check.
- Use `root` as `kodi_user` on LibreELEC (#8).
- Use the `wait_for` module instead of the `pause` module; now it should be
  possible to apply this role under the `free` strategy (#8).
- Gracefully handle the absence of one or more prerequisites of the Ansible
  `group` module (e.g. the absence of the `groupadd` command on LibreELEC)
  (#10).
- Unpack "complex" group specifications (dictionaries) when constructing the
  `groups` attribute of the Ansible `user` task that creates `kodi_user`; this
  task expects a list of strings specifying group names (#10).
- Omit `psmisc` from `vagrant-libvirt-create-box`'s dependency list when
  running on Darwin, where `psmisc` is not available (#11).
