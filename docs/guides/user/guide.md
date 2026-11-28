---
title: User Guide
subtitle: Finding devices, reading changes and using the map
audience: Everyone with a Switchyard account, written for the viewer role
---

# About this guide

This guide is for everyone who uses Switchyard to look things up: where a rack
is, what is in it, which devices a group covers, what a change did and who made
it. It is written for the `viewer` role, which can see everything in
Switchyard but change nothing.

Operators, who make changes, should read the *Operator Guide* next.
Administrators should read the *Administrator Guide*.

## What Switchyard does
<!-- index: Switchyard!overview -->

Switchyard is a web GUI for changing the configuration of network switches and
routers, one device or a whole group at a time. Before any change reaches a
device, Switchyard runs a *dry-run* that asks each device what would change,
and shows the difference. Every step is written to an audit log.

It reads its list of sites, racks and devices from NetBox, so what you see
matches NetBox.

## Roles
<!-- index: roles; viewer role; operator role; admin role -->

| Role | Can |
| --- | --- |
| `viewer` | See devices, groups, the map, changes and their diffs, NetBox status and the audit log |
| `operator` | Also make and apply changes, and create groups |
| `admin` | Also manage users, device credentials, local devices and floor plans |

Your role is shown next to your name in the top bar. If you need more access,
ask a Switchyard admin; for a directory account they will add you to the right
AD group.

# Getting started

## Signing in
<!-- index: sign-in; passwords; directory account -->

Open the address your admin gave you, for example
`https://switchyard.corp.example.com`. Sign in with your Active Directory user
name and password, or with a local Switchyard account if you were given one.

![The sign-in page](../../screenshots/step1/1-sign-in.png)

If sign-in fails:

| Message | Meaning |
| --- | --- |
| Incorrect username or password | Check them. For a directory account, you may also not be in any Switchyard group: ask an admin |
| Directory unavailable, try again later | Switchyard can't reach Active Directory. Try again shortly, or tell an admin |

## Staying signed in
<!-- index: sign out; session timeout -->

You stay signed in for 60 minutes by default (your admin may set another
length), and only in the browser tab you signed in from. Closing the tab signs
you out. To sign out yourself, click **Sign out** at the right of the top bar.

## Light and dark themes
<!-- index: themes; dark mode; light mode; Follow system -->

Point at (or click) the sun or moon icon in the top bar and pick:

- **Light**
- **Dark**
- **Follow system**, which matches your computer's setting and changes when it
  does. This is the default.

![The theme menu](../../screenshots/step4/2-theme-menu.png)

Your choice is remembered in that browser.

## Getting around
<!-- index: top menu; navigation -->

The top menu has these tabs:

| Tab | What it shows |
| --- | --- |
| Overview | Counts and warnings at a glance, and recent changes |
| Devices | Every device, with search |
| Groups | Saved device groups and their members |
| Map | Rooms as TIA-606-C grids, with racks on them |
| Changes | Every change, its diffs and results |
| External services | NetBox and its sync status |
| Audit log | Who did what, and when |

Operators and admins also see **Credentials**. Click your name at the right
of the top bar to open [Your account](#your-account).

# The Overview
<!-- index: Overview; warnings -->

The Overview is the first page after sign-in.

![The Overview page](../../screenshots/step4/1-overview.png)

The tiles show:

| Tile | Shows |
| --- | --- |
| Devices | How many, and how many have no credential or an unsupported platform |
| Groups | How many saved groups there are |
| Changes | How many, and how many failed or were only partly applied |
| Floor plans | How many rooms are mapped |
| NetBox | Whether the last sync worked and when it ran |

A yellow bar at the top means a change is *waiting for confirmation*: it has
been applied with a timer, and the devices will undo it by themselves unless an
operator confirms it. Click the change's name to see it.

**Recent changes** lists the latest changes. Click one to open it.

# Devices and groups

## Finding a device
<!-- index: devices; search!devices; Devices tab -->

Open **Devices** and type in the search box. It matches the device name, IP
address, site, role and tags.

![The Devices tab](../../screenshots/step2/1-devices.png)

| Column | Meaning |
| --- | --- |
| Name | Device name. *local* means it was added in Switchyard, not NetBox |
| Host | The address Switchyard connects to. *No IP* means NetBox has no primary IP for it |
| Platform | Cisco IOS, Cisco NX-OS, Juniper Junos, Extreme EXOS or Netgate TNSR. *Unsupported* means Switchyard can't configure it |
| Role, Site, Tags | From NetBox |
| Rack | Click it to open the map on that rack |
| Credential | Which stored login Switchyard uses. *—* means none, so it can't be changed yet |

## Groups
<!-- index: groups; device groups -->

A group is a saved search over NetBox data, such as "all core switches at
den-dc1" or "everything tagged enclave-red". Because it is a search, it
updates by itself when NetBox changes.

Open **Groups** to see each group, the filters it uses (shown as chips) and how
many devices it matches. Click **Show devices** to list them.

![The Groups tab](../../screenshots/step2/4-groups.png)

# The datacenter map
<!-- index: map; datacenter map; Map tab -->

The **Map** tab shows each room as a grid, with every rack in its place.

![The datacenter map](../../screenshots/step4/3-map.png)

## Reading TIA-606-C locations
<!-- index: TIA-606-C; rack locations; grid; floor space; facility ID -->

Rack locations follow the TIA-606-C standard. An ID like `1A.AJ05` reads:

| Part | Example | Meaning |
| --- | --- | --- |
| Floor space | `1A` | Floor 1, room A |
| Column | `AJ` | Grid column, one or two letters, across the top of the map |
| Row | `05` | Grid row, two digits, down the side of the map |

So `1A.AJ05` is the rack at column AJ, row 05 in room 1A. Racks get their
position from their facility ID in NetBox, or from a position an admin set in
Switchyard.

## Using the map
<!-- index: map!rack details; map!legend; floor plans -->

1. If there is more than one room, pick it from the list at the top right.
2. Read the legend under the grid. Racks are shown by name. Other marked cells
   are cold aisles, hot aisles, cooling units, power, walls or columns, doors
   and reserved space.
3. Click a rack. The panel on the right shows its location, its height, where
   its position came from, and its devices, top of rack first, with their
   platform and any warnings such as *No credential*.

Links to a rack anywhere else in Switchyard open the map with that rack
picked.

## Racks not on the map
<!-- index: unplaced racks -->

Under the map, *Racks at … not on a map* lists racks at that site that
couldn't be placed, with the reason, such as a facility ID that isn't a
TIA-606-C ID, or no floor plan for its room. Tell an admin if a rack should be
on the map.

The map also works in the dark theme:

![The map in the dark theme](../../screenshots/step4/4-map-dark.png)

# Reading changes
<!-- index: changes; Changes tab -->

A *change* is a piece of configuration sent to some devices. The **Changes**
tab lists them all, newest first, with their status, targets, mode, who
created them and who applied them.

![The Changes list](../../screenshots/step3/1-changes-list.png)

## A change's page
<!-- index: changes!detail page; candidate config -->

Click a change's title to open it. The top shows:

| Field | Meaning |
| --- | --- |
| Targets | The group, if any, and how many devices |
| Mode | *Merge* adds to the device's config; *Replace whole config* swaps it |
| Created, Dry-run, Applied, Rolled back | Who and when |
| On failure | Whether the change stopped at the first device that failed |
| Commit-confirm | The timer, if one was used |

Below that is one row per device, and at the bottom the **Candidate config**:
the exact text that was sent.

## Reading a diff
<!-- index: diffs!reading; dry-run; Text comparison -->

Click the ▸ arrow on a device's row to see its diff.

![A dry-run diff](../../screenshots/step3/3-dry-run-and-apply.png)

- Lines starting with `+` (green) are added.
- Lines starting with `-` (red) are removed.
- Other lines are context, to show where the change goes.

The heading over the diff tells you which one you're reading: **Dry-run** (what
would change), **Applied** (what did change) or **Rolled back** (what the undo
did).

The **Diff from** column says who worked the diff out. **Device** means the
device itself did. **Text comparison** means Switchyard compared the text
because the platform (EXOS or TNSR) can't do it on the device.

## What the statuses mean
<!-- index: statuses; change statuses -->

| Change status | Meaning |
| --- | --- |
| Draft | Saved, nothing sent to devices yet |
| Dry-run running, Dry-run done | Devices are being, or have been, asked what would change |
| Applying | Being applied |
| Waiting for confirm | Applied with a timer. The devices undo it unless an operator confirms |
| Applied | Applied to every device that needed it |
| Partly applied | Applied to some devices; others failed, were skipped, or had changed since the dry-run |
| Failed | Nothing was applied, or the job stopped |
| Rolling back, Rolled back | Being, or been, undone |

Each device has its own status too, such as *Will change*, *No changes*,
*Applied*, *Changed since dry-run* (the device changed after the dry-run, so
Switchyard left it alone) or *Skipped*. The *Operator Guide* lists them all.

# External services
<!-- index: External services tab; NetBox!sync status -->

**External services** lists the systems Switchyard reads from or reports to.
In 1.0.0 that is NetBox.

![External services](../../screenshots/step2/8-external-services.png)

It shows the NetBox address, the sync schedule, when the last sync ran and
what it found, and the recent sync history. *Unsupported platforms* lists
NetBox platforms Switchyard can't configure. If something in NetBox doesn't
show up in Switchyard yet, the next sync will bring it in, or an operator can
press **Sync now**.

# The audit log
<!-- index: audit log; history -->

The **Audit log** records every sign-in and every change to Switchyard and to
devices, newest first. Nothing in it can be edited or deleted.

![The audit log](../../screenshots/step2/7-audit-log.png)

| Column | Meaning |
| --- | --- |
| Time | When, in your browser's time zone |
| Actor | Who. *system* for things Switchyard did itself, such as a commit-confirm timer running out |
| Action | What, for example `auth.login`, `change.apply.device` or `group.create` |
| Target | What it was done to: a change, device, group or user |
| Outcome | `success` or `failure` (in red) |
| From | The client's IP address |

The tab shows the latest 100 entries. For older entries or one kind of action,
use the API (below). The *Administrator Guide* lists every action.

# Using the API
<!-- index: API; OpenAPI; /api/docs; read-only API -->

Everything you can see in the GUI you can also read with the API, for scripts
and reports. As a viewer, you can read but not change anything.

The interactive documentation is at `https://<switchyard>/api/docs`. Click
**Authorize**, sign in, and try any call.

From a script, sign in for a token, then send it with each request:

```sh
HOST=https://switchyard.corp.example.com
TOKEN=$(curl -s $HOST/api/auth/login -d username=jdoe -d password='…' | jq -r .access_token)

curl -s -H "Authorization: Bearer $TOKEN" "$HOST/api/devices" | jq '.[].name'
curl -s -H "Authorization: Bearer $TOKEN" "$HOST/api/audit?action=change.apply&limit=50"
```

Tokens last as long as a GUI sign-in (60 minutes by default).

# Your account
<!-- index: Your account dialog; account; metrics tokens; API token; /metrics -->

Click your name in the top bar to open **Your account**. It shows your user
name, display name, role and where you sign in from (local or directory).

![Your account](../../screenshots/metrics-tokens/1-account-no-token.png)

## Metrics API token

The **Metrics API token** section is for monitoring. A token lets Prometheus
(or `curl`) read Switchyard's `/metrics` page, and nothing else. Your
monitoring team will tell you if you need one; usually they use a dedicated
account.

- **Generate token** creates one. Copy it from the green box with **Copy**: it
  is shown only once.
- After that, the section shows the token's first characters, when it was
  created and when it was last used.
- **Regenerate** makes a new token; the old one stops working at once.
  **Revoke** deletes it. Each asks you to confirm.
- **Prometheus scrape config** holds a ready-to-copy job for Prometheus.

Treat the token like a password. Creating, regenerating and revoking it are
recorded in the audit log, with only its first characters.

# Glossary
<!-- index: glossary -->

| Term | Meaning |
| --- | --- |
| Apply | Send a change to the devices for real |
| Audit log | The permanent record of who did what |
| Candidate | The config text a change sends |
| Commit-confirm | Applying with a timer: the device undoes the change unless it is confirmed in time. Cisco IOS and Junos only |
| Credential | A stored device login. Its password is encrypted and never shown |
| Diff | The lines a change adds (`+`) and removes (`-`) |
| Dry-run | Asking each device what a change would do, without changing anything |
| Facility ID | The NetBox rack field that holds the TIA-606-C location |
| Floor plan | One room drawn as a grid on the Map tab |
| Floor space | The floor and room part of a TIA-606-C ID, such as `1A` |
| Group | A saved search for devices over NetBox data |
| Merge | Add the candidate to the running config |
| Metrics API token | A personal token that lets Prometheus read `/metrics` |
| NetBox | The source of truth Switchyard reads sites, racks and devices from |
| Replace | Make the candidate the whole config |
| Rollback | Restore the config a device had before a change |
| TIA-606-C | The cabling-infrastructure standard whose grid IDs Switchyard uses for rack locations |
