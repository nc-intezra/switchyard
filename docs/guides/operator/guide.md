---
title: Operator Guide
subtitle: Making configuration changes with Switchyard
audience: Network engineers with the operator role
---

# About this guide

This guide is for network engineers who change device configuration with
Switchyard. You need the `operator` role (or `admin`). It covers finding
devices, building groups, and taking a change through dry-run, apply,
commit-confirm and rollback.

Reading the map, the audit log and the rest of the GUI is covered in the *User
Guide*. Installing Switchyard, credentials and floor plans are in the
*Administrator Guide*.

## What an operator can do
<!-- index: operator role; roles; permissions -->

Beyond what a viewer can do, an operator can:

- create changes, run dry-runs, apply, confirm and roll back,
- create device groups,
- start a NetBox sync with **Sync now**,
- open the **Credentials** tab, which shows credential names but never the
  secrets.

Only admins add credentials, assign them to devices, add local devices and
lay out floor plans. Ask an admin when a device shows *No credential*.

## The change workflow in one page
<!-- index: change workflow; workflow -->

1. **Pick the targets**: devices, a group, or a rack on the map.
2. **Write the candidate**: a config snippet to merge, or a whole config to
   replace.
3. **Save the change.** Saving changes nothing on the devices.
4. **Run the dry-run.** Switchyard asks every device what would change and
   shows each diff.
5. **Read every diff.**
6. **Apply.** Switchyard applies to the devices that would change, a few at a
   time.
7. **Confirm** within the timer if you used commit-confirm.
8. **Roll back** if something is wrong.

Applying needs no second person's approval, but every step is written to the
audit log with your name, the time, and the diff applied to each device.

# Devices and inventory

## The Devices tab
<!-- index: devices; Devices tab; search!devices -->

The **Devices** tab lists every device Switchyard knows about: those synced
from NetBox and any local devices an admin added (marked *local*).

| Column | Meaning |
| --- | --- |
| Name | Device name |
| Host | IP address or host name Switchyard connects to, and the port if it isn't the default. *No IP* means NetBox has no primary IP for it |
| Platform | The Switchyard platform. *Unsupported: …* means its NetBox platform isn't one Switchyard can drive |
| Role, Site, Rack, Tags | From NetBox. Click a rack to see it on the map |
| Credential | The stored credential Switchyard signs in with. *—* means none |

Type in the search box to filter by name, IP, site, role or tag.

## Devices that can't take changes
<!-- index: No credential; unsupported platforms; No IP -->

A device can be picked for a change only if it has a supported platform. Its
dry-run will also fail unless it has:

- **An IP or host name.** Fix the primary IP in NetBox.
- **A credential.** Ask an admin to assign one.

The Overview page counts devices without a credential and with an unsupported
platform.

## Syncing from NetBox
<!-- index: NetBox!sync now; Sync now; External services tab -->

Switchyard copies sites, racks and devices from NetBox every 15 minutes by
default. If you just changed something in NetBox, open **External services**
and click **Sync now**. The tab shows when the last sync ran, how many records
it added, updated or removed, and any errors.

# Device groups
<!-- index: groups; device groups; filters -->

A group is a saved filter over NetBox fields, not a fixed list. It follows
NetBox: when a device is added, retagged or moved in NetBox, the group picks it
up at the next sync. That makes groups the natural way to target a location, a
use case or an enclave.

## Creating a group
<!-- index: groups!create; groups!preview -->

1. Open **Groups** and fill in **New group**: a name and an optional
   description.
2. Fill in one or more filter fields:

   | Field | Example |
   | --- | --- |
   | Site | `den-dc1` |
   | Location | `Hall A` |
   | Role | `core-switch` |
   | Tag | `enclave-red` |
   | Tenant | `ops` |
   | Platform | `cisco_nxos` |

3. Watch the preview below the form. It lists the devices the group matches
   now.
4. Click **Save group**.

How filters combine:

- A device must match **every** field you fill in.
- Separate several values in one field with commas to match **any** of them:
  `leaf, spine` in Role matches either.

Groups can also filter on rack, status and source (NetBox or local) through
the API (`POST /api/groups`).

## Using a group
<!-- index: groups!start a change -->

Click **Show devices** to list a group's members, or **New change** to start a
change for the group. When you save a change for a group, Switchyard records
the group's members at that moment. Later NetBox changes don't add devices to
a change that already exists.

Editing and deleting groups is done through the API in 1.1.1 (`PATCH` and
`DELETE /api/groups/{id}`). Every group change is in the audit log.

# Making a change

## Starting a change
<!-- index: changes!new; New change -->

There are four ways to start one:

- **Changes** tab: click **New change** and pick devices or a group.
- **Devices** tab: tick devices, then click **New change for these devices**.
- **Groups** tab: click **New change** on a group's row.
- **Map** tab: click a rack, then **New change for this rack**. Only devices
  with a supported platform are included.

The devices you came from are ticked and listed first.

## The New change form
<!-- index: changes!form; candidate config; title -->

| Field | What to enter |
| --- | --- |
| Title | A short name people will recognise in the change list and audit log, for example *NTP servers for den-dc1* |
| Description | Optional: the ticket number, the reason |
| Send to | **Devices** (tick them in the list) or **A group** (pick it). Filter the device list by name, role or site |
| Candidate config | The config to send. See [Writing the candidate](#writing-the-candidate) |
| Mode | **Merge into the running config** or **Replace the whole config** |
| Commit-confirm minutes | 1 to 60, or empty for off. IOS and Junos only. See [Commit-confirm](#commit-confirm) |
| Stop at the first device that fails | On by default. See [Applying](#applying) |

Click **Save change**. Switchyard opens the change's page. Nothing has been
sent to any device yet.

A saved change can't be edited. To change the candidate or the targets, save a
new change.

## Writing the candidate
<!-- index: candidate config!per platform; config formats; mixed-vendor changes -->

The candidate is sent to every target as it is. Under the text box,
Switchyard reminds you what each picked platform expects:

| Platform | Candidate format |
| --- | --- |
| Cisco IOS / IOS-XE | IOS configuration commands, as typed in `configure terminal` |
| Cisco NX-OS | NX-OS configuration commands |
| Juniper Junos | Junos config, as curly-brace text or `set` commands |
| Extreme EXOS | EXOS CLI commands, one per line |
| Netgate TNSR | RESTCONF JSON keyed by `module:container` |

An IOS example:

```
ntp server 10.0.0.1
ntp server 10.0.0.2
```

The same change for Junos:

```
set system ntp server 10.0.0.1
set system ntp server 10.0.0.2
```

**Mixed-vendor targets get the same text.** In 1.1.1 one candidate goes to
every device in the change. If a group mixes vendors, make one change per
platform, for example with a group that also filters on Platform.

## Merge or replace
<!-- index: merge mode; replace mode; mode -->

- **Merge** adds the candidate to the running config, like pasting it in
  config mode. Lines you leave out are left alone. Use it for most changes.
- **Replace** makes the candidate the device's whole config. Anything not in
  it is removed. Use it only with a complete, known-good config.

EXOS can't replace its whole config, so a change with an EXOS device must use
merge. Switchyard refuses to save it otherwise.

# Dry-run

## Running the dry-run
<!-- index: dry-run; Run dry-run -->

On the change's page, click **Run dry-run**. Switchyard connects to every
target (5 at a time by default), asks what the candidate would change, and
disconnects without changing anything. Each device's row updates as it
finishes. When all are done the change shows *Dry-run done* and the devices
with something to read are opened.

Run it again with **Run the dry-run again** whenever you like, for example
after someone else changed a device.

## Reading the results
<!-- index: diffs!reading; diff source; Text comparison; Device diff -->

Each device gets one of these results:

| Status | Meaning |
| --- | --- |
| Will change | The diff below shows what applying would do |
| No changes | The device already has this config. Apply skips it |
| Dry-run failed | Switchyard couldn't get a diff. The *Detail* column says why |

Open a device with the ▸ arrow to see its diff. Lines starting with `+` would
be added and lines starting with `-` removed.

The **Diff from** column says who worked out the diff:

- **Device**: the device itself (IOS, NX-OS and Junos, through NAPALM). The
  device parsed the candidate, so syntax it rejects shows up as a failure.
- **Text comparison**: Switchyard compared text (EXOS) or JSON (TNSR). The
  device hasn't checked the candidate. Read these diffs with extra care.

Some results carry warnings in yellow above the diff. Read them before you
apply.

## Common dry-run failures
<!-- index: dry-run!failures; troubleshooting!dry-run -->

| Detail says | Do this |
| --- | --- |
| no credential is assigned to this device | Ask an admin to assign one |
| the device has no IP address or host name | Fix the primary IP in NetBox, then **Sync now** |
| An authentication error | The credential's user name or password is wrong for this device. Ask an admin |
| A timeout or connection error | Switchyard can't reach the device: a firewall, the wrong port, or the device is down |
| An error from the device | The device rejected the candidate. Fix the syntax and save a new change |
| …SWITCHYARD_CREDENTIAL_KEY… | A server problem. Ask an admin |

# Applying

## Applying a change
<!-- index: apply; Apply now -->

When the dry-run is done and at least one device would change, click **Apply
to N devices**. Switchyard asks you once more: *Apply the diffs below to N
devices now?* Click **Apply now**.

Switchyard then, for each device that would change, a few at a time:

1. saves the device's running config, encrypted, for rollback,
2. runs the diff again and compares it with the dry-run,
3. applies the candidate,
4. records the diff it applied and the result in the change and the audit log.

Devices whose dry-run said *No changes* or *Dry-run failed* are not touched.

## Changed since dry-run
<!-- index: Changed since dry-run; drift -->

If a device's diff at apply time no longer matches the dry-run, someone or
something changed it in the meantime. Switchyard does not apply to it and
marks it **Changed since dry-run**. Look at what changed, then make a new
change and dry-run it again.

## When a device fails
<!-- index: Stop at the first device that fails; Apply failed; Skipped; Partly applied -->

With **Stop at the first device that fails** on (the default), the first
failure stops the change: devices not started yet are marked **Skipped**.
Devices already applied stay applied. Turn it off to carry on with the other
devices regardless.

The change ends as one of:

| Status | Meaning |
| --- | --- |
| Applied | Every device that would change was changed |
| Partly applied | Some devices were changed, some failed, drifted or were skipped |
| Failed | Nothing was applied, or the job stopped unexpectedly |

## Commit-confirm
<!-- index: commit-confirm; Keep the change; Waiting for confirm; confirm timer -->

Commit-confirm protects you from a change that cuts off your own access. It
works on Cisco IOS / IOS-XE and Juniper Junos. Set **Commit-confirm minutes**
(1 to 60) on the change before you save it. A change that sets it can't
include devices of other platforms.

After apply:

1. The devices apply the change and start their own timer.
2. The change shows **Waiting for confirm** with a countdown, and the Overview
   page shows a warning with a link to it.
3. Check that the network still works. Then click **Keep the change**.

If you don't confirm in time, every device reverts by itself, even if it can no
longer reach Switchyard. The change is marked *Rolled back* by *commit-confirm
timer*.

Keep commit-confirm on while the drivers are new to your network: they have not
yet been tested on real hardware.

# Rolling back
<!-- index: rollback; Roll back; EXOS!rollback -->

Click **Roll back** on an applied, partly applied or failed change, then **Roll
back now**. Switchyard restores the config each device had just before the
change, using the copy it saved at apply. The rollback diff is shown on each
device and recorded in the audit log.

| Platform | How rollback works |
| --- | --- |
| Cisco IOS / IOS-XE | `configure replace` with the saved config |
| Cisco NX-OS | Checkpoint replace with the saved config |
| Juniper Junos | Replace with the saved config |
| Netgate TNSR | The saved config is `PUT` back over RESTCONF |
| Extreme EXOS | **Not available.** Undo with a new change |

Rollback restores the *whole* saved config, so anything else changed on the
device after your apply is lost too. Check the device's diff after rolling
back.

A device whose rollback fails is marked **Rollback failed** with the reason.
Fix it by hand or with a new change.

# Good practice

## A safe-change checklist
<!-- index: checklist!safe change; good practice -->

- [ ] The title says what and where, and the description has the ticket.
- [ ] The targets are what you expect. For a group, check its device count.
- [ ] One platform per change, so the candidate fits every device.
- [ ] Merge mode, unless you have a complete config.
- [ ] Commit-confirm on for IOS and Junos changes that touch management access,
      routing or uplinks.
- [ ] Every *Will change* diff has been read, especially *Text comparison* ones.
- [ ] No device you expected to change says *No changes* or *Dry-run failed*.
- [ ] Try new kinds of change on lab devices first.
- [ ] After apply, confirm in time, and check the devices.

## Your work in the audit log
<!-- index: audit log!changes -->

Every create, dry-run, apply, confirm and rollback is in the **Audit log** with
your name, the time and your client address. Each device's apply and rollback
gets its own entry with the diff, so the audit log alone shows exactly what
changed where.

# Appendix A: Status reference
<!-- index: statuses; change statuses; device statuses -->

## Change statuses

| Status | Meaning | What you can do |
| --- | --- | --- |
| Draft | Saved, no dry-run yet | Run dry-run |
| Dry-run running | Asking the devices | Wait |
| Dry-run done | Ready to apply | Read the diffs, apply, or run it again |
| Applying | Applying, a few devices at a time | Wait |
| Waiting for confirm | Applied with commit-confirm | Keep the change, or roll back |
| Applied | Done | Roll back if needed |
| Partly applied | Some devices changed, some didn't | Check the failed ones, roll back if needed |
| Failed | Nothing applied, or the job stopped | Read the details, roll back what was applied |
| Rolling back | Restoring the saved configs | Wait |
| Rolled back | Restored, by you or by the commit-confirm timer | Nothing |

## Device statuses within a change

| Status | Meaning |
| --- | --- |
| Not run | No dry-run yet |
| Dry-run running | Being asked |
| Will change | Dry-run found changes |
| No changes | Dry-run found nothing to do |
| Dry-run failed | See the detail |
| Applying | Being changed |
| Applied | Changed |
| Waiting for confirm | Changed, timer running |
| Changed since dry-run | Not applied: the device changed after the dry-run |
| Apply failed | See the detail |
| Skipped | Not applied because an earlier device failed |
| Rolling back | Being restored |
| Rolled back | Restored |
| Rollback failed | See the detail |

# Appendix B: Platform capabilities
<!-- index: platforms; capabilities -->

| Platform | Connects with | Dry-run by | Replace mode | Commit-confirm | Rollback |
| --- | --- | --- | --- | --- | --- |
| Cisco IOS / IOS-XE | SSH (NAPALM) | Device | Yes | Yes | Yes |
| Cisco NX-OS | SSH (NAPALM) | Device | Yes | No | Yes |
| Juniper Junos | NETCONF (NAPALM) | Device | Yes | Yes | Yes |
| Extreme EXOS | SSH (Netmiko) | Text comparison | No | No | No |
| Netgate TNSR | RESTCONF | Text comparison | Yes | No | Yes |

# Appendix C: Changes through the API
<!-- index: API!changes; automation -->

Everything on the Changes tab can be scripted. Sign in, then:

```sh
HOST=https://switchyard.corp.example.com
TOKEN=$(curl -s $HOST/api/auth/login -d username=jdoe -d password='…' | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"

# Save a change for group 3
ID=$(curl -s -H "$AUTH" -H 'Content-Type: application/json' $HOST/api/changes -d '{
  "title": "NTP servers for den-dc1", "mode": "merge", "group_id": 3,
  "candidate": "ntp server 10.0.0.1\nntp server 10.0.0.2",
  "stop_on_failure": true, "confirm_timeout": 600}' | jq .id)

curl -s -X POST -H "$AUTH" $HOST/api/changes/$ID/dry-run
curl -s -H "$AUTH" $HOST/api/changes/$ID | jq '.status, .targets[] | {device_name, status, dry_run_diff}'
curl -s -X POST -H "$AUTH" $HOST/api/changes/$ID/apply
curl -s -X POST -H "$AUTH" $HOST/api/changes/$ID/confirm
```

`confirm_timeout` is in seconds, in whole minutes from 60 to 3600. Dry-run,
apply and rollback return at once and run in the background: poll
`GET /api/changes/{id}` until the status stops changing. The full reference is
at `/api/docs`.
