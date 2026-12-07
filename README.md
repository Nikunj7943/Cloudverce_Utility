<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/cloudverce-lockup-for-dark.svg">
  <img alt="CloudVerce" src="docs/images/cloudverce-lockup-for-light.svg" height="56">
</picture>

# CloudVerce Utility

*Made by [CloudVerce](https://github.com/Nikunj7943).*

Group-based access control for Frappe and ERPNext, managed from one screen.

Frappe's Role Permission Manager is powerful but hard to reason about: permissions are
spread over roles, DocTypes and permission levels, changes apply instantly, and nobody
can tell afterwards who changed what. CloudVerce Utility puts a **User Group** on top of
Frappe's own permission system, so you can see, review, test and undo access without
leaving the desk.

![Access Studio](docs/screenshots/01-access-studio.png)

| Review before saving | Check a Person |
|---|---|
| ![Review](docs/screenshots/02-review-before-save.png) | ![Check a Person](docs/screenshots/04-check-a-person.png) |
| **Time-limited access** | **History** |
| ![People](docs/screenshots/03-people-temporary-access.png) | ![History](docs/screenshots/05-history.png) |

## Features

- **Access Studio** (`/app/access-studio`, also on the Apps screen): pick a group and
  set what it can do per module with four simple levels (No access, View, Standard,
  Full), or open **Advanced** for the full checkbox grid.
- **Review before saving**: every change shows exactly what is granted or taken away,
  and who is affected, before it is saved.
- **People in several groups**: someone in two groups gets the access of both, the
  normal Frappe way.
- **Time-limited access**: add someone to a group until a date and time (e.g. an
  auditor for two weeks). They are taken out automatically, and it is logged.
- **Sign-in hours and networks**: limit a group to office hours, or to your office IP
  addresses. If someone is in several groups, any one group allowing it is enough.
  System Managers are never limited, so you cannot lock yourself out.
- **Check a Person**: see what anyone can open, create and change, their groups,
  sign-in limits and hidden menu items, without signing in as them.
- **Presets**: Accountant, Sales Executive, Store Keeper and Read-only Auditor. Other
  apps can add their own presets.
- **Duplicate a group** in one click, or **download and upload** groups as a file to
  copy them between sites.
- **History**: who changed which group, when, and exactly what. Includes people added,
  removed and time-limited access ending.
- **Weekly Access Digest** (optional): a Monday email with the week's access changes and
  the time-limited access ending soon.
- **Field rules**: hide a field, or make it read-only, for a group.
- **Menu**: hide Pages, Reports and Dashboards per group. Hidden Pages and Reports are
  blocked by URL too, not only removed from the sidebar.
- **Auto sign-out**: signs people out after a set idle time, with a "Still there?"
  warning first. Works across tabs. Can differ per group (e.g. 15 minutes for a
  counter, 8 hours for managers); someone in several groups gets the shortest.
- **List columns for group admins**: admins of a group can choose list columns for the
  document types their group manages, without being System Managers.
- **Employee login automation** (optional, needs HRMS): tick "Application Access" on an
  Employee to create their login and send a set-password email. Unticking it disables
  the login; users are never deleted.
- **Clean uninstall**: removing the app removes the permission rows it created, so the
  site goes back to standard permissions.

## How it works

Each User Group is a Frappe **Role** plus a **Role Profile** with the same name. Adding
someone to a group gives them that Role Profile. A group's access is written to
`Custom DocPerm`, the same table the Role Permissions Manager uses, so Frappe enforces it
everywhere: desk, REST API, reports and print.

A document type appears in Access Studio when it has a shortcut in an included
workspace sidebar. Use **+ Add document type** to add one, and choose which apps,
modules and sidebars are in scope in **Cloudverce Utility Settings**.

Groups marked **Full Access (Admin)** get everything in scope and can manage other
groups in Access Studio. System Managers are never restricted.

## Installation

```bash
cd ~/frappe-bench
bench get-app https://github.com/Nikunj7943/Cloudverce_Utility.git --branch version-16
bench --site your.site install-app cloudverce_utility
```

Requires Frappe v16. ERPNext and HRMS are optional. Or install it from the Frappe Cloud
Marketplace.

## Getting started

1. Open **Access Studio** (Apps screen, or search "Access Studio") and create a group.
2. On **Access**, choose a level for each module, or apply a preset from
   **Presets & Copy**.
3. Click **Review & Save**.
4. On **People**, add the people who should get this access, permanently or until a date.
5. Use **Check a Person** to confirm what they can do.

## Settings

| Setting | What it does |
|---|---|
| Enable Auto Sign-out | Signs idle people out, with a warning first. |
| Default: Sign Out After (Minutes Idle) | Used for groups without their own value. 0 turns it off. |
| Send a Weekly Access Digest | Monday email of access changes. **Send To**: addresses, or empty for all System Managers. |
| Included Apps / Modules / Workspace Sidebar | Which sidebars supply document types to Access Studio. |
| Additional Always-Allowed DocTypes | Document types every group can always use. Keep this list short. |
| Employee Login Automation | Opt-in Employee → User automation (HRMS). |

Per group, on the group form: **Auto Sign-out After (Minutes Idle)**, **Allowed From /
Until (Hour)** and **Allowed IP Addresses** (one per line; a prefix such as
`192.168.1.` allows the whole range).

Auto sign-out runs in the browser. The server still enforces the site's **Session
Expiry** (System Settings), so keep that at least as long as your longest group time.
Sign-in hours and IP limits are enforced on the server, at sign-in and on every request.
If your site is behind a proxy, make sure Frappe sees the real client IP.

## Upgrading from v1

Migrating runs two patches:

- The old hard-coded list of always-allowed DocTypes is copied into Settings, so no
  group loses access. Review the list afterwards and remove what groups do not need.
- The three Employee Server Scripts from v1 are removed. If they were active, Employee
  Login Automation is switched on, with the safer behaviour described above.

## Uninstalling

`bench --site your.site uninstall-app cloudverce_utility` removes the Custom DocPerm rows,
field permission levels and Page/Report restrictions the app created. Roles and Role
Profiles are kept, but grant nothing once those rows are gone. You can delete them
manually.

## Development

```bash
bench --site test.site set-config allow_tests true
bench --site test.site run-tests --app cloudverce_utility
```

The app uses `pre-commit` with ruff, eslint and prettier:

```bash
cd apps/cloudverce_utility && pre-commit install
```

## Support

- Questions and bug reports: [GitHub Issues](https://github.com/Nikunj7943/Cloudverce_Utility/issues)
- [Privacy Policy](docs/privacy-policy.md) · [Terms of Service](docs/terms-of-service.md)

## License

MIT © 2026 CloudVerce
